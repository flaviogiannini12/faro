import io
from pathlib import Path
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

from collector import Database, TASKS, parse_snapshot, sync, export

REV = "a" * 40


def sample(task, day="2026-01-01", **changes):
    row = {
        "model_name": f"Test Model {task}", "organization": "test-provider",
        "license": "Proprietary", "rating": 1100.0, "rating_lower": 1090.0,
        "rating_upper": 1110.0, "variance": 4.0, "vote_count": 500,
        "rank": 1, "category": "overall", "leaderboard_publish_date": day,
    }
    row.update(changes)
    buffer = io.BytesIO()
    pq.write_table(pa.Table.from_pylist([row]), buffer)
    return parse_snapshot(task, REV, "https://example.test/data.parquet", buffer.getvalue())


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.db = Database(self.path / "test.sqlite")

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def batch(self, run_id, day="2026-01-01", **changes):
        rows = [sample(task, day, **changes) for task in TASKS]
        self.db.execute("INSERT INTO ingestion_runs(run_id,source,started_at,status) VALUES (?,?,?,?)",
                        (run_id, "arena", "2026-01-01", "running"))
        self.db.commit()
        try:
            sync(self.db, rows, REV, run_id)
        except Exception:
            self.db.rollback()
            raise

    def count(self, table_name):
        return self.db.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]

    def test_import_idempotent(self):
        self.batch("1")
        self.batch("2")
        self.assertEqual(self.count("snapshots"), 5)
        self.assertEqual(self.count("observations"), 5)
        self.assertEqual(self.count("active_snapshots"), 5)
        self.assertEqual(export(self.db, self.path / "export")["active_observations"], 5)

    def test_changed_snapshot_keeps_history(self):
        self.batch("1")
        self.batch("2", day="2026-01-02", rating=1105.0)
        self.assertEqual(self.count("snapshots"), 10)
        self.assertEqual(self.count("observations"), 10)
        self.assertEqual(export(self.db, self.path / "export")["active_observations"], 5)

    def test_reject_older_snapshot(self):
        self.batch("1", day="2026-01-02")
        with self.assertRaises(ValueError):
            self.batch("2", day="2026-01-01")
        self.assertEqual(self.count("observations"), 5)
        self.assertEqual(export(self.db, self.path / "export")["active_observations"], 5)

    def test_reject_incomplete_batch(self):
        self.batch("1")
        with self.assertRaises(ValueError):
            sync(self.db, [sample(TASKS[0])], REV, "2")
        self.assertEqual(self.count("active_snapshots"), 5)

    def test_reject_invalid_ci(self):
        with self.assertRaises(ValueError):
            sample(TASKS[0], rating=1200.0)

    def test_names_not_fuzzy_matched(self):
        a = sample(TASKS[0], model_name="Model 2 (medium)")
        b = sample(TASKS[0], model_name="Model 2 (max)")
        self.assertNotEqual(a.rows[0]["source_model_id"], b.rows[0]["source_model_id"])


if __name__ == "__main__":
    unittest.main()
