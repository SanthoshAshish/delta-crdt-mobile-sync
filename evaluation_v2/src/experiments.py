"""
experiments.py -- Scenarios, experiment runner, CSV + plot generation for
the BW-deltaSync research prototype.

Run with:  python experiments.py
(from inside the BW_DeltaSync directory)

Each scenario's Trace is generated once (fixed seed) and replayed
identically against all four strategies (full-state, basic-delta,
fixed-period-delta, BW-deltaSync) so comparisons are fair.
"""

from __future__ import annotations

import csv
import os
import random

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from controller import (
    BWDeltaSyncController, BWDeltaSyncWithStalenessValve, FullStateStrategy,
    BasicDeltaStrategy, BasicDeltaCompressedStrategy, FixedPeriodDeltaStrategy,
)
from simulator import ScenarioConfig, generate_trace, run_simulation

RESULTS_DIR = os.path.join(os.path.dirname(__file__), "results")


# ---------------------------------------------------------------------------
# Scenario-specific environment profiles
# ---------------------------------------------------------------------------

def make_degrading_bandwidth(num_ticks, base=450.0, dip=40.0):
    def fn(tick, idx, rng):
        phase = tick / num_ticks
        dip_factor = 1.0 - abs(phase - 0.5) * 2.0  # 0 at edges, 1 at midpoint
        value = base - dip_factor * (base - dip)
        return max(dip, value + rng.uniform(-20, 20))
    return fn


def make_degrading_connectivity(num_ticks, base=0.9, dip=0.2):
    def fn(tick, idx, rng):
        phase = tick / num_ticks
        dip_factor = 1.0 - abs(phase - 0.5) * 2.0
        value = base - dip_factor * (base - dip)
        return max(0.05, min(1.0, value + rng.uniform(-0.05, 0.05)))
    return fn


def bursty_urgent_prob(tick, rng):
    # 5-tick high-urgency bursts every 40 ticks; low urgency otherwise
    return 0.8 if (tick % 40) < 5 else 0.03


def periodic_charging(period=150, window=10):
    def fn(tick, idx, rng):
        return (tick % period) < window
    return fn


NUM_TICKS = 250

SCENARIOS = [
    ScenarioConfig(
        name="stable_good", num_replicas=5, num_ticks=NUM_TICKS, seed=1,
        contact_prob=0.3, update_prob=0.3, update_size_kb_range=(1, 15),
        urgent_prob=0.05, initial_battery=0.9,
        bandwidth_fn=lambda t, i, r: r.uniform(300, 500),
        connectivity_fn=lambda t, i, r: r.uniform(0.75, 1.0),
        charging_fn=lambda t, i, r: False,
    ),
    ScenarioConfig(
        name="degrading_network", num_replicas=5, num_ticks=NUM_TICKS, seed=2,
        contact_prob=0.3, update_prob=0.3, update_size_kb_range=(1, 15),
        urgent_prob=0.05, initial_battery=0.8,
        bandwidth_fn=make_degrading_bandwidth(NUM_TICKS),
        connectivity_fn=make_degrading_connectivity(NUM_TICKS),
        charging_fn=lambda t, i, r: False,
    ),
    ScenarioConfig(
        name="low_battery_pressure", num_replicas=5, num_ticks=NUM_TICKS, seed=3,
        contact_prob=0.3, update_prob=0.3, update_size_kb_range=(1, 15),
        urgent_prob=0.1, initial_battery=0.12,
        bandwidth_fn=lambda t, i, r: r.uniform(100, 400),
        connectivity_fn=lambda t, i, r: r.uniform(0.4, 0.9),
        charging_fn=periodic_charging(period=150, window=10),
    ),
    ScenarioConfig(
        name="bursty_urgent_updates", num_replicas=5, num_ticks=NUM_TICKS, seed=4,
        contact_prob=0.25, update_prob=0.25, update_size_kb_range=(1, 10),
        urgent_prob_fn=bursty_urgent_prob, initial_battery=0.7,
        bandwidth_fn=lambda t, i, r: r.uniform(80, 350),
        connectivity_fn=lambda t, i, r: r.uniform(0.3, 0.9),
        charging_fn=lambda t, i, r: False,
    ),
    ScenarioConfig(
        name="intermittent_mobile", num_replicas=5, num_ticks=NUM_TICKS, seed=5,
        contact_prob=0.08, update_prob=0.3, update_size_kb_range=(0.5, 50),
        urgent_prob=0.08, initial_battery=0.7,
        bandwidth_fn=lambda t, i, r: r.uniform(50, 500),
        connectivity_fn=lambda t, i, r: r.uniform(0.2, 1.0),
        charging_fn=lambda t, i, r: False,
    ),
]

STRATEGIES = [
    ("full_state", lambda: FullStateStrategy()),
    ("basic_delta", lambda: BasicDeltaStrategy()),
    # Isolates compression-access from adaptive scheduling -- see
    # controller.py docstring for the threshold clarification.
    ("basic_delta_compressed", lambda: BasicDeltaCompressedStrategy(size_threshold_bytes=64_000.0)),
    ("fixed_period", lambda: FixedPeriodDeltaStrategy(period=5)),
    ("bw_deltasync", lambda: BWDeltaSyncController()),
    # Labeled EXTENSION, not the literal spec -- see controller.py docstring.
    # Reported alongside (not in place of) bw_deltasync so the
    # bytes/energy-vs-bounded-staleness tradeoff is visible.
    ("bw_deltasync_tmax", lambda: BWDeltaSyncWithStalenessValve(t_max=30)),
]

ACTIONS_FOR_CSV = ["SEND", "SEND_FULL", "AGGREGATE", "COMPRESS", "DEFER", "NOOP"]


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_all():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    results = []
    by_scenario = {}  # scenario_name -> {strategy_name: SimulationResult}

    for cfg in SCENARIOS:
        trace = generate_trace(cfg)
        by_scenario[cfg.name] = {}
        for strat_name, factory in STRATEGIES:
            strategy = factory()
            result = run_simulation(trace, strategy, strat_name)
            results.append(result)
            by_scenario[cfg.name][strat_name] = result
            print(f"{cfg.name:22s} {strat_name:14s} "
                  f"bytes={result.total_bytes:10.0f} "
                  f"tx={result.num_transmissions:5d} "
                  f"delay={result.avg_sync_delay:7.2f} "
                  f"energy={result.total_energy:9.1f} "
                  f"converged={result.converged}")
    return results, by_scenario


# ---------------------------------------------------------------------------
# CSV output
# ---------------------------------------------------------------------------

def write_summary_csv(results, path=None):
    path = path or os.path.join(RESULTS_DIR, "summary_metrics.csv")
    fieldnames = ["scenario", "strategy", "total_bytes", "num_transmissions",
                  "avg_sync_delay", "total_energy", "converged"] + ACTIONS_FOR_CSV
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            row = dict(
                scenario=r.scenario, strategy=r.strategy,
                total_bytes=round(r.total_bytes, 1),
                num_transmissions=r.num_transmissions,
                avg_sync_delay=round(r.avg_sync_delay, 3),
                total_energy=round(r.total_energy, 2),
                converged=r.converged,
            )
            for a in ACTIONS_FOR_CSV:
                row[a] = r.decision_counts.get(a, 0)
            writer.writerow(row)
    print(f"Wrote {path}")


def write_timeseries_csv(by_scenario, scenario_name, path=None):
    path = path or os.path.join(RESULTS_DIR, f"timeseries_{scenario_name}.csv")
    per_strategy = by_scenario[scenario_name]
    num_ticks = len(next(iter(per_strategy.values())).bytes_over_time)
    fieldnames = ["tick"] + [s for s, _ in STRATEGIES]
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for t in range(num_ticks):
            row = {"tick": t}
            for strat_name, _ in STRATEGIES:
                row[strat_name] = round(per_strategy[strat_name].bytes_over_time[t], 1)
            writer.writerow(row)
    print(f"Wrote {path}")


# ---------------------------------------------------------------------------
# Plots
# ---------------------------------------------------------------------------

def _grouped_bar(results, metric_attr, title, ylabel, filename, log_scale=False, exclude_strategies=()):
    scenario_order = [c.name for c in SCENARIOS]
    strat_names = [s for s, _ in STRATEGIES if s not in exclude_strategies]
    data = {s: [] for s in strat_names}
    for scen in scenario_order:
        for strat in strat_names:
            match = next(r for r in results if r.scenario == scen and r.strategy == strat)
            data[strat].append(getattr(match, metric_attr))

    n = len(strat_names)
    x = np.arange(len(scenario_order))
    width = 0.8 / n
    fig, ax = plt.subplots(figsize=(12, 5))
    for i, strat in enumerate(strat_names):
        offset = (i - (n - 1) / 2) * width
        ax.bar(x + offset, data[strat], width, label=strat)
    if log_scale:
        ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(scenario_order, rotation=15, ha="right")
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.legend()
    fig.tight_layout()
    out = os.path.join(RESULTS_DIR, filename)
    fig.savefig(out)
    plt.close(fig)
    print(f"Wrote {out}")


def plot_cumulative_bytes(by_scenario, scenario_name, filename, exclude_strategies=()):
    fig, ax = plt.subplots(figsize=(9, 5))
    for strat_name, _ in STRATEGIES:
        if strat_name in exclude_strategies:
            continue
        result = by_scenario[scenario_name][strat_name]
        ax.plot(result.bytes_over_time, label=strat_name)
    ax.set_xlabel("Tick")
    ax.set_ylabel("Cumulative bytes transferred")
    title_suffix = " (delta-based methods only)" if exclude_strategies else ""
    ax.set_title(f"Cumulative bytes over time -- {scenario_name}{title_suffix}")
    ax.legend()
    fig.tight_layout()
    out = os.path.join(RESULTS_DIR, filename)
    fig.savefig(out)
    plt.close(fig)
    print(f"Wrote {out}")


def plot_avg_battery(by_scenario, scenario_name, filename):
    fig, ax = plt.subplots(figsize=(9, 5))
    for strat_name, _ in STRATEGIES:
        result = by_scenario[scenario_name][strat_name]
        num_ticks = len(next(iter(result.battery_over_time.values())))
        avg = [
            sum(result.battery_over_time[rid][t] for rid in result.battery_over_time)
            / len(result.battery_over_time)
            for t in range(num_ticks)
        ]
        ax.plot(avg, label=strat_name)
    ax.set_xlabel("Tick")
    ax.set_ylabel("Average battery fraction across replicas")
    ax.set_title(f"Average battery over time -- {scenario_name}")
    ax.legend()
    fig.tight_layout()
    out = os.path.join(RESULTS_DIR, filename)
    fig.savefig(out)
    plt.close(fig)
    print(f"Wrote {out}")


def plot_decision_distribution(by_scenario, filename):
    scenario_order = [c.name for c in SCENARIOS]
    actions = ["SEND", "AGGREGATE", "COMPRESS", "DEFER", "NOOP"]
    data = {a: [] for a in actions}
    for scen in scenario_order:
        r = by_scenario[scen]["bw_deltasync"]
        for a in actions:
            data[a].append(r.decision_counts.get(a, 0))

    x = np.arange(len(scenario_order))
    fig, ax = plt.subplots(figsize=(9, 5))
    bottom = np.zeros(len(scenario_order))
    for a in actions:
        vals = np.array(data[a], dtype=float)
        ax.bar(x, vals, bottom=bottom, label=a)
        bottom += vals
    ax.set_xticks(x)
    ax.set_xticklabels(scenario_order, rotation=15, ha="right")
    ax.set_ylabel("Number of decisions")
    ax.set_title("BW-deltaSync decision distribution per scenario")
    ax.legend()
    fig.tight_layout()
    out = os.path.join(RESULTS_DIR, filename)
    fig.savefig(out)
    plt.close(fig)
    print(f"Wrote {out}")


def main():
    results, by_scenario = run_all()

    write_summary_csv(results)
    write_timeseries_csv(by_scenario, "degrading_network")

    _grouped_bar(results, "total_bytes", "Total Bytes Transferred", "Bytes", "bytes_comparison.png")
    _grouped_bar(results, "total_energy", "Total Estimated Energy", "Energy units", "energy_comparison.png")
    _grouped_bar(results, "avg_sync_delay", "Average Synchronization Delay", "Ticks", "delay_comparison.png")

    # Delta-based methods only, log scale: full_state dwarfs everything on a
    # linear axis, which hides the (more important) differences between the
    # delta-aware strategies -- these two charts are the ones that actually
    # speak to BW-deltaSync's marginal contribution over basic/fixed-period delta.
    _grouped_bar(results, "total_bytes", "Total Bytes Transferred (delta-based methods, log scale)",
                 "Bytes (log scale)", "bytes_comparison_delta_only_log.png",
                 log_scale=True, exclude_strategies=("full_state",))
    _grouped_bar(results, "total_energy", "Total Estimated Energy (delta-based methods, log scale)",
                 "Energy units (log scale)", "energy_comparison_delta_only_log.png",
                 log_scale=True, exclude_strategies=("full_state",))

    plot_cumulative_bytes(by_scenario, "degrading_network", "cumulative_bytes_degrading_network.png")
    plot_cumulative_bytes(by_scenario, "degrading_network", "cumulative_bytes_degrading_network_delta_only.png",
                           exclude_strategies=("full_state",))
    plot_avg_battery(by_scenario, "low_battery_pressure", "battery_low_battery_pressure.png")
    plot_decision_distribution(by_scenario, "bw_deltasync_decision_distribution.png")

    print("\nDone. See the results/ directory for CSVs and PNG figures.")


if __name__ == "__main__":
    main()
