"""One offline long-context trial. Uses local Transformers, CUDA and cached weights."""
import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from source import load_pages, load_bcd, bcd_link, doc_link


def idle_gpu(min_free_mib=22000):
    info = subprocess.check_output([
        "nvidia-smi", "--query-gpu=uuid,memory.free,utilization.gpu", "--format=csv,noheader,nounits"
    ], text=True)
    available = []
    for line in info.splitlines():
        uuid, free, util = [v.strip() for v in line.split(",")]
        if int(free) >= min_free_mib and int(util) == 0:
            available.append((int(free), uuid))
    if available:
        return max(available)[1]
    raise RuntimeError(f"未找到空闲且至少有 {min_free_mib} MiB 可用显存的 GPU")


def make_prompt(tokenizer, inputs, position="start"):
    pages = load_pages(inputs)
    target = "web/css/reference/selectors/_colon_has"
    record = load_bcd(inputs)["css"]["selectors"]["has"]["__compat"]
    version = record["support"]["safari"]["version_added"]
    intro = (f"[A] {doc_link(target)}\n{pages[target]['text'].split(chr(10) * 2)[0]}\n"
             f"[B] {bcd_link(record)} #/css/selectors/has/__compat/support/safari\n"
             + json.dumps({"safari": record["support"]["safari"]}, ensure_ascii=False))
    question = "根据资料，桌面 Safari 15.3 能直接用 :has() 吗？最低哪个版本？用中文简答，并标出依据 [A]、[B]。"
    parts = []
    approx = 0
    for key, page in sorted(pages.items()):
        if not key.startswith("web/css/") or key == target:
            continue
        for paragraph in page["text"].split("\n\n"):
            if len(paragraph) < 80 or len(paragraph) > 1800:
                continue
            part = f"[{page['slug']}] {paragraph}"
            parts.append(part)
            approx += len(tokenizer.encode(part + "\n\n", add_special_tokens=False))
            if approx >= 36500:
                break
        if approx >= 36500:
            break

    def encode(n):
        cut = {"start": 0, "middle": n // 2, "end": n}[position]
        content = "\n\n".join([*parts[:cut], intro, *parts[cut:n], question])
        return tokenizer.apply_chat_template([{"role": "user", "content": content}],
                                             add_generation_prompt=True, tokenize=True)
    lo, hi = 0, len(parts)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(encode(mid)) <= 36000:
            lo = mid
        else:
            hi = mid - 1
    ids = encode(lo)
    if not 35000 <= len(ids) <= 36000:
        raise ValueError(f"资料长度不足：{len(ids)}")
    return ids, version, question, lo


def run(args):
    os.environ["CUDA_VISIBLE_DEVICES"] = idle_gpu()
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    import transformers
    from transformers import AutoConfig, AutoModelForCausalLM, AutoTokenizer, DynamicCache

    tok = AutoTokenizer.from_pretrained(args.model, local_files_only=True)
    ids, version, question, num_paragraphs = make_prompt(tok, args.inputs, args.position)
    cfg = AutoConfig.from_pretrained(args.model, local_files_only=True)
    original = cfg.max_position_embeddings
    cfg.rope_scaling = {"rope_type": "yarn", "factor": 4.0, "original_max_position_embeddings": original}
    cfg.max_position_embeddings = 4 * original
    load_start = time.monotonic()
    model = AutoModelForCausalLM.from_pretrained(args.model, config=cfg, dtype=torch.bfloat16,
            device_map={"": "cuda:0"}, local_files_only=True, attn_implementation="sdpa").eval()
    torch.cuda.synchronize()
    load_seconds = time.monotonic() - load_start
    cache = DynamicCache()
    generated = []
    consumed = []
    with torch.inference_mode():
        start = time.monotonic()
        for i in range(0, len(ids), 1024):
            chunk = torch.tensor([ids[i:i+1024]], device="cuda")
            out = model(input_ids=chunk, past_key_values=cache, use_cache=True, logits_to_keep=1)
            consumed.append(chunk.shape[1])
        cached_length = int(cache.get_seq_length())
        for _ in range(args.max_new_tokens):
            token = int(out.logits[0, -1].argmax())
            if token in {tok.eos_token_id, tok.convert_tokens_to_ids("<|endoftext|>")}:
                break
            generated.append(token)
            out = model(input_ids=torch.tensor([[token]], device="cuda"), past_key_values=cache,
                        use_cache=True, logits_to_keep=1)
        torch.cuda.synchronize()
    answer = tok.decode(generated, skip_special_tokens=True)
    result = dict(model="Qwen/Qwen2.5-7B-Instruct", revision=args.model.name,
                  engine=f"Transformers {transformers.__version__}", torch=torch.__version__,
                  gpu=torch.cuda.get_device_name(), dtype="bfloat16", attention="sdpa",
                  rope_scaling=cfg.rope_scaling, max_position_embeddings=cfg.max_position_embeddings,
                  question=question, evidence_position={"start": "开头", "middle": "中部", "end": "末尾"}[args.position], mdn_background_paragraphs=num_paragraphs,
                  input_ids_sha256=hashlib.sha256(json.dumps(ids).encode()).hexdigest(),
                  prompt_tokens=len(ids), forward_input_lengths=consumed, actual_input_tokens=cached_length,
                  truncated=(cached_length != len(ids) or sum(consumed) != len(ids)),
                  load_seconds=round(load_seconds, 3), inference_seconds=round(time.monotonic()-start, 3),
                  output_tokens=len(generated), max_new_tokens=args.max_new_tokens,
                  stop_reason="length" if len(generated) == args.max_new_tokens else "eos", answer=answer, expected_version=version,
                  expected_citations=["[A]", "[B]"])
    args.report.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    parser.add_argument("--report", type=Path)
    parser.add_argument("--max-new-tokens", type=int, default=256)
    parser.add_argument("--position", choices=("start", "middle", "end"), default="start")
    args = parser.parse_args()
    if args.report is None:
        suffix = "" if args.position == "start" else "-" + args.position
        args.report = Path(f"reports/long-input{suffix}.json")
    run(args)
