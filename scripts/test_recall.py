"""Measure first-hit ranks for every held-out minimum-version question, without loading Qwen."""

import argparse
import os
from pathlib import Path
from time import perf_counter

import faiss
import torch
from build import json_file
from dialogue import Catalog, State
from final_cases import TEST, heldout
from long_input import idle_gpu
from snapshots import digest
from source import load_bcd
from vector_index import DEFAULT_INDEX, Encoder, Search


def pointer_rank(docs, target):
    for rank, doc in enumerate(docs, 1):
        if any(r["pointer"] == target for r in doc.get("support", {}).values()):
            return rank
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--encoder", type=Path, required=True)
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    p.add_argument("--output", type=Path, default=Path("reports/test-recall.json"))
    args = p.parse_args()
    if args.device == "cuda" and "CUDA_VISIBLE_DEVICES" not in os.environ:
        os.environ["CUDA_VISIBLE_DEVICES"] = idle_gpu(3000)
    torch.set_num_threads(4)
    faiss.omp_set_num_threads(4)
    db = Search(args.index, Encoder(args.encoder, args.device))
    cat = Catalog(db.docs, load_bcd(Path("inputs")))
    rows = heldout()
    logs = []
    start = perf_counter()
    for i in range(0, len(rows), 32):
        batch = rows[i : i + 32]
        qs = [r["question"] for r in batch]
        baseline = db.batch(qs)
        states = [cat.resolve(q, State()) for q in qs]
        pending = [(j, st) for j, (st, reason) in enumerate(states) if not reason]
        groups = {}
        if pending:
            queries = [cat.retrieval_question(st) for _, st in pending]
            for (j, st), hits in zip(pending, db.batch(queries), strict=True):
                groups[j] = cat.ranked(st, hits)
        for j, (row, hits) in enumerate(zip(batch, baseline, strict=True)):
            target = row["bcd_pointer"]
            logs.append(
                {
                    "pointer": target,
                    "single": pointer_rank(hits, target),
                    "dialogue": pointer_rank(groups.get(j, []), target),
                }
            )
    counts = {
        arm: [
            sum(r[arm] is not None and r[arm] <= k for r in logs) for k in range(1, 6)
        ]
        for arm in ("single", "dialogue")
    }
    json_file(
        args.output,
        {
            "test_sha256": digest(TEST),
            "n": len(rows),
            "pages": len({r["page"] for r in rows}),
            "index": db.meta,
            "hits_at_k": counts,
            "seconds": round(perf_counter() - start, 2),
            "ranks": logs,
        },
    )
    print(len(rows), counts)


if __name__ == "__main__":
    main()
