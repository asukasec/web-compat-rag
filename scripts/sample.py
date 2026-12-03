"""Refresh the small, real offline fixture from the verified archives."""
import argparse
from pathlib import Path
from source import DOMAINS, load_bcd, load_pages, url_key
from build import FIXTURE, json_file, page_lookup


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, default=Path("inputs"))
    inputs = parser.parse_args().inputs
    full = load_bcd(inputs)
    pages = load_pages(inputs)
    slugs = page_lookup(pages)
    small = {d: {} for d in DOMAINS}
    selected = {}
    for feature in ("css.selectors.has", "css.properties.display", "api.Node.baseURI", "html.elements.dialog",
                    "api.AbortController", "javascript.builtins.Promise.all"):
        source, target = full, small
        for key in feature.split("."):
            source = source[key]
            target = target.setdefault(key, {})
        rec = source["__compat"]
        target["__compat"] = rec
        page = slugs[url_key(rec["mdn_url"])]
        selected[page] = dict(pages[page], text=pages[page]["text"].split("\n\n")[0])
    json_file(FIXTURE, {"bcd": small, "pages": selected})


if __name__ == "__main__":
    main()
