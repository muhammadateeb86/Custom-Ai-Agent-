import json
import shutil
import tempfile
import unittest
from pathlib import Path

from solution.decision import Workbench
from solution.ingest import build_foundation
from solution.knowledge import build_graph


ROOT = Path(__file__).resolve().parents[1]


class ConflictTests(unittest.TestCase):
    def test_conflicting_latest_revision_requires_review_until_independent_open_fault(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            data, artifacts = root / "data", root / "artifacts"
            shutil.copytree(ROOT / "data", data)
            event_path = data / "events/telemetry.jsonl"
            base = {"tenant_id": "aster", "event_id": "AS-003-fault", "revision": 2,
                    "asset_id": "AS-003", "event_time": "2026-02-10T08:00:00Z",
                    "recorded_at": "2026-02-14T08:00:00Z", "event_type": "fault",
                    "fault_code": "E42"}
            with event_path.open("a", encoding="utf-8") as stream:
                for status in ("open", "closed"):
                    stream.write(json.dumps({**base, "status": status,
                                             "source_id": f"event:AS-003:fault:r2:{status}"}) + "\n")
            report = build_foundation(data, artifacts)
            build_graph(artifacts)
            self.assertEqual(report["conflicting_event_keys"], 1)
            request = {"tenant_id": "aster", "kind": "service_decision", "asset_ref": "AS-003"}
            workbench = Workbench(artifacts)
            try:
                uncertain = workbench.ask(request)
            finally:
                workbench.close()
            self.assertEqual((uncertain["coverage"], uncertain["recommended_action"]),
                             ("onsite", "needs_review"))
            with event_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps({**base, "event_id": "AS-003-independent", "revision": 1,
                                         "status": "open", "source_id": "event:AS-003:independent:r1"}) + "\n")
            build_foundation(data, artifacts)
            build_graph(artifacts)
            workbench = Workbench(artifacts)
            try:
                resolved_trigger = workbench.ask(request)
            finally:
                workbench.close()
            self.assertEqual(resolved_trigger["recommended_action"], "dispatch")


if __name__ == "__main__":
    unittest.main()
