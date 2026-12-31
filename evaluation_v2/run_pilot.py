"""Ten-seed pilot (PROTOCOL.md section 6): prints spreads and the required seed count only.

Run:  python run_pilot.py      Writes to output/pilot/.
"""
import csv
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
from dataclasses import replace

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "pilot")
sys.path.insert(0, os.path.join(HERE, "src"))
sys.path.insert(0, os.path.join(HERE, "analysis"))

import compression as Z          # noqa: E402
import experiments as E          # noqa: E402
import lifecycle_sim as L        # noqa: E402
import pilot_stats as P          # noqa: E402
import simulator as S            # noqa: E402

PILOT_SEEDS = range(900, 910)
COMPARISONS = {"P1": ("bw-N", "imm-N"), "P2": ("bw-E", "imm-E"),
               "P3": ("bw-E", "fix-E"), "M1": ("bw-orig", "imm-E")}
FAILED = []


def check(label, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        FAILED.append(label)


def frozen():
    return subprocess.run([sys.executable, "-B", os.path.join(HERE, "freeze.py")],
                          capture_output=True).returncode == 0


def test_statistics():
    """Synthetic numbers only; expected values from the approved plan."""
    check("upper-bound factor is about 1.29", abs(P.upper_sd(1.0) - 1.2934) < 5e-4)
    for n, dr, cost in ((50, 0.018, 0.018), (100, 0.026, 0.026), (200, 0.038, 0.037)):
        ok = all(P.half_width(s - 0.0006, n) <= tgt < P.half_width(s + 0.0006, n)
                 for s, tgt in ((dr, P.TARGET["dr30"]), (cost, P.TARGET["byte_cost"])))
        check(f"n={n}: largest passing s matches the plan table ({dr}, {cost})", ok)
    check("choice of n: small, medium, large and impossible spreads",
          [P.smallest_n(s, 0.01) for s in (0.001, 0.022, 0.03, 0.1)] == [50, 100, 200, None])
    check("one n for all cells, capped at 200",
          P.study_n([50, 100]) == 100 and P.study_n([50, None]) == 200)
    check("paired differences: absolute for DR30, log ratio for costs",
          abs(P.paired_difference("dr30", 0.7, 0.5) - 0.2) < 1e-12
          and abs(P.paired_difference("byte_cost", 2.0, 1.0) - math.log(2)) < 1e-12
          and P.paired_difference("byte_cost", None, 1.0) is None)


def main():
    check("protocol and model code match the frozen fingerprints", frozen())
    test_statistics()
    if FAILED:
        return 1

    configs = Z.core_configurations()
    names = sorted({c for pair in COMPARISONS.values() for c in pair})
    check("the pilot uses exactly the six configurations of the protocol",
          names == ["bw-E", "bw-N", "bw-orig", "fix-E", "imm-E", "imm-N"])

    cells, identities, runs = [], True, 0
    for scenario in E.SCENARIOS:
        results = {name: [] for name in names}
        for seed in PILOT_SEEDS:
            trace = S.generate_trace(replace(scenario, seed=seed))
            for name in names:
                r, _ = L.run(trace, configs[name](), knowledge="ack")
                runs += 1
                identities &= (
                    r["dropped_pairs"] + r["delivered_pairs"] + r["pending_pairs"]
                    == r["offered_pairs"]
                    and abs(5 * r["transmissions"] + 0.0008 * r["total_bytes"]
                            + 2 * r["compressed"] - r["total_energy"]) < 1e-6)
                results[name].append(r)
        for comparison, (a, b) in COMPARISONS.items():
            for metric, target in P.TARGET.items():
                d = [P.paired_difference(metric, x[metric], y[metric])
                     for x, y in zip(results[a], results[b])]
                defined = [v for v in d if v is not None]
                sd = statistics.stdev(defined) if len(defined) > 1 else None
                need = P.smallest_n(sd, target) if len(defined) == len(d) else None
                cells.append(dict(
                    scenario=scenario.name, comparison=comparison, metric=metric,
                    undefined=len(d) - len(defined), sd=sd,
                    half_width_at_200=None if sd is None else P.half_width(sd, 200),
                    target=target, smallest_n=need))

    check(f"update and energy identities in all {runs} runs", identities and runs == 300)
    check("60 cells", len(cells) == 60)
    n = P.study_n([c["smallest_n"] for c in cells])

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "pilot_spread.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(cells[0]))
        w.writeheader()
        w.writerows(cells)

    print(f"\n{'scenario':23s}{'cmp':5s}" + "".join(f"{m:>16s}" for m in P.TARGET)
          + "   (standard deviation of paired differences; * = misses target even at 200)")
    for scenario in E.SCENARIOS:
        for comparison in COMPARISONS:
            row = [c for c in cells if c["scenario"] == scenario.name
                   and c["comparison"] == comparison]
            print(f"{scenario.name:23s}{comparison:5s}" + "".join(
                f"{c['sd']:15.4f}{'*' if c['smallest_n'] is None else ' '}" for c in row))
    missed = [c for c in cells if c["smallest_n"] is None]
    print(f"\ncells by smallest passing n: "
          + ", ".join(f"{k}: {sum(c['smallest_n'] == k for c in cells)}" for k in P.SIZES)
          + f", not met at 200: {len(missed)}")
    print(f"cells with undefined values: {sum(c['undefined'] > 0 for c in cells)}")
    print(f"required number of main seeds: n = {n}\n")

    check("protocol and model code still frozen", frozen())
    return 1 if FAILED else 0


if __name__ == "__main__":
    code = main()
    print("GATE PASSED" if code == 0 else f"GATE FAILED: {len(FAILED)} check(s)")
    sys.exit(code)
