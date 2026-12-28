"""Regression checks for live evidence, tab state and offline replay, without GPU use."""

import json
import re
import sys
import unittest
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import test_dialogue
from analyze_final import summarize
from dialogue import Dialogue
from export_demo import render
from presentation import create_site, support_label

REPORTS = Path(__file__).resolve().parents[2] / "reports"


class WebTests(unittest.TestCase):
    def setUp(self):
        fixture = test_dialogue.DialogueTests()
        fixture.setUp()
        # Only the engine is stubbed. Resolve, rerank, verify and serialize normally.
        dialogue = Dialogue.__new__(Dialogue)
        dialogue.catalog = fixture.catalog
        dialogue.engine = SimpleNamespace(
            search=SimpleNamespace(batch=lambda questions, k: [[]]),
            answer_batch=lambda questions, docs: [
                {"status": "unknown", "version_added": None, "citations": []}
            ],
        )
        self.client = TestClient(create_site(dialogue, Lock()))

    def ask(self, question, **state):
        return self.client.post("/api/ask", json={"question": question, "state": state})

    def test_isolation_and_scope(self):
        example = self.client.get("/api/start").json()["example"]
        self.assertEqual(
            example["versions"],
            {"chrome": "≤4", "firefox": "起始未知", "safari": "15.4"},
        )
        first = self.ask("Safari 15.3 支持 :has() 吗？").json()
        self.assertEqual(first["status"], "unsupported")
        self.assertIsNone(self.ask("换成 Firefox 呢？").json()["panel"])
        follow = self.ask("换成 Firefox 呢？", **first["state"]).json()
        self.assertIsNone(follow["state"]["version"])
        self.assertTrue(follow["panel"]["reference"]["pointer"].endswith("/firefox"))
        self.assertIsNone(self.ask("iOS 呢？", **follow["state"]).json()["panel"])

    def test_invalid_state(self):
        for invalid in (
            {"feature": "missing"},
            {"browser": "android"},
            {"version": "15.x"},
        ):
            self.assertEqual(self.ask("最低呢？", **invalid).status_code, 422)
        self.assertEqual(self.ask("   ").status_code, 422)

    def test_qualified(self):
        for statement, label in [
            ({"flags": [{"name": "x"}], "version_added": "12"}, "需开关"),
            ({"partial_implementation": True, "version_added": "10"}, "部分支持"),
            ({"version_added": False}, "不支持"),
            (None, "无数据"),
        ]:
            card = {"support": {}, "qualified": {"chrome": {"statement": statement}}}
            self.assertEqual(support_label(card, "chrome"), label)

    def test_embedded_replay(self):
        replay = (REPORTS / "demo.html").read_text()
        data = json.loads(re.search(r"window.recording=(.+?);</script>", replay)[1])
        self.assertEqual(replay, render(data))
        self.assertEqual(
            [t["state"]["browser"] for t in data["turns"]],
            ["safari", "safari", "firefox"],
        )
        self.assertNotIn('src="/assets/', replay)
        self.assertNotIn("</script><i>", render({"question": "</script><i>"}))

    def test_saved_analysis(self):
        def load(name):
            return json.loads((REPORTS / name).read_text())

        result = summarize(load("final-test.json"), load("test-recall.json"))
        saved = load("final-analysis.json")
        saved.pop("inputs")
        self.assertEqual(result, saved)
        self.assertEqual(len(result["strict_transitions"]["0->1"]), 21)
        self.assertEqual(
            result["complete_sessions"], {"single": 0, "before_check": 3, "final": 5}
        )
