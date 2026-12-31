"""
sensitivity.py -- Small sensitivity analysis for BW-deltaSync + T_max.

Does NOT redesign the controller: BWDeltaSyncController /
BWDeltaSyncWithStalenessValve gained purely mechanical constructor
overrides for their weights/thresholds (controller.py), each defaulting
to the exact same class constants used everywhere else. No decision
logic changed. Omitting all overrides reproduces the main experiment's
results exactly (verified by regression run before this script existed).

Uses the EXACT SAME ScenarioConfig objects (same seeds -> same traces)
as experiments.py and the compression-baseline audit, imported directly
rather than redefined, so there is no risk of drift between the main
experiment and this sweep.
"""

from __future__ import annotations

import csv
import os

from controller import BWDeltaSyncWithStalenessValve
from simulator import generate_trace, run_simulation
from experiments import SCENARIOS, BasicDeltaCompressedStrategy, RESULTS_DIR

DEFAULT = dict(w_b=0.4, w_c=0.3, w_e=0.3, w_u=0.6, w_q=0.4, theta_a=0.5, theta_p=0.5)


def _renorm_three(base, idx, factor):
    """Perturb base[idx] by `factor` (1.2 or 0.8), renormalize all three
    to sum to 1 while preserving the *relative* proportion between the
    other two (standard one-at-a-time renormalization)."""
    w = list(base)
    w[idx] = w[idx] * factor
    other_idx = [i for i in range(3) if i != idx]
    other_sum_orig = base[other_idx[0]] + base[other_idx[1]]
    remaining = 1.0 - w[idx]
    w[other_idx[0]] = base[other_idx[0]] / other_sum_orig * remaining
    w[other_idx[1]] = base[other_idx[1]] / other_sum_orig * remaining
    return tuple(w)


def build_configs():
    configs = {"default": dict(DEFAULT)}

    # --- Availability weights (wB, wC, wE), +-20%, renormalized to sum 1 ---
    a_base = (0.4, 0.3, 0.3)
    a_names = ["wB", "wC", "wE"]
    for i, name in enumerate(a_names):
        for direction, factor in (("up20", 1.2), ("down20", 0.8)):
            wb, wc, we = _renorm_three(a_base, i, factor)
            cfg = dict(DEFAULT, w_b=wb, w_c=wc, w_e=we)
            configs[f"A_{name}_{direction}"] = cfg

    # --- Pressure weights (wU, wQ), +-20% on wU (wQ = 1 - wU; the group
    #     has only one degree of freedom, so this covers the full band) ---
    for direction, wu in (("up20", 0.6 * 1.2), ("down20", 0.6 * 0.8)):
        cfg = dict(DEFAULT, w_u=wu, w_q=1.0 - wu)
        configs[f"P_wU_{direction}"] = cfg

    # --- Modest threshold changes around 0.5 (+-0.1, i.e. +-20% of 0.5) ---
    for name, theta_a, theta_p in [
        ("theta_A_0.4", 0.4, 0.5),
        ("theta_A_0.6", 0.6, 0.5),
        ("theta_P_0.4", 0.5, 0.4),
        ("theta_P_0.6", 0.5, 0.6),
    ]:
        configs[name] = dict(DEFAULT, theta_a=theta_a, theta_p=theta_p)

    return configs


def main():
    configs = build_configs()
    traces = {cfg.name: generate_trace(cfg) for cfg in SCENARIOS}

    # Basic-Delta-Compressed reference per scenario -- unaffected by
    # controller parameters, computed once against the same traces.
    bdc_ref = {}
    for cfg in SCENARIOS:
        bdc_ref[cfg.name] = run_simulation(
            traces[cfg.name],
            BasicDeltaCompressedStrategy(size_threshold_bytes=64_000.0),
            "basic_delta_compressed",
        )

    rows = []
    for config_name, params in configs.items():
        for cfg in SCENARIOS:
            trace = traces[cfg.name]
            strategy = BWDeltaSyncWithStalenessValve(t_max=30, **params)
            result = run_simulation(trace, strategy, f"bw_deltasync_tmax[{config_name}]")
            bdc = bdc_ref[cfg.name]

            beats_bdc_bytes = result.total_bytes < bdc.total_bytes
            beats_bdc_energy = result.total_energy < bdc.total_energy

            row = dict(
                config=config_name,
                scenario=cfg.name,
                w_b=round(params["w_b"], 4), w_c=round(params["w_c"], 4), w_e=round(params["w_e"], 4),
                w_u=round(params["w_u"], 4), w_q=round(params["w_q"], 4),
                theta_a=params["theta_a"], theta_p=params["theta_p"],
                total_bytes=round(result.total_bytes, 1),
                total_energy=round(result.total_energy, 2),
                avg_sync_delay=round(result.avg_sync_delay, 3),
                converged=result.converged,
                bdc_bytes=round(bdc.total_bytes, 1),
                bdc_energy=round(bdc.total_energy, 2),
                beats_bdc_on_bytes=beats_bdc_bytes,
                beats_bdc_on_energy=beats_bdc_energy,
            )
            rows.append(row)
            print(f"{config_name:16s} {cfg.name:22s} "
                  f"bytes={result.total_bytes:11.0f} energy={result.total_energy:9.1f} "
                  f"delay={result.avg_sync_delay:6.2f} converged={str(result.converged):5s} "
                  f"beats_BDC(bytes/energy)={beats_bdc_bytes}/{beats_bdc_energy}")

    os.makedirs(RESULTS_DIR, exist_ok=True)
    path = os.path.join(RESULTS_DIR, "sensitivity_analysis.csv")
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nWrote {path}")


if __name__ == "__main__":
    main()
