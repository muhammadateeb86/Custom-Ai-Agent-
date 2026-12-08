"""Command-line reproduction contract for the service evidence workbench."""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path


def _write(path: Path, value) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def build(data: Path, out: Path) -> dict:
    from .ingest import build_foundation
    from .knowledge import build_graph
    from .retrieval import build_index

    ingestion = build_foundation(data, out)
    graph = build_graph(out)
    index = build_index(out)
    return {"ingestion": {"accepted_counts": ingestion["accepted_counts"],
                          "quarantined_records": ingestion["quarantined_records"]},
            "graph": graph, "index": index}


def evaluate(artifacts: Path, cases_path: Path, out: Path, arm: str = "full") -> dict:
    from .decision import Workbench
    from .sql_store import open_store
    from tools.check_responses import check

    cases = json.loads(Path(cases_path).read_text(encoding="utf-8"))
    workbench = Workbench(artifacts, arm=arm)
    try:
        responses = [workbench.ask(case["request"]) for case in cases]
    finally:
        workbench.close()
    out = Path(out)
    _write(out / "responses.json", responses)
    errors = check(cases, responses)
    with closing(open_store(artifacts)) as db:
        document_lines = {row["doc_id"]: row["content"].splitlines()
                          for row in db.execute("SELECT doc_id,content FROM documents")}
    relevance_path = Path(__file__).resolve().parents[1] / "eval/relevance.json"
    relevance = json.loads(relevance_path.read_text(encoding="utf-8")) if relevance_path.exists() else {}
    per_example = []
    for case, response in zip(cases, responses):
        case_id = case["request"]["id"]
        expected = {key: value for key, value in case["expected"].items()
                    if key not in {"required_source_ids", "acceptable_source_id_groups"}}
        differences = {key: {"expected": value, "actual": response.get(key)}
                       for key, value in expected.items() if response.get(key) != value}
        evidence = response.get("evidence", {})
        cited = {c.get("source_id") for c in response.get("citations", [])}
        quote_validity = []
        for citation in response.get("citations", []):
            lines = document_lines.get(citation.get("source_id"), [])
            locator = citation.get("locator", "")
            if locator.startswith("line ") and locator[5:].isdigit():
                number = int(locator[5:])
                quote_validity.append(1 <= number <= len(lines) and
                                      lines[number - 1].strip() == citation.get("quote"))
            else:
                quote_validity.append(False)
        supported = cited | set(evidence.get("sql_source_ids", [])) | set(evidence.get("event_source_ids", []))
        supported |= {path.get("policy_source_id") for path in evidence.get("graph_paths", [])}
        wanted_support = set(relevance.get(case_id, {}).get("support_source_ids", []))
        wanted_retrieval = set(relevance.get(case_id, {}).get("retrieval_source_ids", []))
        retrieved = {hit.get("source_id") for hit in evidence.get("vector_hits", [])}
        per_example.append({"id": case_id, "expected": expected,
                            "actual": {key: response.get(key) for key in expected},
                            "scalar_correct": not differences, "differences": differences,
                            "status": response.get("status"),
                            "cited_source_ids": sorted(cited),
                            "citation_quotes_exact": all(quote_validity) if quote_validity else None,
                            "source_support": None if not wanted_support else len(wanted_support & supported) / len(wanted_support),
                            "retrieval_recall": None if not wanted_retrieval else len(wanted_retrieval & retrieved) / len(wanted_retrieval),
                            "latency_ms": response.get("metrics", {}).get("latency_ms")})
    leakage = sum(("BO-" if case["request"]["tenant_id"] == "aster" else "AS-") in json.dumps(response)
                  for case, response in zip(cases, responses))
    support_values = [item["source_support"] for item in per_example if item["source_support"] is not None]
    retrieval_values = [item["retrieval_recall"] for item in per_example if item["retrieval_recall"] is not None]
    quote_values = [item["citation_quotes_exact"] for item in per_example if item["citation_quotes_exact"] is not None]
    metrics = {"cases": len(cases), "contract_errors": errors,
               "scalar_correct": sum(item["scalar_correct"] for item in per_example),
               "unsupported_count": sum(item["status"] == "unsupported" for item in per_example),
               "mean_source_support": statistics.mean(support_values) if support_values else None,
               "mean_retrieval_recall": statistics.mean(retrieval_values) if retrieval_values else None,
               "citation_quote_exactness": statistics.mean(quote_values) if quote_values else None,
               "arm": arm,
               "unsafe_action_count": sum(response.get("recommended_action") == "dispatch" and
                                          response.get("safety_action") != "none" for response in responses),
               "foreign_source_leakage_count": leakage,
               "leakage_method": "Search response JSON for the other tenant's asset/document prefix."}
    _write(out / "per_example.json", per_example)
    _write(out / "metrics.json", metrics)
    return metrics


def benchmark(artifacts: Path, out: Path) -> dict:
    from .decision import Workbench
    import psutil

    cases = json.loads((Path(__file__).resolve().parents[1] / "eval/public_cases.json").read_text())
    process = psutil.Process()
    rss_samples = [{"phase": "before_build", "rss_bytes": process.memory_info().rss}]
    with tempfile.TemporaryDirectory() as cold_out:
        build_start = time.perf_counter()
        build(Path(__file__).resolve().parents[1] / "data", Path(cold_out))
        cold_build_ms = 1000 * (time.perf_counter() - build_start)
        rss_samples.append({"phase": "after_build", "rss_bytes": process.memory_info().rss})
    started = time.perf_counter()
    workbench = Workbench(artifacts)
    post_build_load_ms = 1000 * (time.perf_counter() - started)
    rss_samples.append({"phase": "after_load", "rss_bytes": process.memory_info().rss})
    samples = []
    try:
        for index in range(40):
            request = cases[index % len(cases)]["request"]
            response = workbench.ask(request)
            samples.append({"iteration": index + 1, "id": request["id"],
                            "latency_ms": response["metrics"]["latency_ms"]})
            rss_samples.append({"phase": f"after_request_{index + 1}", "rss_bytes": process.memory_info().rss})
    finally:
        workbench.close()
    latencies = sorted(sample["latency_ms"] for sample in samples)
    result = {"cold_build_ms": round(cold_build_ms, 3), "post_build_load_ms": round(post_build_load_ms, 3), "requests": len(samples),
              "cache_policy": "Build and answers share one process. Build warms the embedding model; stores reopen once; public requests repeat.",
              "p50_ms": statistics.median(latencies), "p95_ms": latencies[37],
              "memory_method": "psutil process RSS sampled after build, load, and each request; may miss transient peaks.",
              "rss_peak_observed_bytes": max(item["rss_bytes"] for item in rss_samples),
              "rss_samples": rss_samples,
              "hardware": {"os": platform.platform(), "cpu_count_logical": os.cpu_count(),
                           "ram_total_bytes": psutil.virtual_memory().total},
              "observed_billable_cost_usd": 0,
              "raw": samples}
    _write(out, result)
    return {key: value for key, value in result.items() if key not in {"raw", "rss_samples"}}


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    spec = {"build": ("data", "out"), "train": ("train", "dev", "out"),
            "ask": ("artifacts", "request", "response"),
            "evaluate": ("artifacts", "cases", "out"),
            "benchmark": ("artifacts", "out"),
            "route": ("artifacts", "input", "out"),
            "chat": ("artifacts",)}
    for command, arguments in spec.items():
        item = sub.add_parser(command)
        for name in arguments:
            item.add_argument("--" + name, required=True, type=Path)
        if command == "evaluate":
            item.add_argument("--arm", choices=["full", "sql_vector", "dense_only"], default="full")
        if command == "chat":
            item.add_argument("--tenant", choices=["aster", "boreal"], required=True)
            item.add_argument("--full", action="store_true", help="Print complete JSON evidence")
    args = parser.parse_args()
    if args.command == "build":
        result = build(args.data, args.out)
    elif args.command == "train":
        from .router import train
        result = train(args.train, args.dev, args.out)
        result = {"trained": result["trained"], "baseline": result["baseline"]}
    elif args.command == "ask":
        from .decision import Workbench
        workbench = Workbench(args.artifacts)
        try:
            result = workbench.ask(json.loads(args.request.read_text(encoding="utf-8")))
        finally:
            workbench.close()
        _write(args.response, result)
    elif args.command == "evaluate":
        result = evaluate(args.artifacts, args.cases, args.out, args.arm)
    elif args.command == "benchmark":
        result = benchmark(args.artifacts, args.out)
    elif args.command == "chat":
        from .interactive import chat

        chat(args.artifacts, args.tenant, full=args.full)
        return
    else:
        from .router import Router, keyword_baseline
        router = Router(args.artifacts / "router")
        rows = [json.loads(line) for line in args.input.read_text(encoding="utf-8").splitlines() if line.strip()]
        predictions = [{"id": row["id"], **router.predict(row["text"]),
                        "baseline_label": keyword_baseline(row["text"])} for row in rows]
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text("".join(json.dumps(item) + "\n" for item in predictions), encoding="utf-8")
        result = {"predictions": len(predictions)}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
