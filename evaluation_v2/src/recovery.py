"""Recovery run (sensitivity S9): after the trace, everyone charges for 200 ticks
with no new updates. Links and contacts replay the trace's first 200 ticks, so
no new randomness is drawn and the original ticks are unaffected."""
from dataclasses import replace

import lifecycle_sim as L
from simulator import Trace

EXTRA = 200


def extend(trace, extra=EXTRA):
    cfg = replace(trace.config, num_ticks=trace.config.num_ticks + extra)
    ids = trace.replica_ids
    assert trace.config.num_ticks >= extra
    return Trace(cfg, ids,
                 {r: trace.bandwidth[r] + trace.bandwidth[r][:extra] for r in ids},
                 {r: trace.connectivity[r] + trace.connectivity[r][:extra] for r in ids},
                 {r: trace.charging[r] + [True] * extra for r in ids},
                 trace.updates + [[] for _ in range(extra)],
                 trace.contacts + trace.contacts[:extra])


def run(trace, factory, **kwargs):
    """Returns (result at the end of the trace, what recovery added)."""
    end = trace.config.num_ticks
    before, _ = L.run(trace, factory(), **kwargs)
    done = []

    def watch(tick, replicas, on):
        states = [r.crdt.elements for r in replicas.values()]
        if tick >= end and not done and all(s == states[0] for s in states):
            done.append(tick - end + 1)

    after, detail = L.run(extend(trace), factory(), observer=watch, **kwargs)
    return before, dict(
        extra_bytes=after["total_bytes"] - before["total_bytes"],
        extra_energy=after["total_energy"] - before["total_energy"],
        pending_after=after["pending_pairs"], final_delivery_after=after["final_delivery"],
        ticks_to_converge=done[0] if done else None, detail=detail)
