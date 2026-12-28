"""Query the local service, check its citations and save a self-contained HTML replay."""

import argparse
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

WEB = Path(__file__).resolve().parents[1] / "web"
SEQUENCE = [
    ("Safari 15.3 能直接用 CSS :has() 吗？", "safari", "不支持"),
    ("最低要升到哪版？", "safari", "15.4"),
    ("换成 Firefox 呢？", "firefox", "121"),
]


def record(port):
    client = build_opener(ProxyHandler({}))
    base = f"http://127.0.0.1:{port}/api/"
    with client.open(base + "start", timeout=15) as response:
        start = json.load(response)
    state, turns = {}, []
    for question, browser, marker in SEQUENCE:
        request = Request(
            base + "ask",
            data=json.dumps({"question": question, "state": state}).encode(),
            headers={"Content-Type": "application/json"},
        )
        with client.open(request, timeout=180) as response:
            turn = json.load(response)
        state = turn["state"]
        ref = turn["panel"]["reference"]
        if (
            marker not in turn["answer"]
            or ref["pointer"] != "/css/selectors/has/__compat/support/" + browser
            or not ref["zh"].endswith("/_colon_has/index.md")
            or not ref["bcd"].endswith("/css/selectors/has.json")
        ):
            raise ValueError(turn)
        turns.append(turn)
    return {"start": start, "turns": turns}


def render(data):
    html = (WEB / "index.html").read_text()
    css = (WEB / "style.css").read_text()
    js = (WEB / "client.js").read_text()
    payload = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    return html.replace(
        '<link rel="stylesheet" href="/assets/style.css">', f"<style>{css}</style>"
    ).replace(
        '<script src="/assets/client.js"></script>',
        f"<script>window.recording={payload};</script>\n<script>{js}</script>",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument("--output", type=Path, default=Path("reports/demo.html"))
    args = parser.parse_args()
    capture = record(args.port)
    args.output.write_text(render(capture), encoding="utf-8")
    print(args.output)
