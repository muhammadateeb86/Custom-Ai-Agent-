"""Automated before/after telemetry update across SQL, graph and vectors."""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from solution.cli import build
from solution.decision import Workbench


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    request = {"id": "UPDATE-AS-003", "tenant_id": "aster", "kind": "service_decision",
               "asset_ref": "AS-003", "question": "What should service do for AS-003?",
               "as_of": "2026-02-15T12:00:00Z", "known_at": "2026-02-15T12:00:00Z"}
    correction = {"tenant_id": "aster", "event_id": "AS-003-fault", "revision": 2,
                  "asset_id": "AS-003", "event_time": "2026-02-10T08:00:00Z",
                  "recorded_at": "2026-02-14T08:00:00Z", "event_type": "fault",
                  "fault_code": "E42", "status": "closed", "source_id": "event:AS-003:fault:r2"}
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        data = root / "data"
        artifacts = root / "artifacts"
        shutil.copytree(ROOT / "data", data)
        before_build = build(data, artifacts)
        workbench = Workbench(artifacts)
        try:
            before = workbench.ask(request)
        finally:
            workbench.close()
        with (data / "events/telemetry.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(correction) + "\n")
        after_build = build(data, artifacts)
        workbench = Workbench(artifacts)
        try:
            after = workbench.ask(request)
        finally:
            workbench.close()
    result = {"request": request, "appended_correction": correction,
              "before": {"action": before["recommended_action"],
                         "event_source_ids": before["evidence"]["event_source_ids"],
                         "graph_triples": before_build["graph"]["triples"],
                         "vector_points": before_build["index"]["point_count"]},
              "after": {"action": after["recommended_action"],
                        "event_source_ids": after["evidence"]["event_source_ids"],
                        "graph_triples": after_build["graph"]["triples"],
                        "vector_points": after_build["index"]["point_count"]},
              "method": "Copied immutable input, appended one correction, ran the same automated build command twice.",
              "passed": before["recommended_action"] == "dispatch" and
                        after["recommended_action"] == "remote" and
                        "event:AS-003:fault:r2" in after["evidence"]["event_source_ids"] and
                        after_build["index"]["point_count"] == before_build["index"]["point_count"] + 1}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    raise SystemExit(not result["passed"])


if __name__ == "__main__":
    main()
