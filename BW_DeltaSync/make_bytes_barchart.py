"""Generates Figure 3: total bytes transferred, Basic-Delta-Compressed vs
BW-deltaSync + T_max, across the five scenarios.

Values are the exact totals from results/summary_metrics.csv; the chart
only rescales the axis to millions of bytes (value / 1e6) and does not
alter, average, or normalize anything. The caption is intentionally NOT
embedded (add it as a Word caption).
Run:  python make_bytes_barchart.py
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FormatStrFormatter

plt.rcParams["font.family"] = ["Arial", "DejaVu Sans"]
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["pdf.fonttype"] = 42

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(OUT, exist_ok=True)

SCENARIOS = ["Stable", "Degrading", "Low Battery", "Bursty Urgent",
             "Intermittent"]
BASIC_DELTA_COMPRESSED = [9478306.4, 10032452.1, 9467288.8, 5504633.5,
                          19242996.3]
BW_DELTASYNC_TMAX = [9431525.8, 7248376.3, 6294585.0, 4297616.3,
                     20164622.8]

BLUE = "#1F3A5F"
LIGHT = "#B9C0C8"


def build():
    fig, ax = plt.subplots(figsize=(7.2, 3.8), dpi=150)
    n = len(SCENARIOS)
    w = 0.36
    xs = list(range(n))
    a = [v / 1e6 for v in BASIC_DELTA_COMPRESSED]
    b = [v / 1e6 for v in BW_DELTASYNC_TMAX]

    bars_a = ax.bar([x - w / 2 for x in xs], a, w, label="Basic-Delta-Compressed",
                    color=LIGHT, edgecolor="black", linewidth=0.8, zorder=3)
    bars_b = ax.bar([x + w / 2 for x in xs], b, w, label="BW-δSync + T$_{\\mathrm{max}}$",
                    color=BLUE, edgecolor="black", linewidth=0.8, zorder=3)

    for bars in (bars_a, bars_b):
        for r in bars:
            ax.text(r.get_x() + r.get_width() / 2, r.get_height() + 0.25,
                    f"{r.get_height():.2f}", ha="center", va="bottom",
                    fontsize=7, zorder=4)

    ax.set_xticks(xs)
    ax.set_xticklabels(SCENARIOS, fontsize=8.5)
    ax.set_xlabel("Experimental Scenario", fontsize=9, labelpad=6)
    ax.set_ylabel("Total Bytes Transferred (millions of bytes)", fontsize=9,
                  labelpad=6)
    ax.set_ylim(0, 22.5)
    ax.set_yticks([0, 5, 10, 15, 20])
    ax.yaxis.set_major_formatter(FormatStrFormatter("%d"))
    ax.tick_params(axis="y", labelsize=8.5)
    ax.yaxis.grid(True, color="#D9D9D9", linewidth=0.6, zorder=0)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.legend(loc="upper left", fontsize=8.5, frameon=False)
    fig.tight_layout()
    return fig


if __name__ == "__main__":
    fig = build()
    for ext in ("png", "pdf", "svg"):
        kw = {"dpi": 600} if ext == "png" else {}
        fig.savefig(os.path.join(OUT, f"fig3_total_bytes_comparison.{ext}"),
                    facecolor="white", **kw)
    plt.close(fig)
    print("Wrote figures to", OUT)
