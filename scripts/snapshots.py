"""Fetch or verify the two pinned upstream archives. Python standard library only."""
import argparse
import hashlib
import os
import shutil
import tempfile
import urllib.request
from pathlib import Path

VERSION = "8.1.11"
COMMIT = "5aa44e5cb2dd8f50315c23eedb978693dc21b9e4"
BCD = f"browser-compat-data-{VERSION}.tgz"
ZH = f"translated-content-{COMMIT}.tar.gz"
SOURCES = {
    BCD: (f"https://registry.npmjs.org/@mdn/browser-compat-data/-/{BCD}",
          "7f6cab443073ef54823a218982957d266fbc243c0c9eaf10a65d0e0a1f785a44"),
    ZH: (f"https://codeload.github.com/mdn/translated-content/tar.gz/{COMMIT}",
         "e597129b50efbafeb6594967ec99c1b0f8733ae4d1368abfb37ca8e91fee0ea9"),
}


SOURCE_TAR = f"bcd-source-v{VERSION}.tar.gz"
SOURCE_PIN = (f"https://codeload.github.com/mdn/browser-compat-data/tar.gz/refs/tags/v{VERSION}",
              "ce2970c1970744420dcdad59244f495d3202b0510cf0831e082f038661725e9a")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(path, name, pin=None):
    url, expected = pin or SOURCES[name]
    if not path.is_file():
        raise ValueError(f"缺少 {name}：{path}，固定来源 {url}")
    checksum = digest(path)
    if checksum != expected:
        raise ValueError(f"{path} SHA-256 不符：{checksum}，预期 {expected}")


def fetch(folder, offline, with_source):
    folder.mkdir(parents=True, exist_ok=True)
    errors = []
    archives = dict(SOURCES)
    if with_source:
        archives[SOURCE_TAR] = SOURCE_PIN
    for name, pin in archives.items():
        url, expected = pin
        target = folder / name
        try:
            if target.exists() or offline:
                verify(target, name, pin)
            else:
                with tempfile.TemporaryDirectory(dir=folder) as tmp:
                    candidate = Path(tmp) / name
                    with urllib.request.urlopen(url, timeout=90) as src, candidate.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    verify(candidate, name, pin)
                    os.replace(candidate, target)
            print(f"{expected}  {target}")
        except (OSError, ValueError) as error:
            errors.append(f"{name} ({url} → {target}): {error}")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--with-source", action="store_true", help="含 BCD Git 标签归档，用于独立抽查")
    args = parser.parse_args()
    fetch(args.inputs, args.offline, args.with_source)
