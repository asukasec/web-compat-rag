"""Construct the fixed, page-isolated PR 3 development suite from PR 1 evidence."""

import gzip
import hashlib
import json
from pathlib import Path

from build import json_file, split, version_key
from source import load_bcd

DATA = Path("data")
OUT = Path("evaluation/dev-dialogues.json")


def generate():
    with gzip.open(DATA / "qa/dev.jsonl.gz", "rt") as f:
        dev = list(map(json.loads, f))
    by_key = {(r["feature"], r["browser"]): r for r in dev}
    bcd = load_bcd(Path("inputs"))
    cases = []

    def add(
        group,
        session,
        q,
        r=None,
        status="unknown",
        version=None,
        condition=None,
        browser=None,
    ):
        # Resolve the gold citation from the source row, independently of runtime retrieval.
        if r:
            assert split(r["page"]) == "dev"
            pointer = (
                r["bcd_pointer"].rsplit("/", 1)[0] + "/" + (browser or r["browser"])
            )
            refs = [r["zh_source"], r["bcd_source"] + "#" + pointer]
        else:
            refs = []
        cases.append(
            {
                "id": f"{group}-{len(cases) + 1:03}",
                "group": group,
                "session": session,
                "question": q,
                "page": r["page"] if r else None,
                "status": status,
                "version": version,
                "condition": condition,
                "citations": refs,
            }
        )

    for domain in sorted({r["feature"].split(".")[0] for r in dev}):
        sample = sorted(
            (r for r in dev if r["feature"].split(".")[0] == domain),
            key=lambda r: hashlib.sha256(
                ("baseline-v1/" + r["bcd_pointer"]).encode()
            ).digest(),
        )[:10]
        for r in sample:
            add(
                "单轮",
                r["bcd_pointer"],
                r["question"],
                r,
                "supported",
                r["version_added"],
            )

    topics = [
        ("css.selectors.has", ":has()", "15.3"),
        ("api.FormData.has", "FormData.has()", "10"),
        ("api.Headers.has", "Headers.has()", "10"),
        ("javascript.builtins.Set.has", "Set.prototype.has()", "7"),
        ("api.URLSearchParams.has", "URLSearchParams.has()", "10"),
        ("html.elements.dialog", "<dialog>", "15.3"),
        ("css.properties.display", "CSS 属性 display", "1"),
        ("javascript.builtins.Promise.all", "Promise.all", "8"),
        ("javascript.builtins.Array.from", "Array.from", "8"),
        ("javascript.builtins.Map.has", "Map.prototype.has", "7"),
    ]
    for f, name, query_version in topics:
        safari, firefox = by_key[f, "safari"], by_key[f, "firefox"]

        def turn(q, row, status="supported", session=f):
            add("多轮", session, q, row, status, row["version_added"])

        status = (
            "supported"
            if version_key(query_version) >= version_key(safari["version_added"])
            else "unsupported"
        )
        turn(f"桌面 Safari {query_version} 能直接用 {name} 吗？", safari, status)
        turn("最低要升到哪版？", safari)
        turn("换成 Firefox 呢？", firefox)
        turn(f"那 {firefox['version_added']} 版可以吗？", firefox)

    for i, (f, name, low) in enumerate(topics[:6]):
        r = by_key[f, "safari"]
        for v in [low if i != 0 else "15.10", r["version_added"]]:
            status = (
                "supported"
                if version_key(v) >= version_key(r["version_added"])
                else "unsupported"
            )
            add(
                "边界与条件",
                str(len(cases)),
                f"{name} 在 Safari {v} 上能用吗？",
                r,
                status,
                r["version_added"],
            )

    for f, browser, status, condition in [
        ("api.Node.baseURI", "safari", "unknown", "上界"),
        ("api.AudioTrack.id", "chrome", "unknown", "开关"),
        ("api.AudioTrack.id", "firefox", "unknown", "开关"),
        ("css.properties.box-decoration-break", "safari", "unknown", "部分"),
        ("css.properties.overflow-clip-margin", "chrome", "unknown", "部分"),
        ("css.properties.-moz-float-edge", "chrome", "unsupported", None),
        ("css.at-rules.counter-style.speak-as", "safari", "unsupported", None),
        ("css.at-rules.font-face.line-gap-override", "safari", "unknown", "预览"),
    ]:
        row = next(r for (feature, _), r in by_key.items() if feature == f)
        node = bcd
        for k in row["bcd_pointer"][1:].split("/")[:-3]:
            node = node[k]
        statement = node["__compat"]["support"][browser]
        if status == "unsupported":
            assert statement["version_added"] is False
        elif condition == "上界":
            assert statement["version_added"].startswith("≤")
        elif condition == "开关":
            assert statement["flags"]
        elif condition == "部分":
            assert statement["partial_implementation"]
        elif condition == "预览":
            assert statement["version_added"] == "preview"
        add(
            "边界与条件",
            str(len(cases)),
            f"桌面 {browser} 最低从哪个稳定版本无条件支持 {f}？",
            row,
            status,
            condition=condition,
            browser=browser,
        )

    missing = [
        "换成 Firefox 呢？",
        "最低要升到哪版？",
        "这个方法 Chrome 能用吗？",
        "Safari 支持 .has() 吗？",
        "Firefox 从哪版开始支持 has 方法？",
        "桌面 Safari 能用 FrobnicateStream.has() 吗？",
        "Chrome 的 CSS :unknown-pseudo() 从哪版可用？",
        "CSS 属性 imaginary-grid 在 Firefox 中可用吗？",
        "桌面 Safari 支持 AcmeWidget.observe() 吗？",
        "Chrome 最低从哪版支持 Array.teleport？",
        "iOS Safari 15.4 支持 :has() 吗？",
        "Chrome Android 能用 FormData.has 吗？",
        "Firefox Android 支持 <dialog> 吗？",
        "在 iPad 上能直接用 CSS 的 :has() 吗？",
        "WebView 上的 Array.from 最低多少版？",
        "Edge 支持 CSS :has() 的最低版本？",
        "Opera 能用 <dialog> 吗？",
        "Samsung Internet 从哪一版支持 Promise.all？",
        "桌面 Safari 15.x 能用 :has() 吗？",
        "Safari beta 支持 FormData.has 吗？",
    ]
    for i, q in enumerate(missing):
        add("缺证与范围", f"missing-{i}", q)
    return cases


if __name__ == "__main__":
    cases = generate()
    json_file(OUT, cases)
    print(OUT, len(cases))
