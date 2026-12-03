"""Score structured predictions for one minimum-version QA split."""
import argparse
import gzip
import json
from pathlib import Path

from build import version_key


def field_scores(row, prediction):
    try:
        same_version = version_key(row["gold"]["version_added"]) == version_key(prediction.get("version_added"))
    except ValueError:
        same_version = False
    correct = same_version and prediction.get("status") == row["gold"]["status"]
    cited = set(prediction.get("citations", []))
    wanted = {row["zh_source"], row["bcd_source"] + "#" + row["bcd_pointer"]}
    return correct, len(cited & wanted), len(cited), len(wanted)


def score(rows, predictions):
    correct = hits = cited = wanted = total = answered = 0
    seen = set()
    for row in rows:
        key = row["bcd_pointer"]
        seen.add(key)
        answered += key in predictions
        ok, h, c, w = field_scores(row, predictions.get(key, {}))
        correct += ok
        hits += h
        cited += c
        wanted += w
        total += 1
    if set(predictions) - seen:
        raise ValueError("预测含本集合以外的题号")
    return dict(questions=total, submitted=answered, correct=correct,
                accuracy=correct / total if total else None,
                citation_micro_f1=2 * hits / (cited + wanted) if cited + wanted else None)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("gold", type=Path, help="qa/dev.jsonl.gz 或 qa/test.jsonl.gz")
    p.add_argument("predictions", type=Path, help="UTF-8 JSONL")
    args = p.parse_args()
    predictions = {}
    with args.predictions.open(encoding="utf-8") as stream:
        for line in stream:
            prediction = json.loads(line)
            key = prediction["bcd_pointer"]
            if key in predictions:
                raise ValueError(f"重复预测 {key}")
            predictions[key] = prediction
    with gzip.open(args.gold, "rt", encoding="utf-8") as stream:
        print(json.dumps(score(map(json.loads, stream), predictions)))
