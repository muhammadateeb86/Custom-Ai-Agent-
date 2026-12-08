import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from solution.ingest import build_foundation
from solution.sql_store import open_store, resolve_asset, spend


ROOT = Path(__file__).resolve().parents[1]


class FoundationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.temp.name)
        cls.first = build_foundation(ROOT / "data", cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_ingestion_quarantine_and_stable_rebuild(self):
        with closing(open_store(self.out)) as db:
            first_ids = [r[0] for r in db.execute("SELECT source_id FROM events ORDER BY tenant_id,event_id,revision")]
            self.assertEqual(len(first_ids), 90)
        report_before = (self.out / "ingestion_report.json").read_bytes()
        second = build_foundation(ROOT / "data", self.out)
        with closing(open_store(self.out)) as db:
            second_ids = [r[0] for r in db.execute("SELECT source_id FROM events ORDER BY tenant_id,event_id,revision")]
        self.assertEqual(self.first, second)
        self.assertEqual(first_ids, second_ids)
        self.assertEqual(report_before, (self.out / "ingestion_report.json").read_bytes())
        self.assertEqual(second["duplicate_counts"]["events"], 1)
        quarantine = json.loads((self.out / "quarantine.json").read_text())
        self.assertEqual(len(quarantine), 2)
        self.assertEqual({item["reason"] for item in quarantine}, {"orphan asset", "timestamp must be UTC with Z suffix"})

    def test_exact_spend_and_empty_range(self):
        with closing(open_store(self.out)) as db:
            result = spend(db, "aster", "2026-01-01", "2026-02-28", "2026-02-15")
            self.assertEqual((result["value_cents"], result["contributing_count"]), (151116, 69))
            self.assertEqual(result["sql_params"], ["aster", "2026-01-01", "2026-02-28", "2026-02-15"])
            empty = spend(db, "aster", "2024-01-01", "2024-01-31", "2026-02-15")
            self.assertEqual((empty["value_cents"], empty["contributing_count"]), (0, 0))
            with self.assertRaises(ValueError):
                spend(db, "aster", "2026-02-28", "2026-01-01", "2026-02-15")
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM invoices")

    def test_alias_and_tenant_boundary(self):
        with closing(open_store(self.out)) as db:
            self.assertEqual(resolve_asset(db, "aster", "  CoBaLt  "),
                             {"status": "needs_clarification", "candidates": ["AS-003", "AS-004"]})
            self.assertEqual(resolve_asset(db, "aster", "BO-001"), {"status": "forbidden"})
            self.assertEqual(resolve_asset(db, "aster", "NONEXISTENT"), {"status": "not_found"})
            self.assertEqual(resolve_asset(db, "aster", "ASSN00001"),
                             {"status": "answered", "asset_id": "AS-001"})


if __name__ == "__main__":
    unittest.main()
