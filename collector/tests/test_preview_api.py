"""Integration with the real local snapshot, if available."""
import hashlib
import importlib.util
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location("faro_api", ROOT/"api/recommend.py")
api=importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)

class PreviewAPITest(unittest.TestCase):
    def test_bad_brief(self):
        for brief in (None, {}, {"secret":"not accepted"}, {"level": []}):
            with self.assertRaises(ValueError):
                api.compute(brief)

    @unittest.skipUnless(api.db_available(),"Real local snapshot not available")
    def test_recommendations_and_immutable_db(self):
        path=api.DATA/"faro.sqlite"
        before=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        for p in (ROOT/"collector/examples").glob("*.json"):
            brief=json.loads(p.read_text())
            result=api.compute(brief)
            self.assertEqual(result["brief"],brief)
            self.assertTrue(result["groups"])
            for group in result["groups"]:
                self.assertEqual(len(group["recommendations"]),group["ranked_count"])
                self.assertEqual(len(group["alternatives"]),group["alternative_count"])
                if brief["level"]=="basic":
                    self.assertTrue(all("score_interval" not in i for i in group["recommendations"]))
        if before:
            self.assertEqual(before,hashlib.sha256(path.read_bytes()).hexdigest())
