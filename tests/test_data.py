import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build import FIXTURE, classify, collect, version_key
from score import field_scores


class DataTests(unittest.TestCase):
    def setUp(self):
        fixture = json.loads(FIXTURE.read_text())
        self.bcd, self.pages = fixture["bcd"], fixture["pages"]
        self.record = self.bcd["css"]["selectors"]["has"]["__compat"]

    def test_has_mapping_and_demo(self):
        _, qa, prior, _ = collect(self.bcd, self.pages)
        rows = {q["browser"]: q for q in qa if q["feature"] == "css.selectors.has"}
        self.assertFalse(any(f == "css.selectors.has" for f, _, _ in prior))
        self.assertEqual(rows["safari"]["page"], "web/css/reference/selectors/_colon_has")
        self.assertEqual(rows["safari"]["version_added"], "15.4")
        self.assertLess(version_key("15.3"), version_key(rows["safari"]["version_added"]))
        self.assertEqual(rows["firefox"]["version_added"], "121")

    def test_numeric_segments(self):
        self.assertGreater(version_key("15.10"), version_key("15.2"))
        self.assertEqual(version_key("15.10.0"), version_key("15.10"))

    def test_no_invented_minimum(self):
        for val, state in [(True, "supported_start_unknown"), (None, "unknown"),
                           (False, "unsupported"), ("≤37", "upper_bound")]:
            with self.subTest(value=val):
                self.record["support"]["safari"] = {"version_added": val}
                self.assertEqual(classify(self.record["support"]["safari"]), state)
                _, qa, _, _ = collect(self.bcd, self.pages)
                self.assertFalse(any(q["feature"] == "css.selectors.has" and q["browser"] == "safari" for q in qa))

    def test_real_upper_bound(self):
        record = self.bcd["api"]["Node"]["baseURI"]["__compat"]
        self.assertEqual(record["support"]["safari"]["version_added"], "≤4")
        _, qa, _, _ = collect(self.bcd, self.pages)
        browsers = [r["browser"] for r in qa if r["feature"] == "api.Node.baseURI"]
        self.assertEqual(browsers, ["chrome", "firefox"])

    def test_browser_platform(self):
        support = self.record["support"]
        support["safari_ios"] = {"version_added": "1"}
        del support["firefox"]
        _, qa, _, _ = collect(self.bcd, self.pages)
        has = {q["browser"]: q["version_added"] for q in qa if q["feature"] == "css.selectors.has"}
        self.assertEqual(has, {"safari": "15.4", "chrome": "105"})

    def test_qualifications(self):
        for extra, result in [({"flags": [{"type": "preference"}]}, "flag_required"),
                              ({"partial_implementation": True}, "partial"),
                              ({"version_removed": "2"}, "other_qualification")]:
            self.assertEqual(classify(dict(version_added="1", **extra)), result)
        self.assertEqual(classify([{"version_added": "1"}]), "multiple_statements")

    def test_structured_grade(self):
        q = collect(self.bcd, self.pages)[1][0]
        pred = dict(q["gold"], citations=[q["zh_source"], q["bcd_source"] + "#" + q["bcd_pointer"]])
        self.assertEqual(field_scores(q, pred), (True, 2, 2, 2))
        self.assertEqual(field_scores(q, dict(pred, version_added=None, citations=[])), (False, 0, 0, 2))
        self.assertFalse(field_scores(q, dict(pred, status="unknown"))[0])


if __name__ == "__main__":
    unittest.main()
