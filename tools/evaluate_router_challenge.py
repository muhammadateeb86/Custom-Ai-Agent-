"""Score the separately authored challenge questions without changing training."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from solution.router import Router, _metrics, _rows, keyword_baseline


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--router", type=Path, required=True)
    parser.add_argument("--questions", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    rows = _rows(args.questions)
    model = Router(args.router)
    trained = [{"id": row["id"], "true_label": row["label"], **model.predict(row["text"])} for row in rows]
    baseline = [{"id": row["id"], "true_label": row["label"],
                 "label": keyword_baseline(row["text"]), "confidence": 1.0} for row in rows]
    result = {"description": "Separately authored challenge questions; not an unbiased held-out benchmark.",
              "trained": _metrics(rows, trained), "baseline": _metrics(rows, baseline)}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "trained_predictions.json").write_text(json.dumps(trained, indent=2) + "\n")
    (args.out / "baseline_predictions.json").write_text(json.dumps(baseline, indent=2) + "\n")
    (args.out / "metrics.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({name: {key: result[name][key] for key in ("accuracy", "macro_f1")}
                      for name in ("trained", "baseline")}, indent=2))


if __name__ == "__main__":
    main()
