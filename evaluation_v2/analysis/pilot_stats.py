"""Sample-size rule of PROTOCOL.md section 6. Needs scipy==1.17.1."""
import math

from scipy.stats import chi2, t as student_t

ALPHA = 0.05 / 12
SIZES = (50, 100, 200)
PILOT_N = 10
TARGET = {"dr30": 0.01, "byte_cost": math.log(1.02) / 2, "energy_per_mb": math.log(1.02) / 2}


def upper_sd(s, n0=PILOT_N):
    """80% upper confidence bound on a standard deviation estimated from n0 values."""
    return s * math.sqrt((n0 - 1) / chi2.ppf(0.20, n0 - 1))


def half_width(s, n):
    return student_t.ppf(1 - ALPHA / 2, n - 1) * upper_sd(s) / math.sqrt(n)


def smallest_n(s, target):
    """Smallest allowed n meeting the target, or None if even the largest misses."""
    return next((n for n in SIZES if half_width(s, n) <= target), None)


def study_n(cell_ns):
    """One n for all cells; the cap is used when any cell cannot be met."""
    return SIZES[-1] if None in cell_ns else max(cell_ns)


def paired_difference(metric, a, b):
    """A - B for DR30, ln A - ln B for costs; None if either is undefined."""
    if a is None or b is None:
        return None
    return a - b if metric == "dr30" else math.log(a) - math.log(b)
