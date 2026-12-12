"""Render the README comparison from the published evaluations. Requires Matplotlib."""

import argparse
import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
NAMES = {
    "exhaustive": "Hash accumulator",
    "dense": "Dense accumulator",
    "wand": "WAND",
    "block_max": "Sequential blocks",
    "best_first": "Best-first blocks",
}


def draw(output):
    with (ROOT / "results/summary.csv").open() as stream:
        rows = [r for r in csv.DictReader(stream) if r["k"] == "10"]
    timings = json.loads((ROOT / "results/latency.json").read_text())
    rows.sort(key=lambda row: list(NAMES).index(row["method"]))
    names = [NAMES[r["method"]] for r in rows]
    colours = ["#83a299", "#c2de77", "#83a299", "#83a299", "#eccf8a"]
    fg, bg = "#f6f9ef", "#132e30"
    with plt.rc_context(
        {"font.family": "DejaVu Sans", "text.color": fg, "axes.labelcolor": fg}
    ):
        fig, axes = plt.subplots(1, 2, figsize=(12.2, 4.4), facecolor=bg)
        fig.subplots_adjust(left=0.17, right=0.955, top=0.68, bottom=0.16, wspace=0.32)
        fig.text(0.04, 0.87, "Exact ranked retrieval", fontsize=25, fontweight="bold")
        fig.text(
            0.04,
            0.78,
            "SciFact   /   300 queries   /   5,183 papers   /   top 10",
            color="#c2de77",
            fontsize=11,
        )
        for idx, (ax, title, values, divisor, fmt) in enumerate(
            [
                (
                    axes[0],
                    "Posting scores added",
                    [int(r["posting_scores_added"]) for r in rows],
                    1e6,
                    "{:.2f}M",
                ),
                (
                    axes[1],
                    "Median latency · µs",
                    [timings["methods"][r["method"]]["median_us"] for r in rows],
                    1,
                    "{:.1f}",
                ),
            ]
        ):
            ax.set_facecolor(bg)
            ax.barh(names, values, color=colours, height=0.5)
            ax.invert_yaxis()
            ax.set_title(
                title, loc="left", color=fg, fontweight="bold", fontsize=12, pad=11
            )
            ax.set_xlim(0, max(values) * 1.24)
            ax.xaxis.set_major_formatter(
                FuncFormatter(lambda v, pos, d=divisor: f"{v / d:g}")
            )
            ax.spines[:].set_visible(False)
            ax.tick_params(axis="both", colors="#d1ddd4", length=0, labelsize=9)
            ax.tick_params(axis="y", labelleft=idx == 0)
            ax.grid(axis="x", alpha=0.15)
            ax.set_axisbelow(True)
            for j, v in enumerate(values):
                ax.text(
                    v + max(values) * 0.018,
                    j,
                    fmt.format(v / divisor),
                    va="center",
                    fontsize=9,
                )
        fig.text(
            0.04,
            0.04,
            f"Posting counts cover the benchmark. Timing reports per-query medians across 12 warm runs on {timings['cpu']}.",
            fontsize=9,
            color="#ccdbd2",
        )
        fig.savefig(output, dpi=140)
        plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "docs/tradeoff.png")
    draw(parser.parse_args().output)
