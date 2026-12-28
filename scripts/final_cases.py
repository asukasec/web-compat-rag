"""Derive final evaluation cases from held-out pages using a deterministic sampling protocol."""

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from build import classify, feature_label, json_file, split, version_key
from snapshots import digest
from source import BROWSERS, load_bcd
from validate import at

DATA = Path("data")
TEST = DATA / "qa/test.jsonl.gz"
OUT = Path("evaluation/test-dialogues.json")


def heldout():
    manifest = json.loads((DATA / "manifest.json").read_text())
    if digest(TEST) != manifest["outputs_sha256"]["qa/test.jsonl.gz"]:
        raise ValueError("测试集与第一阶段清单不一致")
    with gzip.open(TEST, "rt", encoding="utf-8") as stream:
        rows = list(map(json.loads, stream))
    if not all(split(r["page"]) == "test" for r in rows):
        raise ValueError("测试题存在非测试页面")
    return rows


def ordered(rows, salt):
    return sorted(
        rows,
        key=lambda r: hashlib.sha256((salt + "/" + r["bcd_pointer"]).encode()).digest(),
    )


def generate():
    rows = heldout()
    bcd = load_bcd(Path("inputs"))
    by_feature = defaultdict(dict)
    for row in rows:
        by_feature[row["feature"]][row["browser"]] = row
    cases = []
    used_pages = set()

    def add(
        group,
        question,
        row=None,
        *,
        session=None,
        browser=None,
        version=None,
        condition=None,
        status=None,
    ):
        n = len(cases) + 1
        references = []
        if row is not None:
            used_pages.add(row["page"])
            browser = browser or row["browser"]
            pointer = row["bcd_pointer"].rsplit("/", 1)[0] + "/" + browser
            references = [row["zh_source"], row["bcd_source"] + "#" + pointer]
        minimum = row["version_added"] if row and status is None else None
        if status is None:
            status = "unknown" if row is None else "supported"
            if minimum and version and version_key(version) < version_key(minimum):
                status = "unsupported"
        cases.append(
            {
                "id": f"T{n:03}",
                "group": group,
                "session": session or f"case-{n}",
                "question": question,
                "page": row["page"] if row else None,
                "status": status,
                "version": minimum,
                "condition": condition,
                "citations": references,
            }
        )

    def pick(candidates, count, salt):
        pages = set(used_pages)
        result = []
        for r in ordered(candidates, salt):
            if r["page"] not in pages:
                result.append(r)
                pages.add(r["page"])
            if len(result) == count:
                return result
        raise ValueError(f"{salt} 缺少 {count - len(result)} 个独立测试页")

    for domain in ("api", "css", "html", "javascript"):
        for r in pick(
            (r for r in rows if r["feature"].split(".")[0] == domain),
            10,
            "single-" + domain,
        ):
            add("单轮", r["question"], r)

    def label(row):
        return feature_label(tuple(row["feature"].split(".")))

    topics = pick(
        (
            r
            for r in rows
            if r["browser"] == "safari" and "firefox" in by_feature[r["feature"]]
        ),
        20,
        "dialogue-topics",
    )
    for i in range(10):
        first, other = topics[i], topics[i + 10]
        ff = by_feature[first["feature"]]["firefox"]
        session = f"episode-{i + 1}"
        v = str(max(1, int(first["version_added"].split(".")[0]) - 1))

        def turn(q, row, version=None, episode=session):
            add("多轮", q, row, session=episode, version=version)

        turn(f"我们还在用 Safari {v}。{label(first)} 已经能用了吗？", first, v)
        turn(("最低得升到哪个版本？", "老版本不行的话，起步要哪版？")[i % 2], first)
        turn(("换成火狐呢？", "同事用 Firefox，也帮我看下。")[i % 2], ff)
        turn(
            f"改查{label(other)}，还是刚才那个浏览器。",
            by_feature[other["feature"]]["firefox"],
        )

    for r in pick(
        (r for r in rows if int(r["version_added"].split(".")[0]) > 1), 6, "boundary"
    ):
        v = r["version_added"]
        parts = list(map(int, v.split(".")))
        # Two real numeric boundaries, including an earlier major/minor version.
        earlier = (
            ".".join(map(str, [*parts[:-1], parts[-1] - 1]))
            if parts[-1] > 0
            else str(max(0, parts[0] - 1))
        )
        for asked in (earlier, v):
            add(
                "边界与条件",
                f"只部署在 {BROWSERS[r['browser']]} {asked}，{label(r)} 可以直接用吗？",
                r,
                version=asked,
            )

    pools = defaultdict(list)
    for versions in by_feature.values():
        r = next(iter(versions.values()))
        parts = [
            p.replace("~1", "/").replace("~0", "~")
            for p in r["bcd_pointer"][1:].split("/")[:-3]
        ]
        raw = at(bcd, parts)["__compat"]["support"]
        for browser in BROWSERS:
            kind = classify(raw.get(browser))
            if kind in ("upper_bound", "flag_required", "partial", "unsupported"):
                pools[kind].append(
                    dict(
                        r,
                        bcd_pointer=r["bcd_pointer"].rsplit("/", 1)[0] + "/" + browser,
                        browser=browser,
                    )
                )
    for kind, condition in [
        ("upper_bound", "上界"),
        ("flag_required", "开关"),
        ("partial", "部分"),
        ("unsupported", None),
    ]:
        for r in pick(pools[kind], 2, "condition-" + kind):
            add(
                "边界与条件",
                f"如果什么开关都不动，{BROWSERS[r['browser']]} 最早哪一版可以用{label(r)}？",
                r,
                condition=condition,
                status="unsupported" if kind == "unsupported" else "unknown",
            )

    missing = [
        "我上次聊的那个功能，最低要求多少？",
        "Firefox 得升到哪版才行？",
        "官网只写了一个方法名，Safari 支持 .open() 吗？",
        "Chrome 能不能用我自己封装的 FancyGrid.draw？",
        "浏览器里的选择器最低从哪版开始有？",
        "Safari 支持 :made-up-feature() 吗？",
        "桌面 Chrome 里 AcmeCanvas.paint 从哪版开始？",
        "谷歌浏览器支持 css.properties.future-paint-mode 吗？",
        "Opera 桌面可以使用 <textarea> 吗？",
        "安卓的火狐能否用 Array.isArray？",
        "手机 Safari 的 <input> 能直接用吗？",
        "Edge 的桌面版本什么时候加的 JSON.stringify？",
        "iPhone 上的 Safari 支持 WebSocket 吗？",
        "WebView 可以用 Array.from 吗？",
        "Firefox 夜间版会支持 <dialog> 吗？",
        "Chrome 最新版本对 <details> 的支持怎么样？",
        "Safari 15.x 能直接使用 Uint8Array 吗？",
        "桌面 Safari 和 Chrome 都从哪一版支持 Map？",
        "Firefox 60 或 72，具体哪一版能用 Proxy？",
        "Safari 上说的那个事件，能不能用？",
    ]
    for q in missing:
        add("缺证与范围", q)
    if Counter(c["group"] for c in cases) != {
        "单轮": 40,
        "多轮": 40,
        "边界与条件": 20,
        "缺证与范围": 20,
    }:
        raise ValueError("测试分层数量不符")
    return cases


if __name__ == "__main__":
    json_file(OUT, generate())
    print(OUT, digest(OUT))
