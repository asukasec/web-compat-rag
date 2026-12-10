import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from baseline import decode_answer, evidence
from vector_index import sections, source_documents


class SourceTests(unittest.TestCase):
    def test_only_source_whitelist(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "manifest.json").write_text(
                json.dumps({"mode": "full", "index_inputs": ["qa/test.jsonl.gz"]})
            )
            with self.assertRaisesRegex(ValueError, "来源清单"):
                source_documents(path)

    def test_chunks_preserve_last_section_and_length(self):
        chunks = list(sections("首段\n## 语法\n" + "例" * 71, limit=30))
        self.assertEqual(chunks[0], ("概述", "首段"))
        self.assertEqual("".join(text for heading, text in chunks if heading == "语法"), "例" * 71)
        self.assertTrue(all(len(text) <= 30 for _, text in chunks))

    def test_selected_evidence_and_missing_id(self):
        docs = [
            {
                "kind": "fact",
                "page": "has",
                "title": ":has()",
                "description": "伪类",
                "source": "zh",
                "support": {"safari": {"version": "15.4", "source": "bcd", "pointer": "/safari"}},
            }
        ]
        _, refs = evidence(docs)
        data = {"answer": "从 15.4 开始支持。", "version_added": "15.4", "status": "supported"}
        good = decode_answer(json.dumps(dict(data, source="1.safari")), refs)
        self.assertEqual(good["citations"], ["zh", "bcd#/safari"])
        bad = decode_answer(json.dumps(dict(data, source="1.safari_ios")), refs)
        self.assertEqual(bad["citations"], [])
        self.assertTrue(decode_answer("没有 JSON", refs)["parse_error"])
