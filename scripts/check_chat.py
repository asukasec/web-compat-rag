"""Exercise multi-turn answers, citations and session isolation on a running local Gradio app."""

import argparse
import json
from pathlib import Path

from gradio_client import Client


def check(url):
    first, second = (Client(url, verbose=False) for _ in range(2))
    log = []

    def ask(client, question, history, marker):
        messages, _ = client.predict(question, history, api_name="/ask")
        reply = messages[-1]["content"]
        if marker not in reply:
            raise AssertionError(f"{question} 期望 {marker}，实际收到 {reply}")
        log.append(
            {
                "question": question,
                "reply": reply,
                "session": "A" if client is first else "B",
            }
        )
        return messages

    history = ask(first, "Safari 15.3 能直接用 CSS :has() 吗？", [], "不支持")
    ask(second, "换成 Firefox 呢？", [], "请提供完整名称")
    history = ask(first, "最低要升到哪版？", history, "15.4")
    history = ask(first, "换成 Firefox 呢？", history, "121")
    if "/css/selectors/has/__compat/support/firefox" not in history[-1]["content"]:
        raise AssertionError("缺少 Firefox CSS 选择器的 BCD 引用")
    if first.predict(api_name="/reset")[0] != []:
        raise AssertionError("重置后仍有对话记录")
    ask(first, "最低要升到哪版？", [], "请提供完整名称")
    ask(first, "桌面 Firefox 最早从哪版支持父选择器？", [], "请提供完整名称")
    return log


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=7860)
    parser.add_argument(
        "--output", type=Path, default=Path("reports/dialogue-web.json")
    )
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(check(f"http://127.0.0.1:{args.port}"), ensure_ascii=False, indent=2)
        + "\n",
        encoding="utf-8",
    )
    print(args.output)
