import tempfile
from pathlib import Path
import unittest

from collector import Database, TASKS, sync
from test_collector import sample, REV
from catalog import (register_source_model, confirm_mapping, refresh_candidates,
                     register_new_variant, summary, sync_arena, export_catalog)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(Path(self.tmp.name) / "faro.sqlite")
        self.addCleanup(self.db.close)

    def anchor_batch(self):
        snapshots = [sample(task, model_name="Synthetic Model (medium)",
                            organization="openai") for task in TASKS]
        self.db.execute("INSERT INTO ingestion_runs(run_id,source,started_at,status) VALUES (?,?,?,?)",
                        ("1", "arena", "2026-01-01", "running"))
        self.db.commit()
        sync(self.db, snapshots, REV, "1")
        return self.db.execute("SELECT model_id FROM catalog_models").fetchone()[0]

    def test_collector_creates_one_model_multiple_capabilities(self):
        model = self.anchor_batch()
        self.assertEqual(summary(self.db)["canonical_models"], 1)
        self.assertEqual(summary(self.db)["active_arena_observations_linked"], 5)
        self.assertEqual(len(summary(self.db)["current_models_by_task"]), 5)
        sync_arena(self.db)
        self.assertEqual(self.db.execute("SELECT model_id FROM catalog_models").fetchone()[0], model)
        self.assertEqual(summary(self.db)["source_identities"], 1)

    def test_cross_source_exact_label_is_not_implicit_link(self):
        model = self.anchor_batch()
        self.assertIsNone(register_source_model(
            self.db, "design_arena", "external-1", "OpenAI", "Synthetic Model (medium)"))
        refresh_candidates(self.db)
        self.assertEqual(self.db.execute("SELECT model_id FROM catalog_candidates").fetchone()[0], model)
        self.assertEqual(summary(self.db)["unresolved_identities"], 1)
        confirm_mapping(self.db, "design_arena", "external-1", model, "Synthetic verified fixture")
        self.assertEqual(summary(self.db)["canonical_models"], 1)
        self.assertEqual(summary(self.db)["unresolved_identities"], 0)

    def test_variants_separate_and_external_expansion(self):
        first = self.anchor_batch()
        register_source_model(self.db, "design_arena", "external-2", "OpenAI", "Synthetic Model (max)")
        refresh_candidates(self.db)
        self.assertEqual(summary(self.db)["suggested_links"], 0)
        second = register_new_variant(self.db, "design_arena", "external-2", "Synthetic variant evidence")
        self.assertNotEqual(first, second)
        self.assertEqual(summary(self.db)["canonical_models"], 2)
        self.assertEqual(summary(self.db)["current_arena_models"], 1)

    def test_wrong_provider_and_missing_evidence_blocked(self):
        model = self.anchor_batch()
        register_source_model(self.db, "design_arena", "external-3", "Google", "Synthetic Model (medium)")
        with self.assertRaises(ValueError):
            confirm_mapping(self.db, "design_arena", "external-3", model, "Synthetic evidence")
        with self.assertRaises(ValueError):
            register_new_variant(self.db, "design_arena", "external-3", "")

    def test_source_metadata_change_cannot_overwrite(self):
        self.anchor_batch()
        register_source_model(self.db, "design_arena", "external-4", "OpenAI", "Synthetic Model (medium)")
        with self.assertRaises(ValueError):
            register_source_model(self.db, "design_arena", "external-4", "OpenAI", "Synthetic Model (max)")

    def test_category_only_labels_not_automatically_anchored(self):
        self.anchor_batch()
        register_source_model(self.db, "arena", "synthetic-old-slug", "OpenAI", "synthetic model (medium)")
        refresh_candidates(self.db)
        self.assertEqual(summary(self.db)["canonical_models"], 1)
        self.assertEqual(summary(self.db)["unresolved_identities"], 1)
        self.assertEqual(summary(self.db)["suggested_links"], 1)

    def test_external_data_excluded_from_arena_export(self):
        self.anchor_batch()
        register_source_model(self.db, "artificial_analysis", "fake-aa", "OpenAI", "Synthetic AA model")
        register_new_variant(self.db, "artificial_analysis", "fake-aa", "Synthetic test evidence")
        path = Path(self.tmp.name) / "export"
        export_catalog(self.db, path)
        for file in path.glob("*.csv"):
            self.assertNotIn("Synthetic AA model", file.read_text(encoding="utf-8-sig"))
            self.assertNotIn("fake-aa", file.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
