"""Validate the exported files against both pinned sources and independently audit examples."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
import tarfile

from build import json_file, split
from snapshots import SOURCE_PIN, SOURCE_TAR, VERSION, digest, verify
from source import BROWSERS, bcd_link, doc_link, load_bcd, load_pages, url_key


def require(value, message):
    if not value:
        raise ValueError(message)


def rows(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        yield from map(json.loads, stream)


def at(node, parts):
    for key in parts:
        node = node[key]
    return node


def validate(data, inputs):
    manifest = json.loads((data / "manifest.json").read_text())
    require(manifest["mode"] == "full", "此审计要求完整输入")
    for p, sha in manifest["outputs_sha256"].items():
        require(digest(data / p) == sha, f"生成物校验失败 {p}")
    require(manifest["index_inputs"] == ["corpus/pages.jsonl.gz", "corpus/facts.jsonl.gz"], "检索入口变更")
    bcd = load_bcd(inputs)
    pages = load_pages(inputs)
    source_pages = {}
    for doc in rows(data / manifest["index_inputs"][0]):
        page = doc["page"]
        require(page not in source_pages and doc == dict(page=page, zh_source=doc_link(page), **pages[page]),
                f"中文说明不一致 {page}")
        source_pages[page] = doc["slug"]
    facts = {}
    for f in rows(data / manifest["index_inputs"][1]):
        ref = f["bcd_pointer"]
        require(ref not in facts, ref)
        parts = [s.replace("~1", "/").replace("~0", "~") for s in ref[1:].split("/")]
        browser = f["browser"]
        feature = parts[:-3]
        rec = at(bcd, feature)["__compat"]
        version = rec["support"][browser]
        page = f["page"]
        require(browser in BROWSERS and parts[-3:] == ["__compat", "support", browser], ref)
        require(version.keys() <= {"version_added", "release_date", "impl_url"} and
                f["version_added"] == version["version_added"], ref)
        require(source_pages[page].lower() == url_key(rec["mdn_url"]), ref)
        require(f == dict(feature=".".join(feature), browser=browser, version_added=version["version_added"],
                          page=page, zh_source=doc_link(page), bcd_source=bcd_link(rec), bcd_pointer=ref), ref)
        facts[ref] = f
    pages_seen, qa, questions, splits = {}, {}, set(), Counter()
    for group in ("dev", "test"):
        for row in rows(data / f"qa/{group}.jsonl.gz"):
            page, ref = row["page"], row["bcd_pointer"]
            require(pages_seen.setdefault(page, group) == split(page) == group, page)
            require(ref not in qa and row["question"] not in questions, ref)
            require(all(row[k] == v for k, v in facts[ref].items()), ref)
            require(row["gold"] == {"status": "supported", "version_added": facts[ref]["version_added"]}, ref)
            qa[ref] = row
            questions.add(row["question"])
            splits[group] += 1
    require(set(qa) == set(facts) and len(qa) >= 5000, "QA/事实数量不符")
    require(set(source_pages) == set(pages_seen), "中文页集合不符")
    examples = json.loads((data / "examples.json").read_text())
    require(len({q["bcd_pointer"] for q in examples}) == len(examples) == 10, "样例数量不符")
    verify(inputs / SOURCE_TAR, SOURCE_TAR, SOURCE_PIN)
    audits = []
    with tarfile.open(inputs / SOURCE_TAR) as tar:
        for q in examples:
            ref = q["bcd_pointer"]
            require(q == qa[ref] and split(q["page"]) == "dev", ref)
            rel = q["bcd_source"].split(f"/blob/v{VERSION}/")[1]
            parts = ref[1:].split("/")
            raw_file = json.load(tar.extractfile(f"browser-compat-data-{VERSION}/{rel}"))
            stmt = at(raw_file, parts)
            require(stmt["version_added"] == q["gold"]["version_added"], ref)
            audits.append(dict(question=q["question"], answer=q["answer"], zh_source=q["zh_source"],
                               bcd_source=q["bcd_source"], bcd_pointer=ref, git_statement=stmt))
    return dict(verified_qa=len(qa), unique_questions=len(questions), source_pages=len(source_pages),
                splits=splits, overlapping_pages=0, index_inputs=manifest["index_inputs"],
                verified_outputs=len(manifest["outputs_sha256"]),
                bcd_git_audit={"url": SOURCE_PIN[0], "archive_sha256": SOURCE_PIN[1], "examples": audits})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    parser.add_argument("--report", type=Path, default=Path("reports/validation.json"))
    args = parser.parse_args()
    result = validate(args.data, args.inputs)
    json_file(args.report, result)
    print(f"{result['verified_qa']} QA；{result['source_pages']} 中文页；10/10 Git 标签样例；开发/测试重叠 0 页")
