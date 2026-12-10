"""Fetch the six inference files from the pinned BAAI Chinese encoder snapshot."""

import argparse
import hashlib
import os
import shutil
import tempfile
from concurrent.futures import ThreadPoolExecutor
from http.client import IncompleteRead
from pathlib import Path
from urllib.request import Request, urlopen

from snapshots import digest

REVISION = "7999e1d3359715c523056ef9478215996d62a620"
MODEL_DIR = Path("inputs/bge-small-zh-v1.5") / REVISION
BASE = f"https://huggingface.co/BAAI/bge-small-zh-v1.5/resolve/{REVISION}"
# Git blob IDs for regular files, LFS payload SHA-256 for weights.
FILES = {
    "config.json": "f79ec8dfc5812a1d5d7d2e69253eb9054be2246d",
    "model.safetensors": "354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026",
    "special_tokens_map.json": "a8b3208c2884c4efb86e49300fdd3dc877220cdf",
    "tokenizer.json": "cdb3043fc938fc918c06e66cf704c2ba58f88747",
    "tokenizer_config.json": "3a59388f0fd1bd22dec2ce7902c1be8e1fb84107",
    "vocab.txt": "ca4f9781030019ab9b253c6dcb8c7878b6dc87a5",
}


def verify(path, expected):
    if len(expected) == 64:
        actual = digest(path)
    else:
        content = path.read_bytes()
        actual = hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
    if actual != expected:
        raise ValueError(f"{path.name} 校验不符 {actual}")


def fetch_weights(target):
    size = 95827648
    block = 4 * 1024 * 1024
    url = BASE + "/model.safetensors"

    def read_block(start):
        end = min(start + block, size) - 1
        payload = bytearray()
        for attempt in range(6):
            offset = start + len(payload)
            req = Request(
                f"{url}?download=true&offset={offset}&attempt={attempt}",
                headers={"Range": f"bytes={offset}-{end}"},
            )
            try:
                with urlopen(req, timeout=90) as src:
                    if (
                        src.status != 206
                        or src.headers.get("Content-Range") != f"bytes {offset}-{end}/{size}"
                    ):
                        raise OSError("权重服务器没有返回请求的字节区间")
                    try:
                        payload.extend(src.read())
                    except IncompleteRead as interrupted:
                        payload.extend(interrupted.partial)
                if len(payload) == end - start + 1:
                    return payload
            except OSError:
                if attempt == 5:
                    raise
        raise OSError(f"权重区间 {start}-{end} 未下载完整")

    with ThreadPoolExecutor(max_workers=4) as pool, target.open("wb") as out:
        for part in pool.map(read_block, range(0, size, block)):
            out.write(part)


def fetch(dest):
    dest.mkdir(parents=True, exist_ok=True)
    for name, expected in FILES.items():
        target = dest / name
        if target.exists():
            verify(target, expected)
        else:
            with tempfile.TemporaryDirectory(dir=dest) as tmp:
                candidate = Path(tmp) / name
                if name == "model.safetensors":
                    fetch_weights(candidate)
                else:
                    with (
                        urlopen(f"{BASE}/{name}?download=true", timeout=120) as src,
                        candidate.open("wb") as out,
                    ):
                        shutil.copyfileobj(src, out)
                verify(candidate, expected)
                os.replace(candidate, target)
        print(target, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=MODEL_DIR)
    fetch(parser.parse_args().output)
