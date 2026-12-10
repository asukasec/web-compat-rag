"""Local single-turn Gradio app. Links point to immutable MDN and BCD snapshots."""

import os

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import gradio as gr
from baseline import Baseline, arguments


def answer_for_screen(engine, question):
    text = question.strip()
    if not text or len(text) > 600:
        return "请输入 1 至 600 个字符的问题。", ""
    item = engine.answer_batch([text])[0]
    ref = item["reference"]
    if not ref:
        return item["answer"], "本次回答未引用检索到的记录。"
    lines = [f"[MDN 中文说明]({ref['zh']})"]
    if "bcd" in ref:
        lines.extend([f"[BCD 浏览器记录]({ref['bcd']})", f"文件内定位　`{ref['pointer']}`"])
    return item["answer"], "\n\n".join(lines)


def main():
    parser = arguments(__doc__)
    parser.add_argument("--port", type=int, default=7860)
    args = parser.parse_args()
    engine = Baseline(args.index, args.encoder, args.model, args.device)
    with gr.Blocks(
        title="桌面浏览器兼容性问答",
        theme=gr.themes.Soft(
            primary_hue="teal", font=["Noto Sans CJK SC", "sans-serif"], font_mono=["monospace"]
        ),
        css=".gradio-container {max-width: 900px !important; margin: 28px auto !important;}",
    ) as demo:
        gr.Markdown(
            "# 桌面浏览器兼容性问答\n查询 Chrome、Firefox 和 Safari 的支持版本。每次提问请写明特性和浏览器。"
        )
        question = gr.Textbox(
            label="问题", placeholder="桌面 Safari 15.3 能直接用 CSS 选择器 :has() 吗？", lines=2
        )
        ask = gr.Button("查询兼容性", variant="primary")
        answer = gr.Textbox(label="回答", interactive=False, lines=2)
        gr.Markdown("### 引用来源")
        evidence = gr.Markdown()
        gr.on(
            triggers=[ask.click, question.submit],
            fn=lambda q: answer_for_screen(engine, q),
            inputs=question,
            outputs=[answer, evidence],
            api_name="ask",
            concurrency_limit=1,
        )
    demo.queue(max_size=8).launch(
        server_name="127.0.0.1", server_port=args.port, share=False, show_error=True, show_api=False
    )


if __name__ == "__main__":
    main()
