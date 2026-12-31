"""Generates Figure 1 (BW-deltaSync architecture) as PNG (600 dpi), PDF, SVG.

Only components named in the figure specification are drawn. The figure
caption is intentionally NOT embedded (add it as a Word caption).
Run:  python make_architecture_figure.py
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch

plt.rcParams["font.family"] = ["Arial", "DejaVu Sans"]
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["pdf.fonttype"] = 42

W, H = 7.2, 4.7
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(OUT, exist_ok=True)

BLUE = "#1F3A5F"
BW_BAND = "#F4F7FB"
BW_BOX = "#E6EDF6"
BW_CTRL = "#C9D8EC"
GRAY = "#555555"
FS = 7.0


def build():
    fig = plt.figure(figsize=(W, H), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(0, H)
    ax.axis("off")

    def box(x0, y0, x1, y1, text="", fc="white", ec="black", lw=0.9,
            ls="-", fs=FS, weight="normal", z=3):
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec,
                               lw=lw, ls=ls, zorder=z))
        if text:
            ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center",
                    va="center", fontsize=fs, fontweight=weight, zorder=z + 1,
                    linespacing=1.15)

    def line(xs, ys, lw=0.9, color="black"):
        ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="butt", zorder=2)

    def arrow(p0, p1, lw=0.9, color="black"):
        ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>",
                                     mutation_scale=7, lw=lw, color=color,
                                     shrinkA=0, shrinkB=0, zorder=5))

    # ---------------- layer bands ----------------
    box(0.05, 1.95, 7.15, 4.65, fc=BW_BAND, ec=BLUE, lw=1.0, ls=(0, (4, 2)), z=0)
    ax.text(0.15, 4.5, "BW-δSync Adaptive Synchronization Layer", ha="left",
            va="center", fontsize=7.5, fontweight="bold", color=BLUE)
    box(0.05, 0.05, 7.15, 1.85, fc="white", ec=GRAY, lw=1.0, ls=(0, (4, 2)), z=0)
    ax.text(7.05, 1.70, "Delta-CRDT Layer", ha="right", va="center",
            fontsize=7.5, fontweight="bold", color=GRAY)

    # ---------------- runtime inputs (unchanged) ----------------
    inputs = ["Available\nBandwidth", "Connectivity\nQuality",
              "Battery / Energy\nAvailability", "Delta Size",
              "Update\nUrgency", "Receiver Knowledge /\nCausal Knowledge"]
    bw, gap = 1.08, 0.06
    x0 = (W - (6 * bw + 5 * gap)) / 2
    centers = []
    for i, t in enumerate(inputs):
        xa = x0 + i * (bw + gap)
        box(xa, 3.78, xa + bw, 4.26, t, fc="white", ec=BLUE, fs=6.8)
        centers.append(xa + bw / 2)
        line([centers[-1]] * 2, [3.78, 3.62], color=BLUE)
    line([centers[0], centers[-1]], [3.62, 3.62], color=BLUE)
    arrow((3.6, 3.62), (3.6, 3.30), color=BLUE)
    ax.text(3.68, 3.46, "runtime inputs", ha="left", va="center",
            fontsize=7, style="italic", color=BLUE)

    # ---------------- controller ----------------
    box(2.5, 2.80, 4.7, 3.30, "BW-δSync Decision Controller", fc=BW_CTRL,
        ec=BLUE, lw=1.3, fs=7.5, weight="bold")

    # ---------------- actions (unchanged) ----------------
    actions = ["SEND", "AGGREGATE", "COMPRESS", "DEFER"]
    aw, ag = 0.95, 0.12
    ax0 = 3.6 - (4 * aw + 3 * ag) / 2
    acenters = []
    line([3.6, 3.6], [2.80, 2.68], color=BLUE)
    for i, t in enumerate(actions):
        xa = ax0 + i * (aw + ag)
        box(xa, 2.20, xa + aw, 2.52, t, fc=BW_BOX, ec=BLUE, fs=7, weight="bold")
        acenters.append(xa + aw / 2)
    line([acenters[0], acenters[-1]], [2.68, 2.68], color=BLUE)
    for c in acenters:
        arrow((c, 2.68), (c, 2.52), color=BLUE)

    # ---------------- Replica A (local) ----------------
    box(0.15, 0.15, 2.80, 1.55, fc="white", ec="black", lw=1.0, z=1)
    ax.text(1.475, 1.40, "Mobile Replica A (local)", ha="center", va="center",
            fontsize=7, fontweight="bold")
    box(0.25, 0.70, 1.30, 1.15, "Delta\nGeneration")
    box(1.65, 0.70, 2.70, 1.15, "Local Delta-\nCRDT State")
    # local update -> (a) Local Delta-CRDT State, (b) Delta Generation
    ax.text(1.475, 0.27, "local update", ha="center", va="center",
            fontsize=7, style="italic")
    line([1.475, 1.475], [0.36, 0.50])
    line([0.775, 2.175], [0.50, 0.50])
    arrow((0.775, 0.50), (0.775, 0.70))
    arrow((2.175, 0.50), (2.175, 0.70))

    # Delta Generation -> controller (data)
    line([0.5, 0.5], [1.15, 3.05])
    arrow((0.5, 3.05), (2.5, 3.05))
    ax.text(0.58, 3.16, "delta", ha="left", va="center", fontsize=7,
            style="italic")

    # ---------------- Replica B (remote) ----------------
    box(3.30, 0.15, 5.90, 1.55, fc="white", ec="black", lw=1.0, z=1)
    ax.text(4.60, 1.40, "Mobile Replica B (remote)", ha="center", va="center",
            fontsize=7, fontweight="bold")
    box(3.40, 0.70, 4.50, 1.15, "CRDT Join / Merge")
    box(4.75, 0.70, 5.80, 1.15, "Local Delta-\nCRDT State")
    arrow((4.50, 0.925), (4.75, 0.925))

    # selected action -> remote replica (data: the delta)
    line([acenters[0], acenters[-1]], [2.08, 2.08])
    for c in acenters:
        line([c, c], [2.20, 2.08])
    line([3.6, 3.6], [2.08, 1.25])
    arrow((3.6, 1.25), (3.6, 1.15))
    ax.text(3.70, 1.76, "Transmit / Schedule Delta", ha="left", va="center",
            fontsize=7, style="italic")

    # ---------------- final stage ----------------
    box(6.15, 0.70, 7.00, 1.15, "Replica\nConvergence", lw=1.5, weight="bold")
    arrow((5.80, 0.925), (6.15, 0.925))

    return fig


if __name__ == "__main__":
    fig = build()
    for ext in ("png", "pdf", "svg"):
        kw = {"dpi": 600} if ext == "png" else {}
        fig.savefig(os.path.join(OUT, f"fig1_bwdeltasync_architecture.{ext}"),
                    facecolor="white", **kw)
    plt.close(fig)
    print("Wrote figures to", OUT)
