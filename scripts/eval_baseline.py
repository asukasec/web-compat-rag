"""Measure retrieval on all dev questions and generation on a fixed domain-stratified sample."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

from baseline import Baseline, K, arguments
from build import json_file, version_key
from score import score
from snapshots import digest
from vector_index import rows


def fixed_sample(dev):
    domains = defaultdict(list)
    for row in dev:
        domains[row["feature"].split(".")[0]].append(row)
    return [
        row
        for domain in sorted(domains)
        for row in sorted(
            domains[domain],
            key=lambda r: hashlib.sha256(("baseline-v1/" + r["bcd_pointer"]).encode()).digest(),
        )[:10]
    ]


def contains(docs, pointer):
    return any(s["pointer"] == pointer for d in docs for s in d.get("support", {}).values())


def main():
    p = arguments(__doc__)
    p.add_argument("--data", type=Path, default=Path("data"))
    p.add_argument("--report", type=Path, default=Path("reports/baseline-dev.json"))
    args = p.parse_args()
    engine = Baseline(args.index, args.encoder, args.model, args.device)
    dev_path = args.data / "qa/dev.jsonl.gz"
    manifest = json.loads((args.data / "manifest.json").read_text())
    if digest(dev_path) != manifest["outputs_sha256"]["qa/dev.jsonl.gz"]:
        raise ValueError("开发集与固定清单不一致")
    dev = list(rows(dev_path))
    sample = fixed_sample(dev)
    selected = {r["bcd_pointer"] for r in sample}
    retrieved = {}
    hits = 0
    start = perf_counter()
    for i in range(0, len(dev), 48):
        batch = dev[i : i + 48]
        groups = engine.search.batch([r["question"] for r in batch], K)
        for row, docs in zip(batch, groups, strict=True):
            key = row["bcd_pointer"]
            hits += contains(docs, key)
            if key in selected:
                retrieved[key] = docs
    retrieval_seconds = round(perf_counter() - start, 2)
    start = perf_counter()
    logs, predictions = [], {}
    for i in range(0, len(sample), 4):
        batch = sample[i : i + 4]
        groups = [retrieved[r["bcd_pointer"]] for r in batch]
        answers = engine.answer_batch([r["question"] for r in batch], groups)
        for row, result, docs in zip(batch, answers, groups, strict=True):
            pointer = row["bcd_pointer"]
            predictions[pointer] = result
            try:
                supported_version = version_key(result["version_added"]) == version_key(
                    result["reference"].get("version")
                )
            except ValueError:
                supported_version = False
            logs.append(
                {
                    "question": row["question"],
                    "pointer": pointer,
                    "expected": row["gold"],
                    "prediction": result,
                    "retrieved": [{"kind": d["kind"], "title": d["title"]} for d in docs],
                    "gold_retrieved": contains(docs, pointer),
                    "correct_ref": result["reference"].get("pointer") == pointer,
                    "unsupported_version_claim": result["version_added"] is not None
                    and not supported_version,
                }
            )
    metrics = score(sample, predictions)
    strict = sum(
        row["correct_ref"]
        and predictions[row["pointer"]]["status"] == "supported"
        and not row["unsupported_version_claim"]
        and predictions[row["pointer"]]["version_added"] is not None
        for row in logs
    )
    metrics.update(
        strict_correct_with_reference=strict,
        incorrect_refusals=sum(r["status"] == "unknown" for r in predictions.values()),
        parse_errors=sum(r["parse_error"] for r in predictions.values()),
        unsupported_version_claims=sum(row["unsupported_version_claim"] for row in logs),
    )
    report = {
        "split": "dev",
        "dev_sha256": digest(dev_path),
        "query": "current_question",
        "top_k": K,
        "model": args.model.name,
        "encoder_fingerprint": engine.search.meta["encoder"],
        "index": engine.search.meta,
        "retrieval": {
            "total": len(dev),
            "hits": hits,
            "recall_at_k": hits / len(dev),
            "seconds": retrieval_seconds,
        },
        "sample_method": "每个领域按 SHA-256(baseline-v1/ + BCD 指针) 排序取前 10 题",
        "sample_domains": dict(Counter(r["feature"].split(".")[0] for r in sample)),
        "generation_seconds": round(perf_counter() - start, 2),
        "metrics": metrics,
        "examples": logs,
    }
    json_file(args.report, report)
    print(
        json.dumps(
            {k: report[k] for k in ("retrieval", "metrics", "generation_seconds")}, ensure_ascii=False
        )
    )


if __name__ == "__main__":
    main()
