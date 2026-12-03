"""Generate one Chinese minimum-version QA per unqualified, dated desktop fact."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
import re
import tempfile
from pathlib import Path

from snapshots import COMMIT, SOURCES, VERSION, digest
from source import BROWSERS, DOMAINS, bcd_link, doc_link, load_bcd, load_pages, records, url_key

NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)*")
FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "sample.json"


def version_key(value):
    if not isinstance(value, str) or not NUMBER.fullmatch(value):
        raise ValueError(f"非明确数字版本：{value!r}")
    segments = list(map(int, value.split(".")))
    while len(segments) > 1 and segments[-1] == 0:
        segments.pop()
    return tuple(segments)


def classify(statement):
    if isinstance(statement, list):
        return "multiple_statements"
    if not isinstance(statement, dict):
        return "unknown"
    if statement.get("flags"):
        return "flag_required"
    if statement.get("partial_implementation"):
        return "partial"
    if set(statement) - {"version_added", "impl_url", "release_date"}:
        return "other_qualification"
    version = statement.get("version_added")
    if version is False:
        return "unsupported"
    if version is True:
        return "supported_start_unknown"
    if isinstance(version, str) and NUMBER.fullmatch(version):
        return "exact"
    if isinstance(version, str) and version.startswith("≤"):
        return "upper_bound"
    return "unknown"


def split(page):
    return "test" if int(hashlib.sha256(page.encode()).hexdigest()[:8], 16) % 5 == 0 else "dev"


def page_lookup(pages):
    slugs = {p["slug"].lower(): key for key, p in pages.items()}
    if len(slugs) != len(pages):
        raise ValueError("重复中文 slug")
    return slugs


def pointer(path):
    return "/" + "/".join(k.replace("~", "~0").replace("/", "~1") for k in path)


def feature_label(path):
    if path[:2] == ("css", "selectors") and path[2:] == ("has",):
        return "CSS 选择器 :has()"
    if path[:2] == ("css", "properties") and len(path) == 3:
        return f"CSS 属性 {path[2]}"
    if path[0] == "api":
        return f"Web API {'.'.join(path[1:])}"
    if path[:2] == ("javascript", "builtins"):
        return f"JavaScript 内置特性 {'.'.join(path[2:])}"
    if path[:2] == ("html", "elements") and len(path) == 3:
        return f"HTML 元素 <{path[2]}>"
    return f"Web 特性 {'.'.join(path)}"


def json_file(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def json_lines(path, rows):
    with path.open("wb") as raw, gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as out:
        for row in rows:
            out.write((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


def collect(bcd, pages):
    slugs = page_lookup(pages)
    facts, qa = [], []
    prior = []
    counts = Counter()
    for domain in DOMAINS:
        for path, rec in records(bcd[domain], (domain,)):
            key = url_key(rec.get("mdn_url", ""))
            if key not in slugs and key not in pages:
                counts["no_mdn_url" if not key else "no_chinese_page"] += 1
                continue
            page = slugs.get(key, key)
            for browser, name in BROWSERS.items():
                stmt = rec["support"].get(browser)
                state = classify(stmt)
                counts[state] += 1
                if state != "exact":
                    continue
                feature = ".".join(path)
                if key in pages:
                    prior.append((feature, browser, key))
                version = stmt["version_added"]
                ref = pointer((*path, "__compat", "support", browser))
                fact = dict(feature=feature, browser=browser, version_added=version, page=page,
                            zh_source=doc_link(page), bcd_source=bcd_link(rec), bcd_pointer=ref)
                facts.append(fact)
                label = feature_label(path)
                qa.append(dict(**fact, question=f"桌面 {name} 从哪个版本开始支持 {label}？",
                               answer=f"桌面 {name} 从 {version} 开始支持 {label}。",
                               gold={"status": "supported", "version_added": version}))
    return facts, qa, prior, counts


def stats(keys):
    keys = set(keys)
    return dict(pairs=len(keys), features=len({f for f, _, _ in keys}), pages=len({p for _, _, p in keys}))


def examples(dev):
    preferred = [
        ("css.selectors.has", "safari"), ("css.selectors.has", "firefox"),
        ("html.elements.dialog", "chrome"), ("api.AbortController", "firefox"),
        ("javascript.builtins.Promise.all", "safari"), ("css.properties.display", "chrome"),
        ("api.URL", "safari"), ("html.elements.details", "firefox"),
        ("javascript.builtins.Array.from", "chrome"), ("css.properties.opacity", "safari"),
    ]
    by_key = {(q["feature"], q["browser"]): q for q in dev}
    chosen = [by_key[k] for k in preferred if k in by_key]
    used_features = {q["feature"] for q in chosen}
    for q in sorted(dev, key=lambda x: hashlib.sha256(x["bcd_pointer"].encode()).digest()):
        if len(chosen) >= 10:
            break
        if q["feature"] not in used_features:
            chosen.append(q)
            used_features.add(q["feature"])
    return chosen


def build(out, bcd, pages, sample):
    facts, qa, prior, counts = collect(bcd, pages)
    used = sorted({f["page"] for f in facts})
    keys = [(r["feature"], r["browser"], r["page"]) for r in qa]
    if len(qa) != len({(f, b) for f, b, _ in keys}) or len(qa) != len({r["question"] for r in qa}):
        raise ValueError("重复事实或重复问题")
    if not set(prior).issubset(keys):
        raise ValueError("旧口径中有事实丢失或指向其他页面")
    full, direct = stats(keys), stats(prior)
    scores = {"mode": "sample" if sample else "full", "chinese_input_pages": len(pages),
              "historical_method": direct, "slug_method": full,
              "added": {k: full[k] - direct[k] for k in direct}, "classification": dict(sorted(counts.items())),
              "browsers": dict(Counter(r["browser"] for r in qa)), "splits": {}}
    for dest in ["qa", "corpus"]:
        (out / dest).mkdir(parents=True)
    json_lines(out / "corpus/facts.jsonl.gz", facts)
    json_lines(out / "corpus/pages.jsonl.gz", (dict(page=p, zh_source=doc_link(p), **pages[p]) for p in used))
    for partition in ("dev", "test"):
        rows = [q for q in qa if split(q["page"]) == partition]
        scores["splits"][partition] = {"qa": len(rows), "pages": len({q["page"] for q in rows})}
        json_lines(out / f"qa/{partition}.jsonl.gz", rows)
        if partition == "dev":
            json_file(out / "examples.json", examples(rows))
    json_file(out / "stats.json", scores)
    manifest = {"mode": scores["mode"], "bcd_version": VERSION, "zh_commit": COMMIT,
                "upstream": {name: {"url": url, "sha256": sha} for name, (url, sha) in SOURCES.items()},
                "command": "python3 scripts/build.py" + (" --sample" if sample else ""),
                "index_inputs": ["corpus/pages.jsonl.gz", "corpus/facts.jsonl.gz"],
                "outputs_sha256": {p.relative_to(out).as_posix(): digest(p) for p in sorted(out.rglob("*")) if p.is_file()}}
    if sample:
        manifest["fixture_sha256"] = digest(FIXTURE)
    json_file(out / "manifest.json", manifest)
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    out = args.output or Path("scratch/sample" if args.sample else "data")
    if args.sample:
        fixture = json.loads(FIXTURE.read_text())
        bcd, pages = fixture["bcd"], fixture["pages"]
    else:
        bcd, pages = load_bcd(args.inputs), load_pages(args.inputs)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        staged = Path(tmp)
        scores = build(staged, bcd, pages, args.sample)
        out.mkdir(exist_ok=True)
        # Publish the checksum manifest last, so an interrupted run is detectable.
        files = sorted(p for p in staged.rglob("*") if p.is_file() and p.name != "manifest.json")
        for p in [*files, staged / "manifest.json"]:
            dest = out / p.relative_to(staged)
            dest.parent.mkdir(parents=True, exist_ok=True)
            p.replace(dest)
    print(json.dumps(scores, ensure_ascii=False))
    if not args.sample and scores["slug_method"]["pairs"] < 5000:
        raise SystemExit("完整输入生成量低于 5000，请检查 stats.json")


if __name__ == "__main__":
    main()
