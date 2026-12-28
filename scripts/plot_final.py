"""Draw the frozen test results and per-conversation errors from the saved scores."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import font_manager
from matplotlib import pyplot as plt
from matplotlib.patches import Patch, Rectangle
from matplotlib.ticker import PercentFormatter

REPORTS = Path("reports")
ZH = any(f.name.startswith("Noto Sans CJK") for f in font_manager.fontManager.ttflist)
INK = "#192e50"
COLORS = ["#8295b2", "#3566d9", "#008577"]
STAGES = ["single", "before_check", "final"]
NAMES = (
    ["单轮基线", "多轮核对前", "多轮核对后"]
    if ZH
    else ["Single", "Before check", "Final"]
)


def comparison(data, recall):
    fig, (left, right) = plt.subplots(
        1, 2, figsize=(12, 4.6), gridspec_kw={"width_ratios": [1.48, 1]}
    )
    fig.subplots_adjust(left=0.06, bottom=0.14, right=0.965, top=0.76, wspace=0.24)
    groups = ["单轮", "多轮", "边界与条件", "缺证与范围"]
    labels = (
        ["单轮事实", "连续对话", "边界与条件", "缺证与范围"]
        if ZH
        else ["Single", "Dialogue", "Conditions", "Missing"]
    )
    for i, key in enumerate(STAGES):
        counts = [data["stages"][key][g] for g in groups]
        bars = left.bar(
            [j + (i - 1) * 0.254 for j in range(4)],
            [r["strict"] / r["n"] for r in counts],
            width=0.222,
            color=COLORS[i],
            label=NAMES[i],
        )
        left.bar_label(bars, [str(r["strict"]) for r in counts], padding=4, fontsize=10)
    left.set_xticks(
        range(4),
        [f"{s} ({data['stages']['final'][g]['n']})" for s, g in zip(labels, groups)],
    )
    for i, arm in [(0, "single"), (2, "dialogue")]:
        values = [n / recall["n"] for n in recall["hits_at_k"][arm]]
        right.plot(range(1, 6), values, marker="o", lw=2.5, color=COLORS[i])
        for x in [1, 5]:
            right.text(
                x,
                values[x - 1] + 0.05,
                f"{values[x - 1]:.2%}",
                color=COLORS[i],
                ha="center",
                fontsize=10,
            )
    right.set_xticks(range(1, 6), [f"Top {n}" for n in range(1, 6)])
    right.set_xlim(0.55, 5.45)
    for ax in [left, right]:
        ax.set_ylim(0, 1.15)
        ax.set_yticks([0, 0.25, 0.5, 0.75, 1])
        ax.yaxis.set_major_formatter(PercentFormatter(1, 0))
        ax.spines[:].set_visible(False)
        ax.tick_params(length=0, pad=6)
        ax.grid(axis="y", color="#dfe7f1")
        ax.set_axisbelow(True)
    left.set_title(
        "各类问题的严格通过率" if ZH else "Strict accuracy", loc="left", pad=35
    )
    right.set_title("目标记录召回率" if ZH else "Retrieval recall", loc="left", pad=35)
    left.legend(
        loc="lower left", bbox_to_anchor=(-0.02, 1), ncol=3, frameon=False, fontsize=10
    )
    right.legend(
        ["单轮基线", "多轮检索"] if ZH else ["Single", "Dialogue"],
        loc="lower left",
        bbox_to_anchor=(-0.02, 1),
        ncol=2,
        frameon=False,
        fontsize=10,
    )
    fig.savefig(REPORTS / "final-results.png", dpi=155)
    plt.close(fig)


def sessions(data):
    series = list(data["sessions"].values())
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.9))
    fig.subplots_adjust(left=0.06, right=0.98, top=0.76, bottom=0.105, wspace=0.24)
    for i, ax in enumerate(axes):
        totals = data["complete_sessions"][STAGES[i]]
        ax.set_title(f"{NAMES[i]}    {totals}/{len(series)}", pad=15)
        ax.set_xlim(0, 4)
        ax.set_ylim(len(series), 0)
        ax.set_xticks(
            [0.5, 1.5, 2.5, 3.5],
            ["查版本", "问下限", "换浏览器", "换特性"]
            if ZH
            else ["Check", "Min.", "Browser", "Feature"],
        )
        ax.set_yticks(
            [j + 0.5 for j in range(len(series))],
            [f"{j + 1:02}" for j in range(len(series))],
        )
        ax.tick_params(length=0, labelsize=10, pad=6)
        ax.spines[:].set_visible(False)
        for j, turns in enumerate(series):
            for k, turn in enumerate(turns):
                ok = turn[i]
                ax.add_patch(
                    Rectangle(
                        (k + 0.025, j + 0.055),
                        0.95,
                        0.89,
                        color="#d2f1ea" if ok else "#ffdfcf",
                        lw=0,
                    )
                )
                ax.text(
                    k + 0.5,
                    j + 0.5,
                    "+" if ok else "×",
                    ha="center",
                    va="center",
                    color="#006e61" if ok else "#a53c15",
                    fontsize=13,
                )
    fig.legend(
        handles=[
            Patch(color="#d2f1ea", label="通过" if ZH else "Pass"),
            Patch(color="#ffdfcf", label="未通过" if ZH else "Fail"),
        ],
        loc="upper center",
        ncol=2,
        frameon=False,
    )
    fig.savefig(REPORTS / "final-sessions.png", dpi=155)
    plt.close(fig)


def main():
    if ZH:
        plt.rcParams["font.sans-serif"] = [
            "Noto Sans CJK SC",
            "Noto Sans CJK JP",
            "DejaVu Sans",
        ]
    plt.rcParams.update(
        {
            "text.color": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "axes.titlesize": 14,
            "axes.titleweight": "bold",
        }
    )
    data = json.loads((REPORTS / "final-analysis.json").read_text())
    comparison(data, json.loads((REPORTS / "test-recall.json").read_text()))
    sessions(data)


if __name__ == "__main__":
    main()
