"""Generates Figure 2 (BW-deltaSync decision workflow) as PNG (600 dpi), PDF, SVG.

Equations and thresholds are exactly those of controller.py
(A = 0.4B + 0.3C + 0.3E, P = 0.6U + 0.4Q_norm, theta_A = theta_P = 0.5).
The caption is intentionally NOT embedded (add it as a Word caption).
Run:  python make_decision_flowchart.py
"""

import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, FancyArrowPatch, Polygon, FancyBboxPatch

plt.rcParams["font.family"] = ["Arial", "DejaVu Sans"]
plt.rcParams["mathtext.fontset"] = "custom"
plt.rcParams["mathtext.rm"] = "Arial"
plt.rcParams["mathtext.it"] = "Arial:italic"
plt.rcParams["mathtext.bf"] = "Arial:bold"
plt.rcParams["svg.fonttype"] = "none"
plt.rcParams["pdf.fonttype"] = 42

W, H = 7.2, 4.95
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figures")
os.makedirs(OUT, exist_ok=True)

BLUE = "#1F3A5F"
BW_BOX = "#E6EDF6"
GRAY = "#555555"
EXT_FILL = "#EFEFEF"
FS = 7.0

QEFF = r"$Q_{\mathrm{eff}}$"
QNORM = r"$Q_{\mathrm{norm}}$"


def build():
    YMIN = -0.55  # extra room below the original canvas; all other coordinates unchanged
    fig = plt.figure(figsize=(W, H - YMIN), dpi=150)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, W)
    ax.set_ylim(YMIN, H)
    ax.axis("off")

    def box(x0, y0, x1, y1, text="", fc="white", ec="black", lw=0.9,
            ls="-", fs=FS, weight="normal", z=3):
        ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fc=fc, ec=ec,
                               lw=lw, ls=ls, zorder=z))
        if text:
            ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, ha="center",
                    va="center", fontsize=fs, fontweight=weight,
                    zorder=z + 1, linespacing=1.2)

    def diamond(cx, cy, hw, hh, text, fs=FS):
        ax.add_patch(Polygon([(cx - hw, cy), (cx, cy + hh), (cx + hw, cy),
                              (cx, cy - hh)], closed=True, fc="white",
                             ec="black", lw=0.9, zorder=3))
        ax.text(cx, cy, text, ha="center", va="center", fontsize=fs, zorder=4)

    def line(xs, ys, lw=0.9, color="black"):
        ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="butt", zorder=2)

    def arrow(p0, p1, lw=0.9, color="black"):
        ax.add_patch(FancyArrowPatch(p0, p1, arrowstyle="-|>",
                                     mutation_scale=7, lw=lw, color=color,
                                     shrinkA=0, shrinkB=0, zorder=5))

    def label(x, y, t, ha="center", fs=6.5, style="italic", color="black"):
        ax.text(x, y, t, ha=ha, va="center", fontsize=fs, style=style,
                color=color, zorder=6)

    # ================= top row: preparation =================
    yb0, yb1 = 4.25, 4.75
    ym = (yb0 + yb1) / 2
    ax.add_patch(FancyBboxPatch((0.08 + 0.08, yb0 + 0.08), 0.7 - 0.16,
                                0.5 - 0.16, boxstyle="round,pad=0.08",
                                fc="white", ec="black", lw=1.2, zorder=3))
    ax.text(0.43, ym, "START", ha="center", va="center", fontsize=7,
            fontweight="bold", zorder=4)
    box(1.00, yb0, 2.10, yb1, "Local CRDT\nUpdate")
    box(2.32, yb0, 3.52, yb1, "Compute\nEffective Delta")
    box(3.74, yb0, 5.34, yb1, "Compute " + QEFF + " using\nreceiver knowledge $K$",
        ec=BLUE, lw=1.6)
    box(5.56, yb0, 7.10, yb1, "Normalize\nruntime signals")
    arrow((0.78, ym), (1.00, ym))
    arrow((2.10, ym), (2.32, ym))
    arrow((3.52, ym), (3.74, ym))
    arrow((5.34, ym), (5.56, ym))
    label(4.54, 4.12, "knowledge gate: $K$ is a precondition,\nnot a weighted term",
          fs=6.3, color=BLUE)

    # ================= scores =================
    box(5.30, 2.80, 7.12, 3.98)
    ax.text(6.21, 3.87, "Availability", ha="center", va="center", fontsize=6.6,
            fontweight="bold", zorder=4)
    ax.text(6.21, 3.74, r"$A = 0.4B + 0.3C + 0.3E$", ha="center", va="center",
            fontsize=7, zorder=4)
    ax.text(6.21, 3.60, "Pressure", ha="center", va="center", fontsize=6.6,
            fontweight="bold", zorder=4)
    ax.text(6.21, 3.47, r"$P = 0.6U + 0.4\,Q_{\mathrm{norm}}$", ha="center",
            va="center", fontsize=7, zorder=4)
    ax.text(5.36, 3.09,
            "B: normalized bandwidth\nC: connectivity quality\n"
            "E: energy availability\nU: update urgency\n"
            + QNORM + ": normalized effective delta size",
            ha="left", va="center", fontsize=6.0, linespacing=1.25, zorder=4)
    arrow((6.33, yb0), (6.33, 3.98))

    # ================= Q_eff = 0 ? =================
    diamond(4.35, 3.50, 0.65, 0.40, QEFF + " = 0 ?")
    arrow((5.30, 3.50), (5.00, 3.50))
    box(2.55, 3.32, 3.40, 3.68, "NOOP", fc=BW_BOX, ec=BLUE, weight="bold")
    arrow((3.70, 3.50), (3.40, 3.50))
    label(3.55, 3.60, "Yes")
    label(4.47, 2.90, "No", ha="left")

    # ================= A, P decisions =================
    diamond(4.35, 2.35, 0.65, 0.35, r"$A \geq 0.5$ ?")
    arrow((4.35, 3.10), (4.35, 2.70))
    diamond(6.15, 2.35, 0.62, 0.35, r"$P \geq 0.5$ ?")
    diamond(2.55, 2.35, 0.62, 0.35, r"$P \geq 0.5$ ?")
    arrow((5.00, 2.35), (5.53, 2.35))
    label(5.26, 2.47, "Yes")
    arrow((3.70, 2.35), (3.17, 2.35))
    label(3.43, 2.47, "No")
    label(0.10, 2.35, "base decision\nfunction", ha="left", color=BLUE, fs=6.5)

    # action boxes
    ay0, ay1 = 1.30, 1.60
    # SEND / AGGREGATE swapped in position (semantics unchanged) so the two
    # buffered actions (DEFER, AGGREGATE) sit side by side and route to the
    # T_max check without crossing the transmitting actions.
    acts = [("COMPRESS", 2.05), ("DEFER", 3.05), ("AGGREGATE", 5.65),
            ("SEND", 6.65)]
    for t, cx in acts:
        box(cx - 0.475, ay0, cx + 0.475, ay1, t, fc=BW_BOX, ec=BLUE,
            weight="bold")
    # P2 -> COMPRESS (yes) / DEFER (no)
    line([2.55, 2.55], [2.00, 1.85])
    line([2.05, 3.05], [1.85, 1.85])
    arrow((2.05, 1.85), (2.05, ay1))
    arrow((3.05, 1.85), (3.05, ay1))
    label(1.93, 1.93, "Yes", ha="right")
    label(3.17, 1.93, "No", ha="left")
    # P1 -> SEND (yes) / AGGREGATE (no)
    line([6.15, 6.15], [2.00, 1.85])
    line([5.65, 6.65], [1.85, 1.85])
    arrow((5.65, 1.85), (5.65, ay1))
    arrow((6.65, 1.85), (6.65, ay1))
    label(5.53, 1.93, "No", ha="right")
    label(6.77, 1.93, "Yes", ha="left")

    # ================= overrides side box =================
    box(0.08, 2.80, 2.40, 3.98, fc="#F7F7F7", ec=GRAY, lw=0.8)
    ax.text(0.15, 3.87, "Practical override conditions", ha="left", va="center",
            fontsize=6.6, fontweight="bold", zorder=4)
    ax.text(0.15, 3.32,
            "• Very high backlog: avoid indefinite\n   aggregation\n"
            "• Very high urgency: prioritize synchronization\n   when network conditions permit\n"
            "• Very low energy: avoid expensive\n   transmission when possible\n"
            "• $T_{\\mathrm{max}}$ (extension): prevents\n   indefinite staleness",
            ha="left", va="center", fontsize=6.2, linespacing=1.3, zorder=4)

    # ================= after the selected action =================
    # AGGREGATE / DEFER -> T_max check (extension); SEND / COMPRESS transmit
    # directly and are NOT subject to the T_max check.
    line([3.05, 3.05], [ay0, 1.15])
    line([5.65, 5.65], [ay0, 1.15])
    line([3.05, 5.65], [1.15, 1.15])
    arrow((4.35, 1.15), (4.35, 0.95))

    ax.add_patch(Polygon([(3.67, 0.57), (4.35, 0.95), (5.03, 0.57),
                          (4.35, 0.19)], closed=True, fc=EXT_FILL, ec=GRAY,
                         ls=(0, (3, 2)), lw=1.1, zorder=3))
    ax.text(4.35, 0.57, "$T_{\\mathrm{max}}$\nreached?", ha="center",
            va="center", fontsize=6.8, linespacing=1.15, zorder=4)
    label(0.10, 0.57,
          "staleness extension\n(not part of the base\ndecision function)",
          ha="left", fs=6.2, color=GRAY)

    box(2.45, 0.37, 3.35, 0.77, "Continue\nbuffering")
    arrow((3.67, 0.57), (3.35, 0.57))
    label(3.51, 0.67, "No")
    box(5.35, 0.37, 6.35, 0.77, "Force\nsynchronization")
    arrow((5.03, 0.57), (5.35, 0.57))
    label(5.19, 0.67, "Yes")

    # COMPRESS, SEND and forced synchronization -> remote merge
    line([2.05, 2.05], [ay0, 0.03])
    line([6.65, 6.65], [ay0, 0.03])
    line([5.85, 5.85], [0.37, 0.03])
    line([2.05, 6.65], [0.03, 0.03])
    arrow((4.35, 0.03), (4.35, -0.13))
    box(3.40, -0.47, 5.30, -0.13, "Remote CRDT Join / Merge")
    box(5.65, -0.47, 7.12, -0.13, "Replica Convergence", lw=1.5, weight="bold")
    arrow((5.30, -0.30), (5.65, -0.30))

    return fig


if __name__ == "__main__":
    fig = build()
    for ext in ("png", "pdf", "svg"):
        kw = {"dpi": 600} if ext == "png" else {}
        fig.savefig(os.path.join(OUT, f"fig2_bwdeltasync_decision_flow.{ext}"),
                    facecolor="white", **kw)
    plt.close(fig)
    print("Wrote figures to", OUT)
