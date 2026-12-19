import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from dialogue import Catalog, State, verified
from eval_dialogue import grade


class DialogueTests(unittest.TestCase):
    def setUp(self):
        docs, bcd = [], {}
        for path, page in [
            ("css.selectors.has", "_colon_has"),
            ("api.FormData.has", "has"),
            ("css.properties.-moz-float-edge", "-moz-float-edge"),
        ]:
            parts = path.split(".")
            node = bcd
            for p in parts:
                node = node.setdefault(p, {})
            node["__compat"] = {
                "support": {
                    "safari": {"version_added": "15.4"},
                    "chrome": {"version_added": "≤4"},
                    "firefox": {"version_added": True},
                }
            }
            docs.append(
                {
                    "kind": "fact",
                    "source": "zh",
                    "page": "web/" + page,
                    "title": path,
                    "support": {
                        "safari": {
                            "version": "15.4",
                            "source": "bcd",
                            "pointer": "/"
                            + "/".join(parts)
                            + "/__compat/support/safari",
                        }
                    },
                }
            )
        self.catalog = Catalog(docs, bcd)
        self.prior = State("css.selectors.has", "safari", "15.2")

    def test_punctuation_distinguishes_feature(self):
        for q, feature in [
            (":has()", "css.selectors.has"),
            ("FormData.has()", "api.FormData.has"),
            ("css.properties.-moz-float-edge", "css.properties.-moz-float-edge"),
        ]:
            state, reason = self.catalog.resolve("Firefox 支持" + q + "吗？", State())
            self.assertIsNone(reason)
            self.assertEqual(state.feature, feature)
        for q in [".has()", "Frob.has()", ":has() 和 FormData.has()"]:
            state, reason = self.catalog.resolve("Safari 支持" + q + "吗？", self.prior)
            self.assertTrue(reason)
            self.assertIsNone(state.feature)

    def test_session_version_scope(self):
        for q, wanted in [
            ("那这个版本可以吗？", self.prior),
            ("最低要升到哪版？", State(self.prior.feature, "safari")),
            ("换成 Firefox 呢？", State(self.prior.feature, "firefox")),
            ("那 15.10 版呢？", State(self.prior.feature, "safari", "15.10")),
        ]:
            self.assertEqual(self.catalog.resolve(q, self.prior), (wanted, None))
        for q in ["换成 Firefox 呢？", "最低要升到哪版？"]:
            self.assertTrue(self.catalog.resolve(q, State())[1])

    def test_clarification_preserves_explicit_version(self):
        for q, follow in [
            (":has() 在 15.2 能用吗？", "Safari"),
            ("Safari 15.2 能用吗？", ":has()"),
        ]:
            state, reason = self.catalog.resolve(q, State())
            self.assertTrue(reason)
            self.assertEqual(self.catalog.resolve(follow, state), (self.prior, None))

    def test_mobile_and_non_pinned_versions(self):
        for text in (
            "Firefox Android",
            "iOS Safari",
            "WebView",
            "Edge",
            "Safari 15.x",
            "Safari 15.2～16",
        ):
            self.assertTrue(
                self.catalog.resolve(text + " 支持 :has() 吗？", self.prior)[1]
            )

    def test_evidence_and_unknown_minimum(self):
        card = self.catalog.cards[self.prior.feature]
        for browser, ver, status, minimum in [
            ("safari", "15.2", "unsupported", "15.4"),
            ("safari", "15.10", "supported", "15.4"),
            ("chrome", "4", "supported", None),
            ("chrome", "3", "unknown", None),
            ("firefox", "121", "unknown", None),
        ]:
            result = verified(card, State(self.prior.feature, browser, ver))
            self.assertEqual(
                (result["status"], result["version_added"]), (status, minimum)
            )
            self.assertEqual(
                result["citations"][1],
                "bcd#/css/selectors/has/__compat/support/" + browser,
            )


class EvaluationTests(unittest.TestCase):
    def test_unknown_condition_needs_text_and_both_sources(self):
        case = {
            "status": "unknown",
            "version": None,
            "condition": "上界",
            "citations": ["zh", "bcd"],
        }
        answer = {
            "status": "unknown",
            "version_added": None,
            "answer": "无法确定",
            "citations": ["zh"],
        }
        self.assertFalse(grade(case, answer)["correct"])
        answer["answer"] = "只有上界，最低版本未知。"
        self.assertTrue(grade(case, answer)["correct"])
        self.assertFalse(grade(case, answer)["strict"])
        answer["citations"].append("bcd")
        self.assertTrue(grade(case, answer)["strict"])
