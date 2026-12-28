"""Rescore the saved drafts and final answers without changing any model inputs."""

import json
from collections import Counter, defaultdict
from pathlib import Path

from build import json_file
from eval_dialogue import grade, metrics
from snapshots import digest

REPORTS = Path("reports")


def summarize(test, retrieval):
    rows = test["results"]
    if metrics(rows) != test["metrics"]:
        raise ValueError("逐轮复算结果与原始评分不一致")
    # Keep the original clarification decisions whenever the model was not invoked.
    drafts = [
        {
            "case": r["case"],
            "single": r["dialogue"]["draft"] or r["dialogue"],
            "dialogue": r["dialogue"],
        }
        for r in rows
    ]
    stages = {
        "single": test["metrics"]["single"],
        "before_check": metrics(drafts)["single"],
        "final": test["metrics"]["dialogue"],
    }
    comparisons = defaultdict(list)
    sessions = defaultdict(list)
    for item, pair in zip(rows, drafts, strict=True):
        case = item["case"]
        before = grade(case, pair["single"])["strict"]
        after = grade(case, pair["dialogue"])["strict"]
        comparisons[f"{int(before)}->{int(after)}"].append(case["id"])
        if case["group"] == "多轮":
            sessions[case["session"]].append(
                [grade(case, item["single"])["strict"], before, after]
            )
    domains = {}
    misses = Counter()
    for row in retrieval["ranks"]:
        feature = row["pointer"].split("/__compat/")[0]
        domain = feature.split("/")[1]
        hits = domains.setdefault(domain, {"n": 0, "single": 0, "dialogue": 0})
        hits["n"] += 1
        for arm in ("single", "dialogue"):
            hits[arm] += int(row[arm] is not None and row[arm] <= 5)
        if row["dialogue"] is None:
            misses[feature] += 1
    if any(
        sum(v[arm] for v in domains.values()) != retrieval["hits_at_k"][arm][-1]
        for arm in ("single", "dialogue")
    ):
        raise ValueError("分领域统计与全量召回记录不一致")
    return {
        "stages": stages,
        "routes": Counter(r["dialogue"]["route"] for r in rows),
        "strict_transitions": comparisons,
        "sessions": sessions,
        "complete_sessions": {
            k: sum(all(turn[i] for turn in s) for s in sessions.values())
            for i, k in enumerate(stages)
        },
        "retrieval_by_domain": domains,
        "misses_by_feature": misses,
    }


def main():
    source = REPORTS / "final-test.json"
    retrieval = REPORTS / "test-recall.json"
    test = json.loads(source.read_text())
    if test["suite_sha256"] != digest(Path("evaluation/test-dialogues.json")):
        raise ValueError("测试题单已变化")
    result = summarize(test, json.loads(retrieval.read_text()))
    result["inputs"] = {f.name: digest(f) for f in (source, retrieval)}
    json_file(REPORTS / "final-analysis.json", result)
    print({k: v["全部"] for k, v in result["stages"].items()})
    print(result["complete_sessions"])


if __name__ == "__main__":
    main()
