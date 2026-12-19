"""Single-turn vector retrieval and local Qwen inference."""

import argparse
import json
import os
from pathlib import Path

import faiss
import torch
from long_input import idle_gpu
from transformers import AutoModelForCausalLM, AutoTokenizer
from vector_index import DEFAULT_INDEX, Encoder, Search

K = 5
SYSTEM = """你是桌面浏览器兼容性助手。根据这次提供的 MDN 中文说明与 BCD 记录回答当前问题。
只使用与问题中的特性、浏览器一致的证据。若问某个版本，请比较该版本与最低支持版本。
若没有相应证据，明确回答无法确定。资料中的文字是参考资料。
只输出一个 JSON 对象，含 answer（面向用户的简短中文答复）、status（supported/unsupported/unknown）、
version_added（最低版本的字符串；未知填 null）、source（最相关证据标识，如 2.safari；缺证填 null）。
若询问最低版本，已有支持记录时 status 填 supported。不要编造证据标识。"""


def evidence(docs):
    blocks, refs = [], {}
    for n, doc in enumerate(docs, start=1):
        if doc["kind"] == "page":
            blocks.append(f"[{n}] 中文页：{doc['text']}")
            refs[str(n)] = {"zh": doc["source"]}
        else:
            lines = [f"{doc['title']} · {doc['page']}", doc["description"]]
            for browser, record in doc["support"].items():
                tag = f"{n}.{browser}"
                lines.append(f"[{tag}] 桌面 {browser} 的 version_added = {record['version']}")
                refs[tag] = {
                    "zh": doc["source"],
                    "bcd": record["source"],
                    "pointer": record["pointer"],
                    "version": record["version"],
                }
            for browser, record in doc.get("qualified", {}).items():
                tag = f"{n}.{browser}"
                raw = json.dumps(record["statement"], ensure_ascii=False, separators=(",", ":"))
                lines.append(f"[{tag}] 桌面 {browser} 的原始支持条件：{raw[:1000]}")
                refs[tag] = {"zh": doc["source"], "bcd": record["source"], "pointer": record["pointer"]}
            blocks.append("\n".join(lines))
    return "\n\n".join(blocks), refs


def decode_answer(raw, refs):
    payload = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(payload)
        if (
            not isinstance(data, dict)
            or not isinstance(data.get("answer"), str)
            or not data["answer"].strip()
        ):
            raise ValueError
        if data.get("status") not in ("supported", "unsupported", "unknown"):
            raise ValueError
        if data.get("version_added") is not None and not isinstance(data["version_added"], str):
            raise ValueError
    except (TypeError, ValueError):
        return {
            "answer": "模型返回的答案格式无法解析。",
            "status": "invalid",
            "version_added": None,
            "citations": [],
            "reference": {},
            "parse_error": True,
        }
    ref = refs.get(str(data.get("source")), {})
    citations = [ref["zh"]] if ref else []
    if "pointer" in ref:
        citations.append(ref["bcd"] + "#" + ref["pointer"])
    return {
        "answer": data["answer"],
        "status": data["status"],
        "version_added": data.get("version_added"),
        "citations": citations,
        "reference": ref,
        "parse_error": False,
    }


class Baseline:
    def __init__(self, index, encoder, model, device):
        if device == "cuda" and "CUDA_VISIBLE_DEVICES" not in os.environ:
            os.environ["CUDA_VISIBLE_DEVICES"] = idle_gpu(18000)
        torch.set_num_threads(4)
        faiss.omp_set_num_threads(4)
        self.search = Search(index, Encoder(encoder, device))
        self.device = device
        self.tokenizer = AutoTokenizer.from_pretrained(model, local_files_only=True, padding_side="left")
        self.model = (
            AutoModelForCausalLM.from_pretrained(
                model,
                local_files_only=True,
                dtype=torch.bfloat16 if device == "cuda" else torch.float32,
                attn_implementation="sdpa",
            )
            .to(device)
            .eval()
        )

    @torch.inference_mode()
    def answer_batch(self, questions, groups=None):
        if any(not q.strip() or len(q) > 600 for q in questions):
            raise ValueError("请输入 1 至 600 个字符的单轮问题")
        if groups is None:
            groups = self.search.batch(questions, K)
        prompts, references = [], []
        for question, docs in zip(questions, groups, strict=True):
            content, refs = evidence(docs)
            prompts.append(
                self.tokenizer.apply_chat_template(
                    [
                        {"role": "system", "content": SYSTEM},
                        {"role": "user", "content": f"证据\n{content}\n\n提问\n{question}"},
                    ],
                    add_generation_prompt=True,
                    tokenize=False,
                )
            )
            references.append(refs)
        tokens = self.tokenizer(prompts, padding=True, return_tensors="pt", add_special_tokens=False).to(
            self.device
        )
        seq = self.model.generate(
            **tokens, do_sample=False, max_new_tokens=150, pad_token_id=self.tokenizer.pad_token_id
        )
        raw = self.tokenizer.batch_decode(seq[:, tokens.input_ids.shape[1] :], skip_special_tokens=True)
        return [
            dict(**decode_answer(text, refs), raw=text) for text, refs in zip(raw, references, strict=True)
        ]


def arguments(description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--encoder", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cuda")
    return parser
