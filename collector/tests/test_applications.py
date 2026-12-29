import copy
from pathlib import Path
import tempfile
import unittest

from collector import Database
from catalog import register_source_model
from applications import initialize, ingest, summary, export


def synthetic_seed():
    url="https://example.test/pricing"
    apps=[dict(id="test-a",name="Synthetic App",billing_group="test-group",
               website="https://example.test",pricing_url=url,evidence_url=url,
               kind="multi_model",tasks=["text_to_image"],status="listed",note="fixture"),
          dict(id="test-b",name="Synthetic App B",billing_group="test-group",
               website="https://example.test/b",pricing_url=url,evidence_url=url,
               kind="direct",tasks=["image_edit"],status="listed",note="shared billing")]
    offers=[dict(app_id="test-a",offered_label="Synthetic Model",provider="test-provider",
                 target="Synthetic Model",evidence_url=url,match="documented_name",note="fixture"),
            dict(app_id="test-b",offered_label="Synthetic Model Maybe",provider="test-provider",
                 target="Synthetic Model",evidence_url=url,match="candidate",note="not verified")]
    plans=[dict(billing_group="test-group",plan_name="Free",price_minor=0,currency="USD",
                price_kind="exact",allowance_quantity=10,allowance_unit="credits",
                allowance_period="one_time",tax="unknown",evidence_url=url,note="fixture"),
           dict(billing_group="test-group",plan_name="Paid",price_minor=1000,currency="USD",
                price_kind="exact",allowance_quantity=None,allowance_unit="unspecified",
                allowance_period="unspecified",tax="unknown",evidence_url=url,note="fixture")]
    return dict(as_of="2026-01-01",market="Synthetic market",method="Synthetic fixture",
                apps=apps,offers=offers,plans=plans,api_pricing_sources=[])


class AppCatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db=Database(Path(self.tmp.name)/"test.sqlite")
        self.addCleanup(self.db.close)
        register_source_model(self.db,"arena","synthetic-1","test-provider","Synthetic Model",anchor=True)
        initialize(self.db)
        self.db.commit()
        self.seed=synthetic_seed()

    def save(self, data=None):
        try:
            run=ingest(self.db,self.seed if data is None else data)
            self.db.commit()
            return run
        except Exception:
            self.db.rollback()
            raise

    def test_shared_billing_and_idempotency(self):
        self.assertEqual(self.save(),self.save())
        s=summary(self.db)
        self.assertEqual(s["apps"],2)
        self.assertEqual(s["billing_groups_with_prices"],1)
        self.assertEqual(s["monthly_plan_facts"],2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM commercial_price_runs").fetchone()[0],1)

    def test_distinct_matching_statuses(self):
        self.save()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM commercial_app_offers WHERE model_id IS NOT NULL").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM commercial_app_offers WHERE candidate_model_id IS NOT NULL").fetchone()[0],1)

    def test_free_credits_are_one_time_and_unknown_is_null(self):
        self.save()
        free=self.db.execute("SELECT price_minor,allowance_quantity,allowance_period FROM commercial_current_plans WHERE plan_name='Free'").fetchone()
        paid=self.db.execute("SELECT allowance_quantity FROM commercial_current_plans WHERE plan_name='Paid'").fetchone()
        self.assertEqual(tuple(free),(0,10.0,"one_time"))
        self.assertIsNone(paid[0])

    def test_price_updates_keep_history_and_do_not_mix_snapshots(self):
        self.save()
        update=copy.deepcopy(self.seed)
        update["as_of"]="2026-01-02"
        update["plans"]=[update["plans"][1]]
        update["plans"][0]["price_minor"]=1200
        self.save(update)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM commercial_monthly_plans").fetchone()[0],3)
        self.assertEqual(self.db.execute("SELECT price_minor FROM commercial_current_plans").fetchone()[0],1200)
        self.assertEqual(summary(self.db)["monthly_plan_facts"],1)

    def test_invalid_units_and_targets_rejected(self):
        broken=copy.deepcopy(self.seed)
        broken["plans"][0]["allowance_period"]="unspecified"
        with self.assertRaises(ValueError):
            self.save(broken)
        broken=copy.deepcopy(self.seed)
        broken["offers"][0]["target"]="Wrong variant"
        with self.assertRaises(ValueError):
            self.save(broken)
        self.assertEqual(summary(self.db)["apps"],0)

    def test_retired_app_and_old_snapshot_rejected(self):
        broken=copy.deepcopy(self.seed)
        broken["apps"][0]["status"]="retired"
        with self.assertRaises(ValueError):
            self.save(broken)
        self.seed["as_of"]="2026-01-02"
        self.save()
        older=copy.deepcopy(self.seed)
        older["as_of"]="2026-01-01"
        with self.assertRaises(ValueError):
            self.save(older)

    def test_export_contains_refs_and_price_units(self):
        self.save()
        out=Path(self.tmp.name)/"out"
        export(self.db,out)
        t=(out/"monthly_plans.csv").read_text(encoding="utf-8-sig")
        self.assertIn("one_time",t)
        self.assertIn("https://example.test/pricing",t)
        self.assertIn("allowance_unit",t)


if __name__=="__main__":
    unittest.main()
