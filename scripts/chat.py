"""Session-local Gradio chat for desktop browser evidence."""

import os
from html import escape
from threading import Lock

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import gradio as gr
import uvicorn
from baseline import Baseline, arguments
from dialogue import Dialogue, State
from presentation import create_site


def create_app(dialogue, lock=None):
    lock = lock or Lock()

    def respond(question, saved, history):
        with lock:
            reply = dialogue.batch([(question, State(**(saved or {})))])[0]
        text = escape(reply["answer"])
        ref = reply["reference"]
        if ref:
            text += (
                f"\n\n[MDN 中文说明]({ref['zh']}) · [BCD 原始文件]({ref['bcd']})"
                f"\n\n浏览器记录　`{ref['pointer']}`"
            )
        history = [
            *(history or []),
            {"role": "user", "content": escape(question)},
            {"role": "assistant", "content": text},
        ]
        return history, reply["state"], ""

    with gr.Blocks(title="浏览器兼容性多轮问答") as app:
        gr.Markdown(
            "# 浏览器兼容性多轮问答\n查询桌面 Chrome、Firefox 和 Safari。可在同一对话中更换浏览器或追问版本。"
        )
        chat = gr.Chatbot(type="messages", label="对话", height=420)
        saved = gr.State()
        question = gr.Textbox(
            label="问题", placeholder="Safari 15.3 能直接用 CSS :has() 吗？"
        )
        with gr.Row():
            send = gr.Button("发送", variant="primary")
            reset = gr.Button("新对话")
        gr.on(
            triggers=[send.click, question.submit],
            fn=respond,
            inputs=[question, saved, chat],
            outputs=[chat, saved, question],
            api_name="ask",
            concurrency_id="chat",
        )
        reset.click(
            fn=lambda: ([], None, ""),
            outputs=[chat, saved, question],
            api_name="reset",
            concurrency_id="chat",
        )
    return app


if __name__ == "__main__":
    parser = arguments(__doc__)
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    engine = Baseline(args.index, args.encoder, args.model, args.device)
    dialogue = Dialogue(engine)
    lock = Lock()
    site = create_site(dialogue, lock)
    gr.mount_gradio_app(
        site,
        create_app(dialogue, lock).queue(max_size=8),
        path="/gradio",
        show_api=False,
    )
    uvicorn.run(site, host="127.0.0.1", port=args.port)
