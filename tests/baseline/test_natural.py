"""Independently worded development conversations, scored against actual dev-page records."""

import gzip
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from dialogue import Catalog, State, verified
from vector_index import source_documents

# Each row supplies only the user's utterance to the resolver. Gold identities are checked afterwards.
CONVERSATIONS = [
    [
        (
            "老项目还得照顾 Safari 15.3，父选择器能上线吗？",
            "css.selectors.has",
            "safari",
            "15.3",
        ),
        ("那么至少得升到哪个版本才行？", "css.selectors.has", "safari", None),
        ("放到火狐的话呢？", "css.selectors.has", "firefox", None),
        ("改查对话框元素，最早什么时候能用？", "html.elements.dialog", "firefox", None),
    ],
    [
        (
            "同事说表单数据对象在谷歌浏览器很早就能用，最早是哪版？",
            "api.FormData",
            "chrome",
            None,
        ),
        (
            "我其实想查 FormData.has()，Chrome 49 行不行？",
            "api.FormData.has",
            "chrome",
            "49",
        ),
        ("刚才的版本可以用吗？", "api.FormData.has", "chrome", "49"),
        ("换用 Safari 呢？", "api.FormData.has", "safari", None),
    ],
    [
        ("Safari 15.10 可用关系伪类吗？", "css.selectors.has", "safari", "15.10"),
        (
            "还有个问题，FormData.has() 在 Firefox 怎么样？",
            "api.FormData.has",
            "firefox",
            None,
        ),
        ("弹窗在这个版本行吗？", None, None, None),
        ("父选择器和 FormData.has() 两者都支持吗？", None, None, None),
    ],
]


class NaturalDialogueTests(unittest.TestCase):
    def test_chinese_conversations_against_dev_sources(self):
        docs, _ = source_documents(ROOT / "data")
        # Use only development-page fact cards. Supply support entries from those cards.
        with gzip.open(ROOT / "data/qa/dev.jsonl.gz", "rt") as stream:
            dev = {(r["feature"], r["browser"]): r for r in map(json.loads, stream)}
        features = {f for episode in CONVERSATIONS for _, f, _, _ in episode if f}
        cards = [d for d in docs if d["kind"] == "fact" and Catalog.key(d) in features]
        bcd = {}
        for card in cards:
            node = bcd
            for part in Catalog.key(card).split("."):
                node = node.setdefault(part, {})
            node["__compat"] = {"support": {}}
        catalog = Catalog(cards, bcd)
        for episode in CONVERSATIONS:
            state = State()
            for question, feature, browser, version in episode:
                with self.subTest(question=question):
                    state, reason = catalog.resolve(question, state)
                    if feature is None:
                        self.assertTrue(reason)
                        continue
                    self.assertIsNone(reason)
                    self.assertEqual(state, State(feature, browser, version))
                    answer = verified(catalog.cards[feature], state)
                    row = dev[feature, browser]
                    self.assertEqual(answer["version_added"], row["version_added"])
                    self.assertEqual(answer["reference"]["pointer"], row["bcd_pointer"])
