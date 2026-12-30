import copy
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

import advanced
import refresh
import usage
from collector import Database


class MediaCollectorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=Database(Path(self.temp.name)/"test.sqlite")
        self.addCleanup(self.db.close)

    def fake_fetch(self,url):
        if url==advanced.IMAGE_URL:
            return {"data":[{"id":"test/picture","name":"Test: Picture"}]}
        if url==advanced.VIDEO_URL:
            return {"data":[{"id":"test/movie","name":"Test: Movie",
                             "pricing_skus":{"cents_per_second_output_720p":"3.5",
                                             "duration_seconds_1080p":"0.08"}}]}
        if url==advanced.IMAGE_URL+"/test/picture/endpoints":
            return {"id":"test/picture","endpoints":[{"provider_tag":"test",
                "pricing":[{"billable":"output_image","unit":"image","cost_usd":"0.03","variant":"1K"},
                           {"billable":"input_text","unit":"token","cost_usd":"0.000002"}]}]}
        raise AssertionError(url)

    def test_api_conversion_components_and_distinct_units(self):
        data=advanced.collect_openrouter(self.fake_fetch)
        result=advanced.ingest(self.db,"openrouter_price",data,"2026-12-29")
        self.assertEqual(result["models"],2)
        self.assertEqual(result["components"],4)
        prices=dict(self.db.execute("SELECT original_key,usd_per_unit FROM api_price_current"))
        self.assertEqual(Decimal(prices["cents_per_second_output_720p"]),Decimal("0.035"))
        self.assertEqual(Decimal(prices["duration_seconds_1080p"]),Decimal("0.08"))
        self.assertEqual(Decimal(prices["output_image"]),Decimal("0.03"))
        self.assertEqual(Decimal(prices["input_text"]),Decimal("0.000002"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM api_price_current WHERE model_id IS NULL").fetchone()[0],4)

    def test_price_snapshot_atomic_and_history(self):
        models=advanced.collect_openrouter(self.fake_fetch)
        one=advanced.ingest(self.db,"openrouter_price",models,"2026-12-28")
        self.assertEqual(advanced.ingest(self.db,"openrouter_price",models,"2026-12-28"),one)
        newer=copy.deepcopy(models)
        newer[0]["components"][0]=advanced.component("test","output_image","image","0.05")
        two=advanced.ingest(self.db,"openrouter_price",newer,"2026-12-29")
        advanced.ingest(self.db,"openrouter_price",models,"2026-12-27")
        self.assertEqual(self.db.execute("SELECT snapshot_id FROM api_price_active").fetchone()[0],two["snapshot"])
        broken=copy.deepcopy(newer)
        broken[0]["label"]="Other identity"
        with self.assertRaises(ValueError):
            advanced.ingest(self.db,"openrouter_price",broken,"2026-12-30")
        self.assertEqual(self.db.execute("SELECT snapshot_id FROM api_price_active").fetchone()[0],two["snapshot"])

    def test_invalid_prices_and_empty_catalog_rejected(self):
        for v in ("NaN","-0.1","Infinity",True):
            with self.assertRaises(ValueError):
                advanced.money(v)
        with self.assertRaises(ValueError):
            advanced.model_list({"data":[]})
        with self.assertRaises(ValueError):
            advanced.parse_image({"id":"test/picture"},{"id":"test/other","endpoints":[]},"https://example.test/")

    def test_runway_credits(self):
        advanced.ingest(self.db,"runway_price",advanced.runway_seed(),"2026-12-29")
        rate=self.db.execute("SELECT usd_per_unit FROM api_price_current WHERE upstream_id='gen4.5'").fetchone()[0]
        self.assertEqual(Decimal(rate)*5,Decimal("0.60"))
        rate=self.db.execute("SELECT usd_per_unit FROM api_price_current WHERE upstream_id='muse_image_2'").fetchone()[0]
        self.assertEqual(Decimal(rate),Decimal("0.01"))
        self.assertEqual(Decimal(advanced.estimate_runway(self.db,"gen4.5","video",None,5)["usd"]),Decimal("0.60"))
        self.assertEqual(Decimal(advanced.estimate_runway(self.db,"gen4_image","image","1080p",1)["usd"]),Decimal("0.08"))
        with self.assertRaises(ValueError):
            advanced.estimate_runway(self.db,"gen4_image","image",None,1)

    def test_usage_observations_and_provenance(self):
        seed=json.loads(usage.SEED.read_text())
        self.assertEqual(usage.ingest(self.db,seed),{"image":10,"video":10})
        self.assertEqual(usage.ingest(self.db,seed),{"image":10,"video":10})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM usage_current").fetchone()[0],20)
        row=self.db.execute("SELECT displayed_count,approximate_count,window_start,window_end,license_name FROM usage_current WHERE category='image' AND rank=1").fetchone()
        self.assertEqual(row,("3.04M",3040000,"2026-12-22","2026-12-28","CC BY 4.0"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM usage_current WHERE model_id IS NOT NULL").fetchone()[0],0)

    def test_usage_guardrails(self):
        seed=json.loads(usage.SEED.read_text())
        usage.ingest(self.db,seed)
        bad=copy.deepcopy(seed)
        bad["observed_date"]="2026-12-30"
        bad["categories"]["video"]["rows"][1][2]="0"
        with self.assertRaises(ValueError):
            usage.ingest(self.db,bad)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM usage_current").fetchone()[0],20)
        for value in ("0","NaN","text","-3K"):
            with self.assertRaises(ValueError):
                usage.parse_count(value)

    def test_refresh_and_lock(self):
        result=refresh.run_once(self.db,arena=lambda db:"fake",
                                pricing=lambda:advanced.collect_openrouter(self.fake_fetch), fx=lambda db:{"rate":"1.0"})
        self.assertEqual(sum(r["status"]=="ok" for r in result),4)
        self.assertEqual(sum(r["status"]=="blocked" for r in result),len(refresh.BLOCKED))
        active=self.db.execute("SELECT snapshot_id FROM api_price_active WHERE source='openrouter_price'").fetchone()[0]
        def fail():
            raise OSError("fake failure")
        result=refresh.run_once(self.db,["openrouter_price"],pricing=fail)
        self.assertEqual(result[0]["status"],"failed")
        self.assertEqual(self.db.execute("SELECT snapshot_id FROM api_price_active WHERE source='openrouter_price'").fetchone()[0],active)
        job=next(j for j in refresh.status(self.db) if j["job"]=="openrouter_price")
        self.assertEqual(job["status"],"failed")
        self.assertIsNotNone(job["last_ok"])
        path=Path(self.temp.name)/"test.sqlite"
        with refresh.lock(path):
            with self.assertRaises(FileExistsError):
                with refresh.lock(path):
                    pass
        self.assertFalse(path.with_suffix(".sqlite.refresh.lock").exists())


if __name__=="__main__":
    unittest.main()
