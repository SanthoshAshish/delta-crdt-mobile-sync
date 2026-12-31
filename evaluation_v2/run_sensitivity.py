"""Sensitivity tests S1-S9 (PROTOCOL.md section 8). Takes considerably longer than run_main.py.

Run:  python run_sensitivity.py   Writes to output/sensitivity/; compare with results/.
Uses output/main/runs.csv if present, otherwise results/runs.csv.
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
OUT = os.path.join(HERE, "output", "sensitivity")
sys.path.insert(0, os.path.join(HERE, "src"))
sys.path.insert(0, os.path.join(HERE, "analysis"))

import numpy as np               # noqa: E402

import compression as Z          # noqa: E402
import controller as C           # noqa: E402
import deadline as D             # noqa: E402
import experiments as E          # noqa: E402
import lifecycle_sim as L        # noqa: E402
import pilot_stats as P          # noqa: E402
import recovery as R             # noqa: E402
import simulator as S            # noqa: E402
import verdicts as V             # noqa: E402

sys.path.append(os.path.join(os.path.dirname(HERE), "BW_DeltaSync"))  # only for the 13 controller settings
from sensitivity import build_configs               # noqa: E402

SEEDS = range(1000, 1200)
SCENARIOS = {c.name: c for c in E.SCENARIOS}
ROLES = ("bw-N", "imm-N", "bw-E", "imm-E", "fix-E", "bw-orig")
COMPARISONS = {"P1": ("bw-N", "imm-N"), "P2": ("bw-E", "imm-E"),
               "P3": ("bw-E", "fix-E"), "M1": ("bw-orig", "imm-E")}
PERIODS = (1, 2, 3, 5, 8, 12)
KEEP = ("dr30", "final_delivery", "byte_cost", "energy_per_mb", "total_bytes",
        "total_energy", "shutdowns")


def variants():
    """name -> dict(test, run kwargs, factories to run, roles taken from the main run)."""
    core = Z.core_configurations()
    out = {}

    def add(name, test, run=None, factories=None, reuse=(), comparisons=tuple(COMPARISONS),
            names=None):
        out[name] = dict(test=test, run=dict(run or {}), factories=factories or {},
                         reuse=tuple(reuse), comparisons=comparisons, names=names or {})

    def six():
        return {r: core[r] for r in ROLES}

    add("S1 periods", "S1", comparisons=(), factories={
        f"fix{p}-E": (lambda p=p: Z.WithCompression(C.FixedPeriodDeltaStrategy(period=p), "E"))
        for p in PERIODS})
    for label, kw in (("exact", dict(knowledge="exact")), ("limited", dict(knowledge="limited")),
                      ("limited-infer", dict(knowledge="limited-infer")),
                      ("ack without inference", dict(ack=L.AckSettings(infer_from_data=False)))):
        add(f"S2 {label}", "S2", kw, six())
    add("S3 no shutdown", "S3", dict(shutdown=False), six())
    for scale in (2.0, 0.5, 0.25):
        add(f"S3 radio drain x{scale}", "S3", dict(drain_scale=scale), six())
    dl = D.configurations()
    add("S4 deadline", "S4", factories={"bw-N": dl["dl-N"], "bw-E": dl["dl-E"],
                                        "bw-orig": dl["dl-orig"], "bw-A": dl["dl-A"]},
        reuse=("imm-N", "imm-E", "fix-E"))
    add("S5 64KB threshold", "S5", comparisons=("P2", "P3"), reuse=("imm-H",),
        factories={"bw-H": lambda: Z.WithCompression(Z.SCHEDULERS["bw"](), "H"),
                   "fix-H": lambda: Z.WithCompression(Z.SCHEDULERS["fix"](), "H")},
        names={"imm-E": "imm-H", "bw-E": "bw-H", "fix-E": "fix-H"})
    for ratio, cpu in ((0.4, 2.0), (0.8, 2.0), (0.6, 1.0), (0.6, 4.0)):
        scaled = Z.core_configurations(ratio, cpu)
        add(f"S6 ratio {ratio} cpu {cpu}", "S6", dict(ratio=ratio, cpu=cpu),
            {r: scaled[r] for r in ROLES})
    for label, settings in (("loss 10%", L.AckSettings(loss=0.1)), ("loss 30%", L.AckSettings(loss=0.3)),
                            ("delay 5", L.AckSettings(delay=5)),
                            ("reply wake cost", L.AckSettings(wake_cost=5.0)),
                            ("data headers", L.AckSettings(data_header=16.0))):
        add(f"S7 {label}", "S7", dict(ack=settings), six())
    for label, params in build_configs().items():
        def bw(params=params):
            return C.BWDeltaSyncWithStalenessValve(t_max=30, **params)
        add(f"S8 {label}", "S8", factories={
            "bw-N": lambda bw=bw: Z.WithCompression(bw(), "N"),
            "bw-E": lambda bw=bw: Z.WithCompression(bw(), "E"),
            "bw-orig": bw}, reuse=("imm-N", "imm-E", "fix-E"))
    return out


def one_seed(job):
    scenario, seed = job
    trace = S.generate_trace(replace(SCENARIOS[scenario], seed=seed))
    rows, bad = {}, 0
    for name, v in variants().items():
        kwargs = dict(knowledge="ack")
        kwargs.update(v["run"])
        wake = kwargs.get("ack", L.AckSettings()).wake_cost
        cpu = kwargs.get("cpu", 2.0)
        for role, factory in v["factories"].items():
            r, _ = L.run(trace, factory(), **kwargs)
            bad += not (r["dropped_pairs"] + r["delivered_pairs"] + r["pending_pairs"]
                        == r["offered_pairs"]
                        and abs(5 * r["transmissions"] + 0.0008 * r["total_bytes"]
                                + cpu * r["compressed"] + wake * r["replies"]
                                - r["total_energy"]) < 1e-6)
            rows[name, role] = {k: r[k] for k in KEEP}
    recovered = {}
    core = Z.core_configurations()
    for role in ROLES:
        _, extra = R.run(trace, core[role], knowledge="ack")
        recovered[role] = {k: extra[k] for k in ("extra_bytes", "extra_energy", "pending_after",
                                                 "final_delivery_after", "ticks_to_converge")}
    return scenario, seed, rows, recovered, bad


def compare(job):
    key, metric, d = job
    lo, hi = V.interval(d)
    return key, metric, (float(np.mean(d)), lo, hi)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def write(name, rows):
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    failed = []

    def check(label, ok):
        print(f"{'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failed.append(label)

    def frozen():
        return subprocess.run([sys.executable, "-B", os.path.join(HERE, "freeze.py")],
                              capture_output=True).returncode == 0

    check("protocol and model code match the frozen fingerprints", frozen())
    if failed:
        return 1
    VAR = variants()
    main_runs = {}
    runs_csv = os.path.join(HERE, "output", "main", "runs.csv")
    if not os.path.exists(runs_csv):
        runs_csv = os.path.join(HERE, "results", "runs.csv")
    with open(runs_csv, newline="") as f:
        for r in csv.DictReader(f):
            main_runs[r["scenario"], int(r["seed"]), r["config"]] = {
                k: float(r[k]) if r[k] != "" else None for k in KEEP}

    jobs = [(s, seed) for s in SCENARIOS for seed in SEEDS]
    data, rec, bad = {}, {}, 0
    with ProcessPoolExecutor() as pool:
        for scenario, seed, rows, recovered, b in pool.map(one_seed, jobs, chunksize=2):
            bad += b
            for (name, role), values in rows.items():
                data[name, scenario, role, seed] = values
            for role, values in recovered.items():
                rec[scenario, role, seed] = values
    expected = len(jobs) * sum(len(v["factories"]) for v in VAR.values())
    check(f"no missing runs ({len(data)} variant runs, {len(rec)} recovery runs)",
          len(data) == expected and len(rec) == len(jobs) * len(ROLES))
    check("update and energy identities in every variant run", bad == 0)

    def get(name, scenario, role, seed):
        v = VAR[name]
        if role in v["factories"]:
            return data[name, scenario, role, seed]
        assert role in v["reuse"] or role in v["names"].values(), (name, role)
        return main_runs[scenario, seed, role]

    def same(a, b):
        return all(a[k] == b[k] for k in KEEP)

    check("default settings reproduce the main run exactly", all(
        same(data["S8 default", s, role, seed], main_runs[s, seed, role])
        for s, seed in jobs for role in ("bw-N", "bw-E", "bw-orig")))
    check("period 5 equals fix-E and period 1 equals imm-E", all(
        same(data["S1 periods", s, "fix5-E", seed], main_runs[s, seed, "fix-E"])
        and same(data["S1 periods", s, "fix1-E", seed], main_runs[s, seed, "imm-E"])
        for s, seed in jobs))

    # --- intervals ---
    def diffs(a, b, metric):
        d = [P.paired_difference(metric, x[metric], y[metric]) for x, y in zip(a, b)]
        return None if any(v is None for v in d) else np.array(d)

    work, undefined = [], []
    for scenario in SCENARIOS:
        for name, v in VAR.items():
            for comparison in v["comparisons"]:
                a, b = (v["names"].get(r, r) for r in COMPARISONS[comparison])
                for metric in V.MARGINS:
                    d = diffs([get(name, scenario, a, s) for s in SEEDS],
                              [get(name, scenario, b, s) for s in SEEDS], metric)
                    key = (name, scenario, comparison)
                    (undefined if d is None else work).append((key, metric, d))
        bwe = [main_runs[scenario, s, "bw-E"] for s in SEEDS]
        for p in PERIODS:
            fix = [data["S1 periods", scenario, f"fix{p}-E", s] for s in SEEDS]
            for metric in V.MARGINS:
                # DR30 as fix - bw (is the timer not worse?), costs as bw - fix (is BW better?)
                d = diffs(fix, bwe, metric) if metric == "dr30" else diffs(bwe, fix, metric)
                key = ("curve", scenario, p)
                (undefined if d is None else work).append((key, metric, d))
    with ProcessPoolExecutor() as pool:
        results = {(k, m): v for k, m, v in pool.map(compare, work, chunksize=4)}

    def verdict_of(key, metric):
        if (key, metric) not in results:
            return "inconclusive", -math.inf
        _, lo, hi = results[key, metric]
        return V.verdict(metric, lo, hi), lo

    os.makedirs(OUT, exist_ok=True)
    table = []
    for (key, metric), (mean, lo, hi) in results.items():
        name, scenario, comparison = key
        show = (lambda x: x) if metric == "dr30" else math.exp
        table.append(dict(variant=name, scenario=scenario, comparison=comparison, metric=metric,
                          estimate=show(mean), lower=show(lo), upper=show(hi),
                          verdict=V.verdict(metric, lo, hi)))
    write("intervals.csv", sorted(table, key=lambda r: (r["variant"], r["scenario"],
                                                        str(r["comparison"]), r["metric"])))

    def succeeded(name, scenario, comparison, cost):
        key = (name, scenario, comparison)
        return V.succeeds(verdict_of(key, cost)[0], verdict_of(key, "dr30")[1])

    claims = []
    for name, v in VAR.items():
        if not v["comparisons"]:
            continue
        for scenario in SCENARIOS:
            for cost in ("byte_cost", "energy_per_mb"):
                row = dict(variant=name, scenario=scenario, cost=cost)
                for c in COMPARISONS:
                    row[c] = succeeded(name, scenario, c, cost) if c in v["comparisons"] else ""
                claims.append(row)
    write("success_by_variant.csv", claims)

    print("\nPrimary claim: scheduling improves ENERGY cost (P1 and P2 succeed).")
    print("yes = both; P1/P2 = only that one; no = neither\n")
    order = list(SCENARIOS)
    print(f"{'variant':34s}" + "".join(f"{s[:14]:>16s}" for s in order))
    success = {(r["variant"], r["scenario"], r["cost"]): r for r in claims}
    for name, v in VAR.items():
        if not v["comparisons"]:
            continue
        cells = []
        for s in order:
            r = success[name, s, "energy_per_mb"]
            if name.startswith("S5"):
                cells.append("P2" if r["P2"] else "no")
            else:
                cells.append("yes" if r["P1"] and r["P2"] else "P1" if r["P1"]
                             else "P2" if r["P2"] else "no")
        print(f"{name:34s}" + "".join(f"{c:>16s}" for c in cells))

    print("\nByte cost successes in any variant (cannot create a claim):")
    for r in claims:
        won = [c for c in COMPARISONS if r["cost"] == "byte_cost" and r[c] is True]
        if won and not r["variant"].startswith("S8"):
            print(f"  {r['variant']:30s}{r['scenario']:23s}{' '.join(won)}")

    print("\nS1 fixed-period curve: periods that dominate bw-E (deliver not worse, BW not cheaper)")
    curve = []
    for scenario in SCENARIOS:
        for cost in ("byte_cost", "energy_per_mb"):
            dom = [p for p in PERIODS
                   if verdict_of(("curve", scenario, p), "dr30")[1] > -0.02
                   and verdict_of(("curve", scenario, p), cost)[0] != "better"]
            curve.append(dict(scenario=scenario, cost=cost, dominating_periods=" ".join(map(str, dom))))
            print(f"  {scenario:23s}{cost:15s}{dom or 'none: BW beats the curve'}")
    write("fixed_period_curve.csv", curve)

    means = []
    for name, v in VAR.items():
        for scenario in SCENARIOS:
            for role in v["factories"]:
                runs = [data[name, scenario, role, s] for s in SEEDS]
                means.append(dict(variant=name, scenario=scenario, config=role, **{
                    k: statistics.fmean(r[k] for r in runs if r[k] is not None) for k in KEEP}))
    write("means_by_variant.csv", means)

    print("\nS9 recovery (means): final delivery at end of trace -> after recovery; "
          "runs with pairs still pending")
    recovery_rows = []
    for scenario in SCENARIOS:
        for role in ROLES:
            runs = [rec[scenario, role, s] for s in SEEDS]
            done = [r["ticks_to_converge"] for r in runs if r["ticks_to_converge"] is not None]
            row = dict(scenario=scenario, config=role,
                       final_delivery_before=statistics.fmean(
                           main_runs[scenario, s, role]["final_delivery"] for s in SEEDS),
                       final_delivery_after=statistics.fmean(r["final_delivery_after"] for r in runs),
                       runs_with_pending=sum(r["pending_after"] > 0 for r in runs),
                       converged_runs=len(done),
                       median_ticks_to_converge=statistics.median(done) if done else None,
                       extra_bytes=statistics.fmean(r["extra_bytes"] for r in runs),
                       extra_energy=statistics.fmean(r["extra_energy"] for r in runs))
            recovery_rows.append(row)
            if role in ("bw-E", "imm-E", "fix-E"):
                print(f"  {scenario:23s}{role:8s}{row['final_delivery_before']:.3f} -> "
                      f"{row['final_delivery_after']:.3f}   {row['runs_with_pending']:3d}/200")
    write("recovery.csv", recovery_rows)
    print(f"\ncells with undefined values: {len(undefined)}")

    check("protocol and model code still frozen", frozen())
    return 1 if failed else 0


if __name__ == "__main__":
    code = main()
    print("GATE PASSED" if code == 0 else "GATE FAILED")
    sys.exit(code)
