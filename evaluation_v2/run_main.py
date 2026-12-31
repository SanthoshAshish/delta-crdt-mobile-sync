"""Main experiment and analysis (PROTOCOL.md sections 4-7): 12,000 runs.

Run:  python run_main.py       Writes to output/main/; compare with results/.
"""
import csv
import hashlib
import json
import math
import os
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "output", "main")
sys.path.insert(0, os.path.join(HERE, "src"))
sys.path.insert(0, os.path.join(HERE, "analysis"))

import numpy as np               # noqa: E402

import compression as Z          # noqa: E402
import experiments as E          # noqa: E402
import lifecycle_sim as L        # noqa: E402
import pilot_stats as P          # noqa: E402
import simulator as S            # noqa: E402
import verdicts as V             # noqa: E402

SEEDS = range(1000, 1200)
CONFIGS = list(Z.core_configurations())
SCENARIOS = {c.name: c for c in E.SCENARIOS}
COMPARISONS = {"P1": ("bw-N", "imm-N"), "P2": ("bw-E", "imm-E"),
               "P3": ("bw-E", "fix-E"), "M1": ("bw-orig", "imm-E")}
FAILED = []


def check(label, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        FAILED.append(label)


def one_seed(job):
    scenario, seed = job
    trace = S.generate_trace(replace(SCENARIOS[scenario], seed=seed))
    configs = Z.core_configurations()
    return [dict(scenario=scenario, seed=seed, config=name,
                 **L.run(trace, configs[name](), knowledge="ack")[0]) for name in CONFIGS]


def frozen():
    return subprocess.run([sys.executable, "-B", os.path.join(HERE, "freeze.py")],
                          capture_output=True).returncode == 0


def write(name, rows):
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def wilson(k, n, z=1.959964):
    p, d = k / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def main():
    check("protocol and model code match the frozen fingerprints", frozen())
    if FAILED:
        return 1
    jobs = [(s, seed) for s in SCENARIOS for seed in SEEDS]
    with ProcessPoolExecutor() as pool:
        rows = [r for chunk in pool.map(one_seed, jobs, chunksize=5) for r in chunk]
    os.makedirs(OUT, exist_ok=True)
    write("runs.csv", rows)

    # --- gate ---
    index = {(r["scenario"], r["config"], r["seed"]): r for r in rows}
    check(f"no missing or duplicate runs ({len(index)} of {len(jobs) * len(CONFIGS)})",
          len(rows) == len(index) == 5 * 200 * 12)
    check("update and energy identities in every run", all(
        r["dropped_pairs"] + r["delivered_pairs"] + r["pending_pairs"] == r["offered_pairs"]
        and abs(5 * r["transmissions"] + 0.0008 * r["total_bytes"] + 2 * r["compressed"]
                - r["total_energy"]) < 1e-6 for r in rows))
    sample = [(s, seed) for s in SCENARIOS for seed in (1000, 1057, 1113, 1199)]
    again = subprocess.run(
        [sys.executable, "-B", "-c",
         "import json,sys; sys.path.insert(0, sys.argv[1]); import run_main as M;"
         "print(json.dumps([r for j in json.loads(sys.argv[2]) for r in M.one_seed(j)]))",
         HERE, json.dumps(sample)],
        capture_output=True, text=True, check=True, env=dict(os.environ, PYTHONHASHSEED="123"))
    repeated = json.loads(again.stdout)
    check(f"repeated sample of {len(repeated)} runs is identical",
          all(index[r["scenario"], r["config"], r["seed"]] == r for r in repeated))

    # --- primary comparisons ---
    primary = []
    for scenario in SCENARIOS:
        for comparison, (a, b) in COMPARISONS.items():
            for metric in V.MARGINS:
                d = [P.paired_difference(metric, index[scenario, a, s][metric],
                                         index[scenario, b, s][metric]) for s in SEEDS]
                undefined = sum(v is None for v in d)
                d = np.array([v for v in d if v is not None])
                lo, hi = V.interval(d)
                show = (lambda x: x) if metric == "dr30" else math.exp
                wins = (d > 0).mean() if metric == "dr30" else (d < 0).mean()
                half = (hi - lo) / 2
                primary.append(dict(
                    scenario=scenario, comparison=comparison, a=a, b=b, metric=metric,
                    estimate=show(float(d.mean())), lower=show(lo), upper=show(hi),
                    median=show(float(np.median(d))), q1=show(float(np.quantile(d, .25))),
                    q3=show(float(np.quantile(d, .75))), win_rate=float(wins),
                    half_width=half, target=P.TARGET[metric],
                    precise=half <= P.TARGET[metric], undefined=undefined,
                    verdict="inconclusive" if undefined else V.verdict(metric, lo, hi),
                    lo_raw=lo,
                    final_delivery_diff=statistics.fmean(
                        index[scenario, a, s]["final_delivery"]
                        - index[scenario, b, s]["final_delivery"] for s in SEEDS)))
    write("primary_comparisons.csv", primary)

    # --- claims ---
    cell = {(r["scenario"], r["comparison"], r["metric"]): r for r in primary}
    claims = []
    for scenario in SCENARIOS:
        for cost in ("byte_cost", "energy_per_mb"):
            ok = {c: V.succeeds(cell[scenario, c, cost]["verdict"], cell[scenario, c, "dr30"]["lo_raw"])
                  for c in COMPARISONS}
            short = [c for c in COMPARISONS
                     if ok[c] and cell[scenario, c, cost]["final_delivery_diff"] < -0.02]
            claims.append(dict(scenario=scenario, cost=cost, **ok,
                               claim=V.claim(ok["P1"], ok["P2"], ok["P3"], ok["M1"]),
                               final_delivery_shortfall=" ".join(short)))
    write("claims.csv", claims)

    # --- descriptive summary of all configurations (no claims) ---
    fields = ["dr30", "final_delivery", "byte_cost", "energy_per_mb", "total_bytes",
              "total_energy", "transmissions", "compressed", "delay_capped", "dropped",
              "pending_pairs", "pending_stranded", "redundant_receptions", "shutdowns", "uptime"]
    summary = []
    for scenario in SCENARIOS:
        for name in CONFIGS:
            runs = [index[scenario, name, s] for s in SEEDS]
            conv = sum(r["converged_all"] for r in runs)
            lo, hi = wilson(conv, len(runs))
            summary.append(dict(
                scenario=scenario, config=name,
                **{k: statistics.fmean(r[k] for r in runs if r[k] is not None) for k in fields},
                converged=conv / len(runs), converged_lo=lo, converged_hi=hi,
                zero_delivery_runs=sum(r["delivered_pairs"] == 0 for r in runs)))
    write("summary_by_config.csv", summary)

    # --- print ---
    print("\nCost: ratio A/B (below 1 = A cheaper). DR30: difference A-B. "
          "Intervals are adjusted (99.58%). ~ = missed precision target.")
    for scenario in SCENARIOS:
        print(f"\n{scenario}")
        for comparison, (a, b) in COMPARISONS.items():
            parts = []
            for metric, label in (("dr30", "DR30"), ("byte_cost", "bytes"), ("energy_per_mb", "energy")):
                c = cell[scenario, comparison, metric]
                fmt = "+.3f" if metric == "dr30" else ".3f"
                parts.append(f"{label} {c['estimate']:{fmt}} [{c['lower']:{fmt}},{c['upper']:{fmt}}] "
                             f"{c['verdict']}{'' if c['precise'] else '~'}")
            print(f"  {comparison} {a:>7s} vs {b:<6s} " + " | ".join(parts))
    print("\nclaims")
    for c in claims:
        print(f"  {c['scenario']:23s}{c['cost']:15s}{c['claim']}"
              + (f"  [final delivery >2 pts lower: {c['final_delivery_shortfall']}]"
                 if c["final_delivery_shortfall"] else ""))
    print("\nmeans (DR30 / final delivery / total MB / total energy / shutdowns)")
    for r in summary:
        print(f"  {r['scenario']:23s}{r['config']:14s}{r['dr30']:.3f}  {r['final_delivery']:.3f}  "
              f"{r['total_bytes'] / 1e6:7.2f}  {r['total_energy']:8.0f}  {r['shutdowns']:.2f}")
    print(f"\nimprecise cells: {sum(not r['precise'] for r in primary)} of 60; "
          f"undefined values: {sum(r['undefined'] for r in primary)}; "
          f"zero-delivery runs: {sum(r['zero_delivery_runs'] for r in summary)}")

    check("protocol and model code still frozen", frozen())
    return 1 if FAILED else 0


if __name__ == "__main__":
    code = main()
    print("GATE PASSED" if code == 0 else f"GATE FAILED: {len(FAILED)} check(s)")
    sys.exit(code)
