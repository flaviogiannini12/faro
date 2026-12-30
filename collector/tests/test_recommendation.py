import copy
from datetime import date
from decimal import Decimal
import io
import json
from pathlib import Path
import tempfile
import unittest

import pyarrow as pa
import pyarrow.parquet as pq

import advanced
import applications
from collector import Database,TASKS,parse_snapshot,sync
import matching
import normalization as norm
import recommendation as rec
import usage
from test_collector import REV,sample
from test_applications import synthetic_seed

DAY=date(2026,12,30)


def bench(task,models):
    rows=[]
    for rank,(name,publisher,rating) in enumerate(models,1):
        rows.append(dict(model_name=name,organization=publisher,license="Proprietary",
            rating=float(rating),rating_lower=float(rating-10),rating_upper=float(rating+10),
            variance=4.,vote_count=500,rank=rank,category="overall",leaderboard_publish_date="2026-12-29"))
    buf=io.BytesIO(); pq.write_table(pa.Table.from_pylist(rows),buf)
    return parse_snapshot(task,REV,"https://example.test/benchmark",buf.getvalue())


def price(mid,name,media="image",price="0.05",extra=None,resolutions=("1K","2K")):
    row=dict(id=mid,name=name,supported_parameters={"resolution":{"values":list(resolutions)},
        "input_references":{"min":0,"max":2}})
    components=[advanced.component("test","output_image","image",price)]
    if extra: components.append(extra)
    return advanced.base_model(media,row,"https://openrouter.ai/api/v1/images/models",components)


class RecommendationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db=Database(Path(self.temp.name)/"test.sqlite")
        self.addCleanup(self.db.close)
        models=[("Synthetic Model","test-provider",1300),
                ("Other Model","test-provider",1100),
                ("GPT-Image-2.5 Flare","openai",1200),
                ("GPT-Image-2.6 Flare (Medium)","openai",1000)]
        snaps=[bench(t,models) if t=="text_to_image" else sample(t,"2026-12-29") for t in TASKS]
        self.db.execute("INSERT INTO ingestion_runs(run_id,source,started_at,status) VALUES (?,?,?,?)",
                        ("1","arena","2026-12-29","running")); self.db.commit()
        sync(self.db,snaps,REV,"1")
        advanced.ingest(self.db,"openrouter_price",[
            price("test-provider/synthetic","Test: Synthetic Model"),
            price("test-provider/other","Test: Other Model",price="0.01"),
            price("openai/gpt-image-2.5-flare","OpenAI: GPT Image 2.5 Flare",
                extra=advanced.component("test","input_text","token","0.001")),
            price("openai/gpt-image-2.6-flare","OpenAI: GPT Image 2.6 Flare"),
            price("test-provider/wrong-media","Test: Synthetic Model","video"),
        ],"2026-12-29")
        usage.ingest(self.db,json.loads(usage.SEED.read_text()))
        seed=synthetic_seed(); seed["as_of"]="2026-12-29"
        seed["plans"][1].update(allowance_quantity=1000,allowance_unit="credits",allowance_period="month")
        applications.initialize(self.db); applications.ingest(self.db,seed); self.db.commit()

    def basic(self,**changes):
        return dict(level="basic",format="image",task="text_to_image",monthly_budget="20",priority="quality") | changes

    def advanced(self,**changes):
        return dict(level="advanced",format="image",task="text_to_image",api_budget="0.10",
                    resolution="standard",control="prompt",priority="balanced") | changes

    def test_exact_and_alias_not_revision_or_wrong_media(self):
        summary,_=matching.rebuild(self.db)
        linked=self.db.execute("SELECT source_label,arena_label,method,scope FROM comparison_model_links WHERE source='openrouter_price'").fetchall()
        self.assertEqual(len(linked),3)
        self.assertIn(("GPT Image 2.5 Flare","GPT-Image-2.5 Flare","reviewed_alias","named_variant_only"),linked)
        self.assertFalse(any("2.6" in r[0] for r in linked))
        self.assertFalse(any(r[0]=="Synthetic Model" and r[1]!="Synthetic Model" for r in linked))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM catalog_source_models WHERE source='openrouter_price' AND model_id IS NOT NULL").fetchone()[0],0)
        self.assertEqual(matching.rebuild(self.db)[0],summary)

    def test_percentiles_direction_ties_and_singleton(self):
        self.assertEqual(norm.percentiles({"a":30,"b":20,"c":20,"d":10}),{"d":0.0,"b":50.0,"c":50.0,"a":100.0})
        self.assertEqual(norm.percentiles({"a":Decimal(5),"b":Decimal(1)},False),{"a":0.0,"b":100.0})
        self.assertEqual(norm.percentiles({"a":1}),{"a":None})

    def test_quality_keeps_raw_task_votes(self):
        data=norm.quality(self.db,DAY)
        mid=self.db.execute("SELECT model_id FROM catalog_models WHERE model_name='Synthetic Model'").fetchone()[0]
        self.assertEqual(data[mid,"text_to_image"]["score"],100)
        self.assertEqual(data[mid,"text_to_image"]["raw_rating"],1300)
        self.assertNotIn((mid,"text_to_video"),data)
        self.assertEqual(norm.quality(self.db,date(2027,3,1)),{})

    def test_missing_metric_does_not_create_point_score(self):
        a=norm.score_interval({"quality":80,"cost":80,"usage":None},rec.WEIGHTS["balanced"])
        self.assertEqual((a["lower"],a["upper"],a["coverage"],a["point"]),(72.,82.,.9,None))
        self.assertEqual(a["missing"],["usage"])

    def test_fx_and_budget_staleness(self):
        self.assertEqual(norm.eur(Decimal("1.0662"),"USD",norm.fx_record(DAY)),Decimal(1))
        self.assertIsNone(norm.eur(1,"USD",norm.fx_record(date(2027,1,6))))
        self.assertEqual(norm.eur(0,"USD",norm.fx_record(date(2027,1,6))),Decimal(0))
        self.assertEqual(rec.budget_status(Decimal(21),Decimal(20)),"out_of_budget")
        self.assertEqual(rec.budget_status(Decimal(9),Decimal(20),"from"),"starting_price_only")

    def test_ecb_csv_validation(self):
        raw=b"KEY,UNIT,UNIT_MULT,TIME_PERIOD,OBS_VALUE\nEXR.D.USD.EUR.SP00.A,USD,0,2026-12-29,1.0662\n"
        self.assertEqual(norm.parse_fx_csv(raw,DAY)["rate"],"1.0662")
        with self.assertRaises(ValueError): norm.parse_fx_csv(raw.replace(b"USD,0",b"GBP,0"),DAY)
        with self.assertRaises(ValueError): norm.parse_fx_csv(raw.replace(b"2026-12-29",b"2027-01-01"),DAY)

    def test_basic_projection_and_trial(self):
        g=rec.recommend(self.db,self.basic(monthly_budget="free"),DAY)["groups"][0]
        self.assertEqual(g["ranked_count"],0)
        item=g["alternatives"][0]
        self.assertTrue(item["free"]); self.assertTrue(item["one_time_trial"])
        self.assertNotIn("quality",item); self.assertNotIn("score_interval",item)

    def test_medium_volume_not_fabricated_and_credits_preserved(self):
        b=dict(level="medium",format="image",task="text_to_image",monthly_budget="20",
               priority="balanced",volume="20to100",control="prompt")
        g=rec.recommend(self.db,b,DAY)["groups"][0]
        item=g["recommendations"][0]
        self.assertEqual(item["plan"]["plan"],"Paid")
        self.assertEqual(item["plan"]["allowance"]["quantity"],1000)
        self.assertEqual(item["volume_status"],"unknown")
        self.assertEqual(item["entitlement_status"],"unknown")

    def test_advanced_budget_and_token_unknown(self):
        g=rec.recommend(self.db,self.advanced(api_budget="0.02"),DAY)["groups"][0]
        self.assertEqual(g["ranked_count"],1)
        self.assertIn("Other Model",g["recommendations"][0]["name"])
        self.assertTrue(any("Flare" in i["name"] and i["price_eur"] is None for i in g["alternatives"]))
        self.assertFalse(any("2.6" in i["name"] for i in g["recommendations"]+g["alternatives"]))

    def test_control_and_any_task(self):
        g=rec.recommend(self.db,self.advanced(control="precise",priority="control"),DAY)["groups"][0]
        self.assertEqual(g["ranked_count"],0)
        self.assertTrue(all(i["result_status"]=="control_not_verified" for i in g["alternatives"]))
        groups=rec.recommend(self.db,self.basic(task="any_image"),DAY)["groups"]
        self.assertEqual({i["task"] for i in groups},{"text_to_image","image_edit"})

    def test_priority_different_weights_and_finite_validation(self):
        quality=rec.recommend(self.db,self.advanced(priority="quality"),DAY)["groups"][0]
        cost=rec.recommend(self.db,self.advanced(priority="cost"),DAY)["groups"][0]
        self.assertNotEqual(quality["recommendations"][0]["name"],cost["recommendations"][0]["name"])
        for bad in ("NaN","-1","Infinity",False,"free"):
            with self.assertRaises(ValueError): rec.validate_brief(self.advanced(api_budget=bad))

    def test_image_unknown_billing_and_high(self):
        caps={"supported_parameters":{"resolution":{"values":["1K"]}}}
        rows=[{"key":"output_image","unit":"image","variant":None,"usd":"0.02"}]
        q,_=rec.image_quote(rows,caps,self.advanced(resolution="high"),"text_to_image")
        self.assertIsNone(q)
        q,_=rec.image_quote(rows,caps,self.advanced(),"text_to_image")
        self.assertEqual(q["scenario"]["resolution"],"1k")
        q,_=rec.image_quote(rows,{},self.advanced(),"text_to_image")
        self.assertEqual(q["scenario"]["resolution"],"provider_default")
        q,_=rec.image_quote(rows+[{"key":"other_charge","unit":"request","variant":None,"usd":"0.01"}],caps,self.advanced(),"text_to_image")
        self.assertIsNone(q)

    def test_video_duration_minimum_and_unknown_sku(self):
        b={"duration":"short","control":"prompt"}
        caps={"supported_resolutions":["720p"],"supported_durations":[5,8],
              "required_input_modalities":["text"]}
        def row(key,val): return {"key":key,"unit":"sku:"+key,"variant":None,"usd":val}
        rates=[row("cents_per_second_output_720p","0.04"),row("minimum_cents_per_generation","0.30")]
        q,_=rec.video_quote(rates,caps,b,"text_to_video")
        self.assertEqual(q["usd"],Decimal("0.30"))
        self.assertIsNone(rec.video_quote(rates,caps,dict(b,duration="long"),"text_to_video")[0])
        self.assertIsNone(rec.video_quote(rates+[row("unclassified_fee","1")],caps,b,"text_to_video")[0])

    def test_stale_price_excludes_ranking(self):
        g=rec.recommend(self.db,self.advanced(),date(2027,1,6))["groups"][0]
        self.assertEqual(g["ranked_count"],0)
        self.assertTrue(all(i["price_eur"] is None for i in g["alternatives"]))


if __name__=="__main__":
    unittest.main()
