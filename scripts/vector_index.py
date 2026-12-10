"""Build/search a FAISS cosine index from the two PR 1 source artifacts."""

import argparse
import gzip
import json
import os
import re
import tempfile
from collections import defaultdict
from pathlib import Path

import faiss
import numpy as np
import torch
from build import feature_label
from snapshots import digest
from transformers import AutoModel, AutoTokenizer

DEFAULT_INDEX = Path("scratch/baseline/mdn.npz")
SOURCES = ["corpus/pages.jsonl.gz", "corpus/facts.jsonl.gz"]
QUERY_PREFIX = "为这个句子生成表示以用于检索相关文章："
MODEL_FILES = (
    "config.json",
    "model.safetensors",
    "tokenizer.json",
    "tokenizer_config.json",
    "special_tokens_map.json",
    "vocab.txt",
)
BROWSERS = {"safari": "Safari", "firefox": "Firefox", "chrome": "Chrome"}


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def sections(markdown, limit=420):
    """Keep headings with their text and split long sections into bounded excerpts."""
    heading = "概述"
    block = []
    for line in [*markdown.splitlines(), "## "]:
        if line.startswith(("# ", "## ", "### ", "#### ")):
            text = "\n".join(block).strip()
            while text:
                cut = min(len(text), limit)
                if cut < len(text):
                    boundary = max(text.rfind("\n", limit // 2, cut), text.rfind("。", limit // 2, cut))
                    if boundary >= 0:
                        cut = boundary + 1
                part = text[:cut].strip()
                if part:
                    yield heading, part
                text = text[cut:].strip()
            heading = line.lstrip("# ").strip()
            block = []
        else:
            block.append(line)


def source_documents(folder):
    manifest = json.loads((folder / "manifest.json").read_text())
    if manifest.get("mode") != "full" or manifest["index_inputs"] != SOURCES:
        raise ValueError("索引要求完整来源清单")
    checksums = {}
    for name in SOURCES:
        checksums[name] = digest(folder / name)
        if checksums[name] != manifest["outputs_sha256"][name]:
            raise ValueError(f"语料校验失败 {name}")
    pages = {p["page"]: p for p in rows(folder / SOURCES[0])}
    grouped = defaultdict(dict)
    for f in rows(folder / SOURCES[1]):
        grouped[(f["page"], f["feature"])][f["browser"]] = f
    docs = []
    for (page, feature), support in grouped.items():
        label = feature_label(tuple(feature.split(".")))
        versions = "；".join(
            f"桌面 {BROWSERS[b]} 从 {f['version_added']} 开始支持" for b, f in support.items()
        )
        # Include the original MDN description in a fact hit, with provenance for both sides.
        description = next(
            (p for p in pages[page]["text"].split("\n\n") if re.search(r"[\u4e00-\u9fff]", p)), ""
        )
        docs.append(
            {
                "kind": "fact",
                "title": label,
                "text": f"{label}（{feature}）。{versions}。",
                "description": description[:320],
                "page": page,
                "source": pages[page]["zh_source"],
                "support": {
                    b: {
                        "version": f["version_added"],
                        "source": f["bcd_source"],
                        "pointer": f["bcd_pointer"],
                    }
                    for b, f in support.items()
                },
            }
        )
    for page, p in pages.items():
        for heading, body in sections(p["text"]):
            docs.append(
                {
                    "kind": "page",
                    "title": p["slug"],
                    "page": page,
                    "source": p["zh_source"],
                    "text": f"{p['slug']} · {heading}\n{body}",
                }
            )
    return docs, checksums


class Encoder:
    def __init__(self, model, device):
        self.model_id = {name: digest(model / name) for name in MODEL_FILES if (model / name).is_file()}
        if "model.safetensors" not in self.model_id:
            raise ValueError("需要本地 safetensors 嵌入模型")
        self.device = device
        self.tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True)
        self.model = AutoModel.from_pretrained(model, local_files_only=True).eval().to(device)
        # The pinned English fallback is an uncased BERT with the English vocabulary.
        self.prefix = (
            "Represent this sentence for searching relevant passages: "
            if self.tokenizer.vocab_size == 30522
            else QUERY_PREFIX
        )

    @torch.inference_mode()
    def encode(self, texts, query=False):
        if query:
            texts = [self.prefix + t for t in texts]
        tokens = self.tokenizer(texts, return_tensors="pt", truncation=True, max_length=512, padding=True)
        hidden = self.model(**tokens.to(self.device)).last_hidden_state[:, 0]
        return torch.nn.functional.normalize(hidden.float(), dim=1).cpu().numpy()


def build(data, dest, encoder):
    docs, checksums = source_documents(data)
    index = faiss.IndexFlatIP(encoder.model.config.hidden_size)
    for start in range(0, len(docs), 48):
        index.add(encoder.encode([d["text"] for d in docs[start : start + 48]]))
    meta = {
        "corpus": checksums,
        "encoder": encoder.model_id,
        "dimension": index.d,
        "vectors": index.ntotal,
        "fact_cards": sum(d["kind"] == "fact" for d in docs),
        "page_chunks": sum(d["kind"] == "page" for d in docs),
        "query_prefix": encoder.prefix,
    }
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        tmp = Path(f.name)
    try:
        with tmp.open("wb") as out:
            np.savez(
                out,
                index=faiss.serialize_index(index),
                docs=np.frombuffer(json.dumps(docs, ensure_ascii=False).encode(), dtype="uint8"),
                meta=json.dumps(meta),
            )
        os.replace(tmp, dest)
    finally:
        tmp.unlink(missing_ok=True)
    return meta


class Search:
    def __init__(self, path, encoder):
        self.encoder = encoder
        with np.load(path, allow_pickle=False) as pack:
            self.meta = json.loads(pack["meta"].item())
            self.docs = json.loads(pack["docs"].tobytes())
            self.index = faiss.deserialize_index(pack["index"])
        if (
            self.meta["encoder"] != encoder.model_id
            or self.index.ntotal != len(self.docs)
            or self.meta["query_prefix"] != encoder.prefix
        ):
            raise ValueError("索引和编码器配置不一致，请重建")

    def batch(self, questions, k=5):
        _, ids = self.index.search(self.encoder.encode(questions, query=True), k)
        return [[self.docs[i] for i in group if i >= 0] for group in ids]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--encoder", type=Path, required=True)
    p.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    args = p.parse_args()
    torch.set_num_threads(6)
    if args.device == "cuda" and "CUDA_VISIBLE_DEVICES" not in os.environ:
        from long_input import idle_gpu

        os.environ["CUDA_VISIBLE_DEVICES"] = idle_gpu(3500)
    print(
        json.dumps(
            build(args.data, args.index, Encoder(args.encoder, args.device)), ensure_ascii=False, indent=2
        )
    )
