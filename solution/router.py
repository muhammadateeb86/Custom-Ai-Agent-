"""Real CPU fine-tuning and reproducible evaluation for the bounded tool router."""

from __future__ import annotations

import hashlib
import json
import random
import time
from pathlib import Path


LABELS = ["sql", "semantic", "graph", "hybrid", "clarify"]
BASE_MODEL = "prajjwal1/bert-tiny"
BASE_REVISION = "6f75de8b60a9f8a2fdf7b69cbd86d9e64bcb3837"
SEED = 17


def _hash_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def keyword_baseline(text: str) -> str:
    words = text.casefold()
    if any(term in words for term in ("ambiguous", "two exact", "multiple matches", "which machine",
                                     "no photo", "no identifier", "cannot tell", "both constraints",
                                     "missing identifier", "incompatible")):
        return "clarify"
    if any(term in words for term in ("coverage", "entitled", "eligib", "service decision",
                                     "what should service do", "service action", "site visit",
                                     "send a technician", "dispatch", "repair claim", "remedy",
                                     "authorize", "warranty", "service plan")):
        return "hybrid"
    if any(term in words for term in ("graph", "lineage", "relationship", "trace", "path",
                                     "linked to", "connected to")):
        return "graph"
    if any(term in words for term in ("count", "sum", "total", "how many", "spend", "invoice",
                                     "amount", "database", "records")):
        return "sql"
    return "semantic"


def _metrics(rows: list[dict], predictions: list[dict]) -> dict:
    from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support

    actual = [row["label"] for row in rows]
    predicted = [row["label"] for row in predictions]
    precision, recall, f1, support = precision_recall_fscore_support(
        actual, predicted, labels=LABELS, zero_division=0)
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "macro_f1": float(sum(f1) / len(f1)),
        "per_class": {label: {"precision": float(precision[i]), "recall": float(recall[i]),
                              "f1": float(f1[i]), "support": int(support[i])}
                      for i, label in enumerate(LABELS)},
        "confusion_matrix_labels": LABELS,
        "confusion_matrix": confusion_matrix(actual, predicted, labels=LABELS).tolist(),
        "mean_latency_ms": sum(p.get("latency_ms", 0) for p in predictions) / len(predictions),
    }


class Router:
    def __init__(self, model_dir: Path):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.model_dir = Path(model_dir)
        self.tokenizer = AutoTokenizer.from_pretrained(self.model_dir, local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(self.model_dir, local_files_only=True)
        self.model.eval()
        self.config = json.loads((self.model_dir / "training_config.json").read_text(encoding="utf-8"))

    def predict(self, text: str) -> dict:
        start = time.perf_counter()
        encoded = self.tokenizer(text, truncation=True, max_length=self.config["max_length"],
                                 return_tensors="pt")
        with self.torch.inference_mode():
            scores = self.model(**encoded).logits.softmax(dim=-1)[0]
        index = int(scores.argmax())
        return {"label": LABELS[index], "confidence": float(scores[index]),
                "latency_ms": 1000 * (time.perf_counter() - start)}


def train(train_path: Path, dev_path: Path, out_dir: Path, *, revision: str | None = None) -> dict:
    import numpy
    import sklearn
    import torch
    import transformers
    from torch.utils.data import DataLoader, Dataset
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    train_path, dev_path, out_dir = Path(train_path), Path(dev_path), Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    train_rows, dev_rows = _rows(train_path), _rows(dev_path)
    if set(row["family"] for row in train_rows) & set(row["family"] for row in dev_rows):
        raise ValueError("train and dev families overlap")
    if set(row["id"] for row in train_rows) & set(row["id"] for row in dev_rows):
        raise ValueError("train and dev IDs overlap")
    if sorted(set(row["label"] for row in train_rows)) != sorted(LABELS):
        raise ValueError("training labels do not match the five route classes")
    random.seed(SEED)
    numpy.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    resolved_revision = revision or BASE_REVISION
    tokenizer = AutoTokenizer.from_pretrained(BASE_MODEL, revision=resolved_revision, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        BASE_MODEL, revision=resolved_revision, local_files_only=True, num_labels=len(LABELS),
        id2label={i: label for i, label in enumerate(LABELS)},
        label2id={label: i for i, label in enumerate(LABELS)})
    model.train()
    encoder_tensor = model.bert.encoder.layer[0].attention.self.query.weight
    before = hashlib.sha256(encoder_tensor.detach().cpu().numpy().tobytes()).hexdigest()
    max_length, batch_size, epochs, learning_rate = 96, 8, 3, 3e-5
    encoded = tokenizer([row["text"] for row in train_rows], truncation=True,
                        padding="max_length", max_length=max_length, return_tensors="pt")
    labels = torch.tensor([LABELS.index(row["label"]) for row in train_rows])

    class RouteDataset(Dataset):
        def __len__(self):
            return len(labels)

        def __getitem__(self, index):
            return {**{key: tensor[index] for key, tensor in encoded.items()}, "labels": labels[index]}

    loader = DataLoader(RouteDataset(), batch_size=batch_size, shuffle=True,
                        generator=torch.Generator().manual_seed(SEED))
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate)
    log = []
    started = time.perf_counter()
    for epoch in range(epochs):
        for batch in loader:
            optimizer.zero_grad(set_to_none=True)
            output = model(**batch)
            output.loss.backward()
            optimizer.step()
            log.append({"step": len(log) + 1, "epoch": epoch + 1,
                        "loss": float(output.loss.detach()),
                        "elapsed_seconds": round(time.perf_counter() - started, 3)})
    after = hashlib.sha256(encoder_tensor.detach().cpu().numpy().tobytes()).hexdigest()
    if before == after:
        raise RuntimeError("Pretrained encoder tensor did not change")
    model.save_pretrained(out_dir, safe_serialization=True)
    tokenizer.save_pretrained(out_dir)
    config = {"base_model": BASE_MODEL, "base_revision": resolved_revision,
              "train_sha256": _hash_file(train_path), "dev_sha256": _hash_file(dev_path),
              "seed": SEED, "epochs": epochs, "batch_size": batch_size,
              "max_length": max_length, "learning_rate": learning_rate,
              "optimizer": "AdamW", "train_examples": len(train_rows), "dev_examples": len(dev_rows),
              "labels": LABELS, "cpu_threads": torch.get_num_threads(),
              "versions": {"torch": torch.__version__, "transformers": transformers.__version__,
                           "numpy": numpy.__version__, "scikit_learn": sklearn.__version__},
              "wall_seconds": round(time.perf_counter() - started, 3)}
    (out_dir / "training_config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    (out_dir / "training_log.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in log), encoding="utf-8")
    tensor_evidence = {"tensor": "bert.encoder.layer.0.attention.self.query.weight",
                       "pretrained_before_sha256": before, "trained_after_sha256": after,
                       "changed": before != after}
    (out_dir / "pretrained_weight_change.json").write_text(json.dumps(tensor_evidence, indent=2) + "\n", encoding="utf-8")
    checkpoint_files = ("config.json", "model.safetensors", "special_tokens_map.json",
                        "tokenizer.json", "tokenizer_config.json", "vocab.txt",
                        "training_config.json", "training_log.jsonl", "pretrained_weight_change.json")
    checkpoint_hashes = {name: _hash_file(out_dir / name) for name in checkpoint_files}
    (out_dir / "checkpoint_sha256.json").write_text(json.dumps(checkpoint_hashes, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    router = Router(out_dir)
    trained = [{"id": row["id"], "family": row["family"], "true_label": row["label"],
                **router.predict(row["text"])} for row in dev_rows]
    baseline = []
    for row in dev_rows:
        tick = time.perf_counter()
        label = keyword_baseline(row["text"])
        baseline.append({"id": row["id"], "family": row["family"], "true_label": row["label"],
                         "label": label, "confidence": 1.0,
                         "latency_ms": 1000 * (time.perf_counter() - tick)})
    trained_metrics = _metrics(dev_rows, trained)
    baseline_metrics = _metrics(dev_rows, baseline)
    failures = sorted(trained, key=lambda p: (p["label"] == p["true_label"], p["confidence"]))[:5]
    results = {"trained": trained_metrics, "baseline": baseline_metrics,
               "errors_or_low_confidence": failures,
               "confidence_fallback_threshold": 0.55,
               "threshold_selection": "Chosen before inspecting dev predictions; not calibrated."}
    (out_dir / "dev_trained_predictions.json").write_text(json.dumps(trained, indent=2) + "\n", encoding="utf-8")
    (out_dir / "dev_baseline_predictions.json").write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
    (out_dir / "dev_metrics.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    return results
