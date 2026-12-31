"""
receiver_knowledge_experiment.py -- Additional experiment, run after the
original study: how much do the results depend on the sender knowing the
receiver's exact state?

Run with:  python receiver_knowledge_experiment.py
(from inside the BW_DeltaSync directory)

Two modes, both on the same traces, seeds and parameters as experiments.py:

  original  The simulator as it is. The sender reads the receiver's state
            from simulator ground truth.
  limited   The sender knows only what it has itself already sent to that
            receiver. It sends every other update it holds, including ones
            the receiver already got from a third replica.

The "limited" mode changes two things, in memory only:
  1. the controller is told that the receiver knows none of the pending
     delta (receiver_known_fraction = 0);
  2. SEND and COMPRESS transmit the whole pending delta, with no filtering
     against the receiver's state.

Assumptions and limits: this is a pessimistic case, because
acknowledgements, version vectors and digests are not modeled, and neither
is their metadata overhead. Only the compressed delta baseline and
BW-deltaSync + T_max are compared.

No existing source or result file is modified. The only output is
results/receiver_knowledge_experiment.csv.
"""

from __future__ import annotations

import csv
import os

import simulator
from controller import BasicDeltaCompressedStrategy, BWDeltaSyncWithStalenessValve
from experiments import SCENARIOS, RESULTS_DIR

STRATEGIES = [
    ("basic_delta_compressed", lambda: BasicDeltaCompressedStrategy(size_threshold_bytes=64_000.0)),
    ("bw_deltasync_tmax", lambda: BWDeltaSyncWithStalenessValve(t_max=30)),
]

OUTPUT_PATH = os.path.join(RESULTS_DIR, "receiver_knowledge_experiment.csv")


class LimitedKnowledge:
    """Wraps a strategy and hides the receiver's state from it."""

    def __init__(self, inner):
        self.inner = inner

    def decide(self, ctx, pair_key=None):
        ctx.receiver_known_fraction = 0.0
        return self.inner.decide(ctx, pair_key)


def run_limited(trace, strategy, name):
    original_filter = simulator._transmitted_elements_for_delta
    simulator._transmitted_elements_for_delta = lambda raw_delta, receiver_known: set(raw_delta)
    try:
        return simulator.run_simulation(trace, LimitedKnowledge(strategy), name)
    finally:
        simulator._transmitted_elements_for_delta = original_filter


def check_against_summary(result):
    """Fail loudly if an 'original' run no longer matches the published CSV."""
    with open(os.path.join(RESULTS_DIR, "summary_metrics.csv"), newline="") as f:
        for row in csv.DictReader(f):
            if (row["scenario"], row["strategy"]) == (result.scenario, result.strategy):
                assert float(row["total_bytes"]) == round(result.total_bytes, 1), row
                assert float(row["total_energy"]) == round(result.total_energy, 2), row
                return
    raise AssertionError(f"no summary row for {result.scenario}/{result.strategy}")


def main():
    rows = []
    for cfg in SCENARIOS:
        trace = simulator.generate_trace(cfg)
        for name, factory in STRATEGIES:
            for mode in ("original", "limited"):
                if mode == "original":
                    r = simulator.run_simulation(trace, factory(), name)
                    check_against_summary(r)
                else:
                    r = run_limited(trace, factory(), name)
                rows.append(dict(
                    scenario=cfg.name, strategy=name, knowledge=mode,
                    total_bytes=round(r.total_bytes, 1),
                    num_transmissions=r.num_transmissions,
                    avg_sync_delay=round(r.avg_sync_delay, 3),
                    total_energy=round(r.total_energy, 2),
                    converged=r.converged,
                ))
                print(f"{cfg.name:22s} {name:23s} {mode:8s} "
                      f"bytes={r.total_bytes:10.0f} tx={r.num_transmissions:5d} "
                      f"delay={r.avg_sync_delay:6.2f} energy={r.total_energy:9.1f} "
                      f"converged={r.converged}")

    with open(OUTPUT_PATH, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print("\nWrote results/receiver_knowledge_experiment.csv")


if __name__ == "__main__":
    main()
