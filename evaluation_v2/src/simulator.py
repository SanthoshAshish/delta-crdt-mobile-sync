"""
simulator.py -- Mobile-replica environment for the BW-deltaSync prototype.

Design summary (see the design doc shared before implementation):

  * A `Trace` is generated ONCE per scenario, from a fixed seed, and is
    strategy-independent: per-tick bandwidth/connectivity/charging per
    replica, local-update events, and contact opportunities. The SAME
    trace is replayed against all four strategies so differences in
    outcomes are attributable to the strategy, not to random noise.

  * Battery is NOT part of the trace: it is live state that depends on
    how much each strategy actually transmits (plus the trace's
    passive-drain/charging schedule), which is intentional -- a
    wasteful strategy should see its own battery draining faster.

  * `receiver_known_fraction` (the K signal) is computed from ground
    truth at decision time. A real deployment would estimate this via
    causal metadata (e.g. dotted version vectors, Preguica et al. 2010)
    rather than direct state access; using ground truth here is a
    standard, explicitly-noted simulation simplification.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Dict, FrozenSet, List, Optional, Tuple

from crdt import CRDTState, Update, estimate_compressed_size
from controller import (
    DecisionContext, NOOP, SEND, SEND_FULL, AGGREGATE, COMPRESS, DEFER,
    TRANSMITTING_ACTIONS,
)

# ---------------------------------------------------------------------------
# Energy model constants (illustrative, for RELATIVE strategy comparison
# only -- not calibrated to real radio hardware; stated explicitly so the
# numbers are never mistaken for a validated energy model).
# ---------------------------------------------------------------------------

RADIO_WAKE_COST = 5.0        # fixed "tail energy" cost per transmission attempt
ENERGY_PER_BYTE = 0.0008     # marginal cost per byte transmitted
COMPRESS_CPU_COST = 2.0      # extra fixed cost for running compression
BATTERY_ENERGY_SCALE = 0.0004  # energy units -> battery-fraction drained
PASSIVE_DRAIN_PER_TICK = 0.0004
CHARGE_RATE_PER_TICK = 0.01


# ---------------------------------------------------------------------------
# Scenario configuration + trace generation
# ---------------------------------------------------------------------------

ProfileFn = Callable[[int, int, random.Random], float]


@dataclass
class ScenarioConfig:
    name: str
    num_replicas: int = 4
    num_ticks: int = 200
    seed: int = 42

    contact_prob: float = 0.3          # P(a given pair is in contact this tick)
    update_prob: float = 0.3           # P(a replica creates a local update this tick)
    update_size_kb_range: Tuple[float, float] = (1.0, 20.0)
    urgent_prob: float = 0.05
    urgent_value: float = 0.95
    routine_urgency_range: Tuple[float, float] = (0.05, 0.4)
    urgent_prob_fn: Optional[Callable[[int, random.Random], float]] = None  # (tick, rng) -> prob; overrides urgent_prob if set
    update_cutoff_frac: float = 0.8  # stop generating NEW local updates after this fraction of
                                      # num_ticks, leaving a quiescent "settle" tail so contact
                                      # opportunities can actually finish propagating everything
                                      # that was created -- without this, convergence can never
                                      # be observed because new content keeps appearing until the
                                      # last tick (caught during initial test runs; see experiments.py)

    initial_battery: float = 0.8

    bandwidth_fn: Optional[ProfileFn] = None       # (tick, replica_idx, rng) -> kbps
    connectivity_fn: Optional[ProfileFn] = None    # (tick, replica_idx, rng) -> [0,1]
    charging_fn: Optional[Callable[[int, int, random.Random], bool]] = None


@dataclass
class Trace:
    config: ScenarioConfig
    replica_ids: List[str]
    bandwidth: Dict[str, List[float]]
    connectivity: Dict[str, List[float]]
    charging: Dict[str, List[bool]]
    updates: List[List[Update]]           # updates[tick] = list of Updates created this tick
    contacts: List[List[Tuple[str, str]]]  # contacts[tick] = list of (a, b) pairs in range


def _default_bandwidth(tick, idx, rng):
    return rng.uniform(50, 500)


def _default_connectivity(tick, idx, rng):
    return rng.uniform(0.4, 1.0)


def _default_charging(tick, idx, rng):
    return False


def generate_trace(config: ScenarioConfig) -> Trace:
    rng = random.Random(config.seed)
    replica_ids = [f"R{i}" for i in range(config.num_replicas)]

    bandwidth_fn = config.bandwidth_fn or _default_bandwidth
    connectivity_fn = config.connectivity_fn or _default_connectivity
    charging_fn = config.charging_fn or _default_charging

    bandwidth = {rid: [] for rid in replica_ids}
    connectivity = {rid: [] for rid in replica_ids}
    charging = {rid: [] for rid in replica_ids}
    updates_per_tick: List[List[Update]] = []
    contacts_per_tick: List[List[Tuple[str, str]]] = []
    seq_counters = {rid: 0 for rid in replica_ids}

    for tick in range(config.num_ticks):
        for idx, rid in enumerate(replica_ids):
            bandwidth[rid].append(bandwidth_fn(tick, idx, rng))
            connectivity[rid].append(connectivity_fn(tick, idx, rng))
            charging[rid].append(charging_fn(tick, idx, rng))

        tick_urgent_prob = config.urgent_prob_fn(tick, rng) if config.urgent_prob_fn else config.urgent_prob
        tick_updates = []
        updates_active = tick < config.num_ticks * config.update_cutoff_frac
        for rid in replica_ids:
            if updates_active and rng.random() < config.update_prob:
                size_bytes = rng.uniform(*config.update_size_kb_range) * 1000.0
                if rng.random() < tick_urgent_prob:
                    urgency = config.urgent_value
                else:
                    urgency = rng.uniform(*config.routine_urgency_range)
                seq_counters[rid] += 1
                tick_updates.append(Update(rid, seq_counters[rid], size_bytes, tick, urgency))
        updates_per_tick.append(tick_updates)

        tick_contacts = []
        for i in range(len(replica_ids)):
            for j in range(i + 1, len(replica_ids)):
                if rng.random() < config.contact_prob:
                    tick_contacts.append((replica_ids[i], replica_ids[j]))
        contacts_per_tick.append(tick_contacts)

    return Trace(config, replica_ids, bandwidth, connectivity, charging,
                 updates_per_tick, contacts_per_tick)


# ---------------------------------------------------------------------------
# Replica + simulation result
# ---------------------------------------------------------------------------

class Replica:
    def __init__(self, rid: str, initial_battery: float):
        self.id = rid
        self.crdt = CRDTState()
        self.battery = initial_battery
        self.last_pushed: Dict[str, FrozenSet[Update]] = {}
        self.bytes_sent = 0.0
        self.transmissions = 0
        self.energy_used = 0.0
        self.decision_counts: Counter = Counter()

    def apply_tx(self, wire_bytes: float, energy_cost: float):
        self.bytes_sent += wire_bytes
        self.transmissions += 1
        self.energy_used += energy_cost
        self.battery = max(0.0, self.battery - energy_cost * BATTERY_ENERGY_SCALE)


@dataclass
class SimulationResult:
    scenario: str
    strategy: str
    total_bytes: float
    num_transmissions: int
    avg_sync_delay: float
    total_energy: float
    converged: bool
    decision_counts: Dict[str, int]
    bytes_over_time: List[float] = field(default_factory=list)
    battery_over_time: Dict[str, List[float]] = field(default_factory=dict)


def check_convergence(replicas: Dict[str, Replica]) -> bool:
    states = [r.crdt.elements for r in replicas.values()]
    if not states:
        return True
    first = states[0]
    return all(s == first for s in states[1:])


def _transmitted_elements_for_delta(raw_delta: set, receiver_known: set) -> set:
    """Applies the K-gate at the element level (not just the byte-count
    level) so what actually gets joined at the receiver is consistent
    with the Q_eff the controller reasoned about.
    """
    return {u for u in raw_delta if u not in receiver_known}


def run_simulation(trace: Trace, strategy, strategy_name: str) -> SimulationResult:
    cfg = trace.config
    replicas = {rid: Replica(rid, cfg.initial_battery) for rid in trace.replica_ids}

    first_seen: Dict[Tuple, int] = {}   # (update.uid, replica_id) -> tick first held
    all_created_updates: List[Update] = []

    bytes_over_time: List[float] = []
    battery_over_time: Dict[str, List[float]] = {rid: [] for rid in trace.replica_ids}
    decision_counts: Counter = Counter()

    for tick in range(cfg.num_ticks):
        # 1. local updates
        for u in trace.updates[tick]:
            replicas[u.origin_id].crdt.add_local(u)
            first_seen[(u.uid, u.origin_id)] = tick
            all_created_updates.append(u)

        # 2. passive battery drain / charging (environmental, strategy-independent
        #    in schedule, but battery LEVEL is strategy-dependent because active
        #    tx drain differs per strategy)
        for rid in trace.replica_ids:
            r = replicas[rid]
            if trace.charging[rid][tick]:
                r.battery = min(1.0, r.battery + CHARGE_RATE_PER_TICK)
            else:
                r.battery = max(0.0, r.battery - PASSIVE_DRAIN_PER_TICK)

        # 3. contact opportunities -> bidirectional sync attempts
        for (a, b) in trace.contacts[tick]:
            for sender_id, receiver_id in ((a, b), (b, a)):
                sender = replicas[sender_id]
                receiver = replicas[receiver_id]

                last_pushed = sender.last_pushed.get(receiver_id, frozenset())
                raw_delta = sender.crdt.elements - last_pushed
                raw_bytes = sum(u.size_bytes for u in raw_delta)
                if raw_bytes <= 0:
                    continue

                known_bytes = sum(u.size_bytes for u in raw_delta if u in receiver.crdt.elements)
                known_fraction = known_bytes / raw_bytes
                urgency = max((u.urgency for u in raw_delta), default=0.0)

                ctx = DecisionContext(
                    bandwidth_kbps=trace.bandwidth[sender_id][tick],
                    connectivity_quality=trace.connectivity[sender_id][tick],
                    energy=sender.battery,
                    charging=trace.charging[sender_id][tick],
                    raw_delta_bytes=raw_bytes,
                    receiver_known_fraction=known_fraction,
                    urgency=urgency,
                    tick=tick,
                )

                action = strategy.decide(ctx, (sender_id, receiver_id))
                decision_counts[action] += 1
                sender.decision_counts[action] += 1

                if action == SEND_FULL:
                    to_send = set(sender.crdt.elements)
                    new_to_receiver = to_send - receiver.crdt.elements
                    wire_bytes = sender.crdt.size_bytes()
                    energy = RADIO_WAKE_COST + wire_bytes * ENERGY_PER_BYTE
                    receiver.crdt.join(to_send)
                    sender.last_pushed[receiver_id] = sender.crdt.snapshot()
                    sender.apply_tx(wire_bytes, energy)
                    for u in new_to_receiver:
                        first_seen.setdefault((u.uid, receiver_id), tick)

                elif action == SEND:
                    to_send = _transmitted_elements_for_delta(raw_delta, receiver.crdt.elements)
                    wire_bytes = sum(u.size_bytes for u in to_send)
                    energy = RADIO_WAKE_COST + wire_bytes * ENERGY_PER_BYTE
                    receiver.crdt.join(to_send)
                    sender.last_pushed[receiver_id] = sender.crdt.snapshot()
                    sender.apply_tx(wire_bytes, energy)
                    for u in to_send:
                        first_seen.setdefault((u.uid, receiver_id), tick)

                elif action == COMPRESS:
                    to_send = _transmitted_elements_for_delta(raw_delta, receiver.crdt.elements)
                    raw_payload_bytes = sum(u.size_bytes for u in to_send)
                    wire_bytes = estimate_compressed_size(raw_payload_bytes)
                    energy = RADIO_WAKE_COST + wire_bytes * ENERGY_PER_BYTE + COMPRESS_CPU_COST
                    receiver.crdt.join(to_send)  # lossless: full content still delivered
                    sender.last_pushed[receiver_id] = sender.crdt.snapshot()
                    sender.apply_tx(wire_bytes, energy)
                    for u in to_send:
                        first_seen.setdefault((u.uid, receiver_id), tick)

                # AGGREGATE / DEFER / NOOP: no transmission, last_pushed unchanged,
                # buffer keeps growing -- always safe for a CRDT (join-idempotent).

        total_bytes_so_far = sum(r.bytes_sent for r in replicas.values())
        bytes_over_time.append(total_bytes_so_far)
        for rid in trace.replica_ids:
            battery_over_time[rid].append(replicas[rid].battery)

    # ---- metrics ----
    converged = check_convergence(replicas)
    total_bytes = sum(r.bytes_sent for r in replicas.values())
    total_energy = sum(r.energy_used for r in replicas.values())
    num_transmissions = sum(r.transmissions for r in replicas.values())

    delays = []
    for u in all_created_updates:
        for rid in trace.replica_ids:
            if rid == u.origin_id:
                continue
            seen_tick = first_seen.get((u.uid, rid))
            if seen_tick is None:
                # never delivered within the simulation horizon: use a
                # conservative lower-bound estimate, and note this is an
                # underestimate of true (open-ended) delay.
                seen_tick = cfg.num_ticks
            delays.append(seen_tick - u.created_tick)
    avg_delay = sum(delays) / len(delays) if delays else 0.0

    return SimulationResult(
        scenario=cfg.name,
        strategy=strategy_name,
        total_bytes=total_bytes,
        num_transmissions=num_transmissions,
        avg_sync_delay=avg_delay,
        total_energy=total_energy,
        converged=converged,
        decision_counts=dict(decision_counts),
        bytes_over_time=bytes_over_time,
        battery_over_time=battery_over_time,
    )
