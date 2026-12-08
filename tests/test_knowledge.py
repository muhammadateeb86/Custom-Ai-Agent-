import json
import tempfile
import unittest
from pathlib import Path

from rdflib import Graph

from solution.ingest import build_foundation
from solution.knowledge import build_graph, load_graph, policy_paths, validation_summary


ROOT = Path(__file__).resolve().parents[1]


class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        build_foundation(ROOT / "data", cls.out)
        cls.report = build_graph(cls.out)
        cls.graph = load_graph(cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_real_graph_path_and_temporal_policy(self):
        current = policy_paths(self.graph, "aster", "AS-004", "2026-02-15", "2026-02-15T12:00:00Z")
        self.assertEqual([p["policy_source_id"] for p in current], ["AS-POL-2"])
        self.assertEqual([e["type"] for e in current[0]["edges"]], ["hasContract", "coveredByPolicy"])
        self.assertEqual([e["source_id"] for e in current[0]["edges"]], ["asset:AS-004", "AS-POL-2"])
        prior = policy_paths(self.graph, "aster", "AS-004", "2026-01-31", "2026-01-31T12:00:00Z")
        self.assertEqual([p["policy_source_id"] for p in prior], ["AS-POL-1"])
        unavailable = policy_paths(self.graph, "aster", "AS-004", "2026-02-15", "2026-01-20T12:00:00Z")
        self.assertEqual(unavailable, [])
        self.assertEqual(policy_paths(self.graph, "aster", "BO-004", "2026-02-15", "2026-02-15T12:00:00Z"), [])

    def test_shacl_fixtures(self):
        fixtures = json.loads((self.out / "fixture_validation.json").read_text())
        self.assertTrue(fixtures["valid"]["conforms"])
        self.assertFalse(fixtures["invalid"]["conforms"])
        messages = " ".join(v["message"] for v in fixtures["invalid"]["violations"])
        self.assertIn("same tenant", messages)
        self.assertIn("sourceId", messages)
        self.assertIn("contentHash", messages)
        self.assertTrue(self.report["validation_conforms"])


if __name__ == "__main__":
    unittest.main()
