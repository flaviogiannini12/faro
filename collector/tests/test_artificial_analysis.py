"""Synthetic fixtures only. No Artificial Analysis API data or network requests."""
import copy
import os
import sqlite3
import unittest
from unittest.mock import patch, Mock

from artificial_analysis import BENCHMARKS, ImportFailure, endpoint, ingest, run_live, validate


def synthetic_batch():
    return {benchmark: {"tier": "free", "data": [
        {"id": "test-001", "name": "Synthetic Model A", "slug": "synthetic-a",
         "model_creator": {"id": "test-maker", "name": "Synthetic Creator"},
         "elo": 1000, "ci_95": None},
        {"id": "test-002", "name": "Synthetic Model B", "slug": "synthetic-b",
         "model_creator": {"id": "test-maker", "name": "Synthetic Creator"},
         "elo": 1001, "ci_95": 10},
    ]} for benchmark in BENCHMARKS}


class ArtificialAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.batch = synthetic_batch()

    def save(self, payloads=None, at="2026-01-01T00:00:00+00:00"):
        return ingest(self.db, self.batch if payloads is None else payloads,
                      "synthetic-permission-test-only", at)

    def test_six_distinct_endpoints(self):
        self.assertEqual(len({endpoint(name) for name in BENCHMARKS}), 6)
        self.assertTrue(all(endpoint(name).endswith("/models/free") for name in BENCHMARKS))

    def test_atomic_batch_and_audio_mode(self):
        self.assertEqual(sum(self.save().values()), 12)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_latest").fetchone()[0], 12)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_latest WHERE audio_mode='audio'").fetchone()[0], 4)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_latest WHERE ci_95 IS NULL").fetchone()[0], 6)

    def test_idempotent_observations_and_fresh_timestamp(self):
        self.save()
        self.save(at="2026-01-02T00:00:00+00:00")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_observations").fetchone()[0], 12)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_runs").fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT DISTINCT fetched_at FROM aa_latest").fetchone()[0], "2026-01-02T00:00:00+00:00")

    def test_changed_snapshot_keeps_history(self):
        self.save()
        self.batch["text-to-image"]["data"][0]["elo"] = 1020
        self.save()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_snapshots").fetchone()[0], 7)
        self.assertEqual(self.db.execute("SELECT elo FROM aa_latest WHERE benchmark='text-to-image' AND model_id='test-001'").fetchone()[0], 1020)

    def test_incomplete_or_invalid_batch_keeps_previous(self):
        self.save()
        incomplete = copy.deepcopy(self.batch)
        del incomplete["text-to-image"]
        with self.assertRaises(ImportFailure):
            self.save(incomplete)
        self.batch["text-to-video"]["data"][0]["elo"] = float("nan")
        with self.assertRaises(ImportFailure):
            self.save()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM aa_runs").fetchone()[0], 1)

    def test_duplicate_and_invalid_values(self):
        payload = self.batch["text-to-image"]
        duplicate = copy.deepcopy(payload)
        duplicate["data"].append(duplicate["data"][0])
        with self.assertRaises(ImportFailure):
            validate(duplicate)
        payload["data"][0]["elo"] = True
        with self.assertRaises(ImportFailure):
            validate(payload)

    def test_no_authorization_no_network(self):
        fetcher = Mock()
        with patch.dict(os.environ, {"AA_API_KEY": "test-only"}):
            with self.assertRaises(ImportFailure):
                run_live(None, False, fetcher=fetcher)
        fetcher.assert_not_called()


if __name__ == "__main__":
    unittest.main()
