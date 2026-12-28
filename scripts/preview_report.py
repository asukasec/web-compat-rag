"""Build a portable reading copy with embedded figures and an optional replay."""

import base64
import re
from html import escape
from pathlib import Path

from markdown_it import MarkdownIt

REPORTS = Path("reports")
OUTPUT = Path("scratch/final/course-report.html")


def embed(match):
    src = REPORTS / match[1]
    if src.suffix == ".png":
        image = base64.b64encode(src.read_bytes()).decode()
        return f'src="data:image/png;base64,{image}"'
    return match[0]


def main():
    md = next(REPORTS.glob("SX2624008-*-01-NLP.md")).read_text()
    html = MarkdownIt("commonmark", {"html": False}).enable("table").render(md)
    html = re.sub(r'src="([^"]+)"', embed, html)
    html = html.replace(
        '<a href="demo.html">下载三轮实测回放</a>后可用浏览器离线查看回答和记录路径。',
        '<button onclick="showDemo()">查看三轮实测回放 ↗</button>　',
    )
    html = re.sub(r'href="(?!https://)', 'href="../../reports/', html)
    html = html.replace("<table>", '<div class="table"><table>').replace(
        "</table>", "</table></div>"
    )
    title, intro = html.split("<h2>", 1)
    headings = []

    def section(match):
        anchor = f"section-{len(headings)}"
        headings.append(f'<a href="#{anchor}">{match[1]}</a>')
        return f'<h2 id="{anchor}">{match[1]}</h2>'

    content = re.sub(r"<h2>(.+?)</h2>", section, "<h2>" + intro)
    template = (Path("web") / "report.html").read_text()
    template = template.replace("{{title}}", title).replace(
        "{{nav}}", "".join(headings)
    )
    replay = escape((REPORTS / "demo.html").read_text(), quote=True)
    OUTPUT.parent.mkdir(exist_ok=True, parents=True)
    OUTPUT.write_text(
        template.replace("{{content}}", content).replace("{{demo}}", replay)
    )
    print(OUTPUT)


if __name__ == "__main__":
    main()
