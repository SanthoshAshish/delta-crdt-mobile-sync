"""Intervals, verdicts and claim rules of PROTOCOL.md sections 6 and 7."""
import math

import numpy as np

ALPHA = 0.05 / 12
RESAMPLES = 100_000
BOOT_SEED = 20261231
MARGINS = {"dr30": (-0.02, 0.02),
           "byte_cost": (math.log(0.98), math.log(1.02)),
           "energy_per_mb": (math.log(0.98), math.log(1.02))}


def interval(d):
    """Paired percentile bootstrap interval for the mean of the paired differences."""
    d = np.asarray(d, dtype=float)
    rng = np.random.default_rng(BOOT_SEED)
    means = np.concatenate([
        d[rng.integers(0, len(d), (RESAMPLES // 100, len(d)))].mean(axis=1) for _ in range(100)])
    lo, hi = np.quantile(means, [ALPHA / 2, 1 - ALPHA / 2])
    return float(lo), float(hi)


def verdict(metric, lo, hi):
    """Higher is better for DR30; lower is better for the two costs."""
    low, high = MARGINS[metric]
    if low <= lo and hi <= high:
        return "equivalent"
    if lo > high:
        return "better" if metric == "dr30" else "worse"
    if hi < low:
        return "worse" if metric == "dr30" else "better"
    return "inconclusive"


def succeeds(cost_verdict, dr30_lo):
    """A comparison succeeds for a cost: cost better and DR30 not worse."""
    return cost_verdict == "better" and dr30_lo > MARGINS["dr30"][0]


def claim(p1, p2, p3, m1):
    """Claims for one cost in one scenario, from which comparisons succeed."""
    out = []
    if p1 and p2:
        out.append("scheduling improves it")
    elif p1 or p2:
        out.append("depends on compression policy (" + ("P1" if p1 else "P2") + " only)")
    elif m1:
        out.append("whole method wins; not shown to be scheduling")
    else:
        out.append("no benefit claim")
    out.append("adaptivity: needs fixed-period curve" if p3 else "no adaptivity claim")
    return "; ".join(out)
