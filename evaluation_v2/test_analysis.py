"""Tests of the analysis rules on made-up numbers.

Run:  python test_analysis.py
"""
import math
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "analysis"))

import numpy as np               # noqa: E402

import verdicts as V             # noqa: E402

FAILED = []


def check(label, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        FAILED.append(label)


lo, hi = V.interval([0.3] * 200)
check("constant differences give a zero-width interval", abs(lo - 0.3) < 1e-12 and abs(hi - 0.3) < 1e-12)
d = np.random.default_rng(1).normal(0.05, 0.02, 200)
lo, hi = V.interval(d)
expected = 2.865 * d.std(ddof=1) / math.sqrt(200)          # z for 1 - 0.05/24
check("width close to the normal approximation", abs((hi - lo) / 2 / expected - 1) < 0.07
      and abs((lo + hi) / 2 - d.mean()) < 0.001)
check("interval is deterministic", V.interval(d) == (lo, hi))

check("DR30 verdicts", [V.verdict("dr30", *i) for i in
      ((0.03, 0.05), (-0.05, -0.03), (-0.01, 0.01), (0.01, 0.03), (-0.03, 0.03))]
      == ["better", "worse", "equivalent", "inconclusive", "inconclusive"])
r = math.log
check("cost verdicts (lower is better)", [V.verdict("byte_cost", r(a), r(b)) for a, b in
      ((0.8, 0.9), (1.1, 1.2), (0.99, 1.01), (0.97, 0.99), (0.5, 1.5))]
      == ["better", "worse", "equivalent", "inconclusive", "inconclusive"])
check("success needs a better cost and DR30 not worse",
      V.succeeds("better", -0.019) and not V.succeeds("better", -0.021)
      and not V.succeeds("equivalent", 0.1))
check("claim mapping", [V.claim(*x).split(";")[0] for x in
      ((True, True, False, False), (True, False, False, True), (False, False, False, True),
       (False, False, False, False))]
      == ["scheduling improves it", "depends on compression policy (P1 only)",
          "whole method wins", "no benefit claim"])
check("P3 failing means no adaptivity claim", V.claim(True, True, False, True).endswith("no adaptivity claim"))
print("TESTS PASSED" if not FAILED else f"TESTS FAILED: {len(FAILED)}")
sys.exit(1 if FAILED else 0)
