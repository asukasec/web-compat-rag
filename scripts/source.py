"""Read the pinned archives without unpacking paths onto the filesystem."""
import json
import re
import tarfile
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from snapshots import BCD, ZH, COMMIT, VERSION, verify

DOMAINS = ("css", "api", "javascript", "html")
BROWSERS = {"chrome": "Chrome", "firefox": "Firefox", "safari": "Safari"}


def load_bcd(folder):
    verify(folder / BCD, BCD)
    with tarfile.open(folder / BCD) as tar:
        data = json.load(tar.extractfile("package/data.json"))
    if data["__meta"]["version"] != VERSION:
        raise ValueError("BCD 内部版本不符")
    return data


def load_pages(folder):
    verify(folder / ZH, ZH)
    pages = {}
    prefix = f"translated-content-{COMMIT}/files/zh-cn/"
    with tarfile.open(folder / ZH, "r|gz") as tar:
        for item in tar:
            if not (item.isfile() and item.name.startswith(prefix + "web/") and item.name.endswith("/index.md")):
                continue
            text = tar.extractfile(item).read().decode("utf-8")
            header, separator, body = text.removeprefix("---\n").partition("\n---\n")
            slug = re.search(r"^slug: (.+)$", header, re.M)
            if not separator or not slug or not body.strip():
                raise ValueError(f"无法解析中文页 {item.name}")
            key = str(PurePosixPath(item.name[len(prefix):]).parent)
            pages[key] = {"slug": slug[1].strip().strip("\"'"), "text": body.strip()}
    return pages


def url_key(url):
    return unquote(urlsplit(url).path.partition("/docs/")[2]).lower()


def records(node, path):
    if "__compat" in node:
        yield path, node["__compat"]
    for key, child in node.items():
        if key != "__compat" and isinstance(child, dict):
            yield from records(child, (*path, key))


def doc_link(page):
    return f"https://github.com/mdn/translated-content/blob/{COMMIT}/files/zh-cn/{page}/index.md"


def bcd_link(record):
    return f"https://github.com/mdn/browser-compat-data/blob/v{VERSION}/{record['source_file']}"
