"""Replay independent conversations against dense single-turn and evidence-checked RAG."""

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

import torch
from baseline import Baseline, K, arguments
from build import json_file, version_key
from dialogue import Dialogue, State

SUITE = Path("evaluation/dev-dialogues.json")
LABELS = {
    "上界": ("上界", "至迟", "不晚于", "≤"),
    "开关": ("开关", "启用", "flag"),
    "部分": ("部分", "局部", "partial"),
    "预览": ("预览", "preview"),
}


def same_version(a, b):
    if a is None or b is None:
        return a is b
    try:
        return version_key(a) == version_key(b)
    except ValueError:
        return False


def grade(row, answer):
    wanted, given = set(row["citations"]), set(answer["citations"])
    correct = (
        row["status"] == answer["status"]
        and same_version(row["version"], answer["version_added"])
        and (
            not row["condition"]
            or any(
                word in answer["answer"].lower() for word in LABELS[row["condition"]]
            )
        )
    )
    return {
        "correct": bool(correct),
        "strict": bool(correct and wanted == given),
        "hits": len(wanted & given),
        "cited": len(given),
        "wanted": len(wanted),
        "invalid": bool(answer.get("parse_error")),
    }


def metrics(items):
    result = {}
    for arm in ("single", "dialogue"):
        groups = {}
        for name in ["全部", *dict.fromkeys(item["case"]["group"] for item in items)]:
            scores = [
                grade(item["case"], item[arm])
                for item in items
                if name == "全部" or item["case"]["group"] == name
            ]
            tally = Counter()
            for score in scores:
                tally.update(score)
            denom = tally["cited"] + tally["wanted"]
            groups[name] = {
                "n": len(scores),
                "correct": tally["correct"],
                "strict": tally["strict"],
                "citation_micro_f1": round(2 * tally["hits"] / denom, 4)
                if denom
                else None,
                "parse_errors": tally["invalid"],
            }
        result[arm] = groups
        rows = [(i["case"], i[arm]) for i in items]
        missing = [a for c, a in rows if not c["citations"]]
        answerable = [
            (c, a) for c, a in rows if c["citations"] and c["status"] != "unknown"
        ]
        ungrounded = sum(
            a["version_added"] is not None
            and (
                not same_version(c["version"], a["version_added"])
                or not set(c["citations"]).issubset(a["citations"])
            )
            for c, a in rows
        )
        # A definite status or numeric minimum requires the matching fact and both source IDs.
        unsupported_claims = sum(
            (a["status"] in ("supported", "unsupported") or a["version_added"] is not None)
            and (not c["citations"] or a["status"] != c["status"] or
                 (a["version_added"] is not None and not same_version(a["version_added"], c["version"])) or
                 set(c["citations"]) != set(a["citations"]))
            for c, a in rows)
        groups["诊断"] = {
            "unsupported_status_or_version": unsupported_claims,
            "unsupported_version_assertions": ungrounded,
            "all_turns": len(rows),
            "missing_refused": sum(
                a["status"] == "unknown"
                and a["version_added"] is None
                and not a["citations"]
                for a in missing
            ),
            "missing": len(missing),
            "false_refusals": sum(a["status"] == "unknown" for _, a in answerable),
            "definite": len(answerable),
        }
    return result


def main():
    parser = arguments(__doc__)
    parser.add_argument("--batch-size", type=int, default=2)
    parser.add_argument(
        "--output", type=Path, default=Path("reports/dialogue-dev.json")
    )
    parser.add_argument("--suite", type=Path, default=SUITE)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    cases = json.loads(args.suite.read_bytes())
    items = [{"case": c} for c in cases]
    engine = Baseline(args.index, args.encoder, args.model, args.device)
    dialogue = Dialogue(engine)
    start = perf_counter()
    for pos in range(0, len(items), args.batch_size):
        pack = items[pos : pos + args.batch_size]
        qs = [i["case"]["question"] for i in pack]
        hits = [dialogue.catalog.enrich(h) for h in engine.search.batch(qs, K)]
        for item, docs, draft in zip(
            pack, hits, engine.answer_batch(qs, hits), strict=True
        ):
            item["single"] = dict(**draft, retrieved=[d["title"] for d in docs])
    single_s = perf_counter() - start
    print("single complete", round(single_s, 1), flush=True)
    sessions = defaultdict(list)
    for item in items:
        case = item["case"]
        sessions[(case["group"], case["session"])].append(item)
    states = defaultdict(State)
    start = perf_counter()
    for turn in range(max(map(len, sessions.values()))):
        active = [
            (key, episode[turn])
            for key, episode in sessions.items()
            if len(episode) > turn
        ]
        for pos in range(0, len(active), args.batch_size):
            pack = active[pos : pos + args.batch_size]
            turns = [(item["case"]["question"], states[key]) for key, item in pack]
            for (key, item), response in zip(pack, dialogue.batch(turns), strict=True):
                item["dialogue"] = response
                states[key] = State(**response["state"])
    summary = metrics(items)
    json_file(
        args.output,
        {
            "suite_sha256": hashlib.sha256(args.suite.read_bytes()).hexdigest(),
            "encoder": args.encoder.name,
            "model": args.model.name,
            "index": str(args.index),
            "top_k": K,
            "device": torch.cuda.get_device_name() if args.device == "cuda" else "cpu",
            "batch_size": args.batch_size,
            "single_seconds": round(single_s, 2),
            "dialogue_seconds": round(perf_counter() - start, 2),
            "metrics": summary,
            "results": items,
        },
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
