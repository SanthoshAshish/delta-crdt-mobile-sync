"""simulator.py with a battery-exhaustion lifecycle and update accounting.

Differences from the original run_simulation, all from plan section 3.2:
  * a replica is ON or OFF. ON -> OFF when its battery reaches 0; OFF -> ON
    when it is at least RESTART_LEVEL after the charging step;
  * an OFF replica creates, sends, receives and merges nothing, and (being
    powered off) has no passive drain. Its stored state persists;
  * a transmission needs battery for its whole cost. A blocked one changes no
    snapshot, staleness timer or period counter;
  * updates offered to an OFF origin are dropped and counted.

With shutdown=False there are no power states and no blocking, which
reproduces the original simulator exactly. knowledge="limited" is the
original receiver-knowledge experiment, in which data is also sent back to the
peer it came from; "limited-infer" is the same without that.

knowledge="ack" (plan section 3.4): the sender learns what a peer holds only
from that peer's replies (see ack.py) and, by default, from the data the peer
sends: a peer that sent an update holds it. AckSettings(infer_from_data=False)
is the ablation without that (it sends data back). Choices made here:
  * a reply sent at tick t arrives at t + delay, after that tick's power check
    and before its contacts; a powered-off sender loses it;
  * data headers (sensitivity only) are added before compression and are not
    shown to the controller.

Sequence numbers are assigned on acceptance, so a dropped update leaves no gap.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from math import fsum

import ack as A
from controller import DecisionContext, SEND, SEND_FULL, COMPRESS
from crdt import estimate_compressed_size
from simulator import (Replica, RADIO_WAKE_COST, ENERGY_PER_BYTE, COMPRESS_CPU_COST,
                       BATTERY_ENERGY_SCALE, PASSIVE_DRAIN_PER_TICK, CHARGE_RATE_PER_TICK)

RESTART_LEVEL = 0.02
EPS = 1e-12
DEADLINE = 30          # DR30: delivered within this many ticks of creation
DELAY_CAP = 60


@dataclass(frozen=True)
class AckSettings:
    delay: int = 1            # ticks, at least 1
    loss: float = 0.0
    wake_cost: float = 0.0    # extra energy per reply
    data_header: float = 0.0  # bytes per update in a data message
    infer_from_data: bool = True


def next_power_state(on, battery):
    """The single restart rule, used everywhere."""
    if battery <= EPS:
        return False
    if battery >= RESTART_LEVEL - EPS:
        return True
    return on


def _scheduler_state(strategy):
    """The per-direction dict a strategy updates when it decides, if any."""
    inner = getattr(strategy, "scheduler", strategy)
    for name in ("_last_tx_tick", "_counters"):
        if hasattr(inner, name):
            return getattr(inner, name)
    return None


def run(trace, strategy, *, shutdown=True, drain_scale=1.0, knowledge="exact",
        ratio=0.6, cpu=COMPRESS_CPU_COST,
        ack=AckSettings(), reply_arrivals=None, observer=None, knowledge_observer=None):
    """reply_arrivals(tick, sender, receiver) -> arrival ticks; used by tests."""
    assert knowledge in ("exact", "limited", "limited-infer", "ack")
    assert ack.delay >= 1
    cfg = trace.config
    ids = trace.replica_ids
    replicas = {r: Replica(r, cfg.initial_battery) for r in ids}
    on = {r: (not shutdown) or cfg.initial_battery > EPS for r in ids}
    first_seen, accepted, offered = {}, [], []
    decisions = Counter()
    ledger = {r: dict(passive=0.0, charged=0.0, radio=0.0) for r in ids}
    events = []                       # (tick, sender, receiver, energy, action)
    blocked = shutdowns = restarts = uptime = redundant_receptions = 0
    first_shutdown = None
    issued = Counter()                # origin -> last sequence number used
    believed = {(a, b): set() for a in ids for b in ids if a != b}
    inbox = {}                        # arrival tick -> [(sender, peer, summary)]
    replies = reply_bytes = replies_unaffordable = replies_lost = 0
    max_exceptions = 0

    if reply_arrivals is None:
        def reply_arrivals(tick, sender, receiver):
            if A.reply_lost(cfg.seed, tick, sender, receiver, ack.loss):
                return []
            return [tick + ack.delay]

    def set_power(rid, tick):
        nonlocal shutdowns, restarts, first_shutdown
        if not shutdown:
            return
        r = replicas[rid]
        if r.battery <= EPS:
            r.battery = 0.0
        new = next_power_state(on[rid], r.battery)
        if on[rid] and not new:
            shutdowns += 1
            first_shutdown = tick if first_shutdown is None else first_shutdown
        elif new and not on[rid]:
            restarts += 1
        on[rid] = new

    for tick in range(cfg.num_ticks):
        # 1. local updates (power state from the end of the previous tick)
        for u in trace.updates[tick]:
            offered.append(u)
            if on[u.origin_id]:
                issued[u.origin_id] += 1
                u = replace(u, seq=issued[u.origin_id])
                accepted.append(u)
                replicas[u.origin_id].crdt.add_local(u)
                first_seen[(u.uid, u.origin_id)] = tick

        # 2. passive drain or charge, then the power-state check
        for rid in ids:
            r, before = replicas[rid], replicas[rid].battery
            if trace.charging[rid][tick]:
                r.battery = min(1.0, r.battery + CHARGE_RATE_PER_TICK)
                ledger[rid]["charged"] += r.battery - before
            elif on[rid]:
                r.battery = max(0.0, r.battery - PASSIVE_DRAIN_PER_TICK)
                ledger[rid]["passive"] += before - r.battery
            set_power(rid, tick)

        # replies arriving now; a powered-off sender loses them
        for s_id, peer, summary in inbox.pop(tick, []):
            if on[s_id]:
                A.absorb(believed[s_id, peer], summary)
            else:
                replies_lost += 1

        # 3. contacts
        for a, b in trace.contacts[tick]:
            for s_id, r_id in ((a, b), (b, a)):
                if not (on[s_id] and on[r_id]):
                    continue          # no contact: no decision, no counters
                sender, receiver = replicas[s_id], replicas[r_id]
                pair = (s_id, r_id)
                if knowledge == "ack":
                    raw = {u for u in sender.crdt.elements if u.uid not in believed[pair]}
                else:
                    raw = sender.crdt.elements - sender.last_pushed.get(r_id, frozenset())
                    if knowledge == "limited-infer":
                        raw = {u for u in raw if u.uid not in believed[pair]}
                # fsum: the result must not depend on set iteration order
                raw_bytes = fsum(u.size_bytes for u in raw)
                if raw_bytes <= 0:
                    continue
                known = 0.0
                if knowledge == "exact":
                    known = fsum(u.size_bytes for u in raw
                                if u in receiver.crdt.elements) / raw_bytes
                ctx = DecisionContext(
                    bandwidth_kbps=trace.bandwidth[s_id][tick],
                    connectivity_quality=trace.connectivity[s_id][tick],
                    energy=sender.battery, charging=trace.charging[s_id][tick],
                    raw_delta_bytes=raw_bytes, receiver_known_fraction=known,
                    urgency=max((u.urgency for u in raw), default=0.0), tick=tick)

                # for the deadline variant: age of the oldest update still to be sent
                ctx.oldest_pending_age = max(
                    (tick - first_seen.get((u.uid, s_id), tick) for u in raw
                     if knowledge != "exact" or u not in receiver.crdt.elements), default=0)

                state = _scheduler_state(strategy)
                had, old = (pair in state, state.get(pair)) if state is not None else (False, None)
                action = strategy.decide(ctx, pair)

                if action not in (SEND, SEND_FULL, COMPRESS):
                    decisions[action] += 1
                    continue

                if action == SEND_FULL:
                    payload = set(sender.crdt.elements)
                else:
                    payload = ({u for u in raw if u not in receiver.crdt.elements}
                               if knowledge == "exact" else set(raw))
                wire = fsum(u.size_bytes for u in payload)
                if knowledge == "ack":
                    wire += ack.data_header * len(payload)
                if action == COMPRESS:
                    wire = estimate_compressed_size(wire, ratio)
                energy = RADIO_WAKE_COST + wire * ENERGY_PER_BYTE
                if action == COMPRESS:
                    energy += cpu
                cost = energy * BATTERY_ENERGY_SCALE * drain_scale

                if shutdown and cost > sender.battery + EPS:
                    blocked += 1
                    if state is not None:
                        if had:
                            state[pair] = old
                        else:
                            state.pop(pair, None)
                    continue

                decisions[action] += 1
                redundant_receptions += len(payload & receiver.crdt.elements)
                for u in payload - receiver.crdt.elements:
                    first_seen.setdefault((u.uid, r_id), tick)
                receiver.crdt.join(payload)
                sender.last_pushed[r_id] = sender.crdt.snapshot()
                sender.bytes_sent += wire
                sender.transmissions += 1
                sender.energy_used += energy
                ledger[s_id]["radio"] += min(sender.battery, cost)
                sender.battery = max(0.0, sender.battery - cost)
                events.append((tick, s_id, r_id, energy, action,
                               frozenset(u.uid for u in payload)))
                set_power(s_id, tick)

                if knowledge == "limited-infer":
                    believed[r_id, s_id].update(u.uid for u in payload)
                if knowledge != "ack":
                    continue
                if ack.infer_from_data:
                    believed[r_id, s_id].update(u.uid for u in payload)
                summary = A.summarize(u.uid for u in receiver.crdt.elements)
                size = A.summary_bytes(summary)
                reply_energy = ack.wake_cost + size * ENERGY_PER_BYTE
                reply_cost = reply_energy * BATTERY_ENERGY_SCALE * drain_scale
                if shutdown and reply_cost > receiver.battery + EPS:
                    replies_unaffordable += 1      # merged, but no reply
                    continue
                replies += 1
                reply_bytes += size
                max_exceptions = max(max_exceptions, sum(len(x) for _, x in summary.values()))
                receiver.energy_used += reply_energy
                ledger[r_id]["radio"] += min(receiver.battery, reply_cost)
                receiver.battery = max(0.0, receiver.battery - reply_cost)
                set_power(r_id, tick)
                arrivals = reply_arrivals(tick, s_id, r_id)
                replies_lost += not arrivals
                for when in arrivals:
                    assert when > tick
                    inbox.setdefault(when, []).append((s_id, r_id, summary))

        uptime += sum(on.values())
        if observer:
            observer(tick, replicas, dict(on))
        if knowledge_observer:
            knowledge_observer(tick, believed, replicas)

    # ---- accounting and metrics ----
    n = len(ids)
    pairs = [(u, r) for u in accepted for r in ids if r != u.origin_id]
    delivered = [(u, first_seen[u.uid, r] - u.created_tick) for u, r in pairs
                 if (u.uid, r) in first_seen]
    held_by_on = set().union(*[replicas[r].crdt.elements for r in ids if on[r]] or [set()])
    pending = [(u, r) for u, r in pairs if (u.uid, r) not in first_seen]
    stranded = sum(u not in held_by_on for u, _ in pending)
    offered_pairs = len(offered) * (n - 1)
    offered_bytes = sum(u.size_bytes for u in offered) * (n - 1)
    delivered_bytes = sum(u.size_bytes for u, _ in delivered)
    data_total = sum(r.bytes_sent for r in replicas.values())
    wire_total = data_total + reply_bytes
    # delivered, but the origin has not been told
    unacknowledged = (sum((u.uid, r) in first_seen and u.uid not in believed[u.origin_id, r]
                          for u, r in pairs) if knowledge == "ack" else 0)
    energy_total = sum(r.energy_used for r in replicas.values())
    states = [replicas[r].crdt.elements for r in ids]
    powered = [replicas[r].crdt.elements for r in ids if on[r]]
    in_time = [(u, d) for u, d in delivered if d <= DEADLINE]
    original_delays = [d for _, d in delivered] + [cfg.num_ticks - u.created_tick for u, _ in pending]

    result = dict(
        total_bytes=wire_total, total_energy=energy_total,
        data_bytes=data_total, reply_bytes=reply_bytes, replies=replies,
        replies_lost=replies_lost, replies_unaffordable=replies_unaffordable,
        max_exceptions=max_exceptions, unacknowledged_pairs=unacknowledged,
        transmissions=sum(r.transmissions for r in replicas.values()),
        compressed=decisions[COMPRESS], blocked=blocked,
        offered=len(offered), accepted=len(accepted), dropped=len(offered) - len(accepted),
        offered_pairs=offered_pairs, dropped_pairs=(len(offered) - len(accepted)) * (n - 1),
        delivered_pairs=len(delivered), pending_pairs=len(pending),
        pending_active=len(pending) - stranded, pending_stranded=stranded,
        redundant_receptions=redundant_receptions,
        dr30=len(in_time) / offered_pairs if offered_pairs else None,
        dr30_bytes=sum(u.size_bytes for u, _ in in_time) / offered_bytes if offered_bytes else None,
        final_delivery=len(delivered) / offered_pairs if offered_pairs else None,
        byte_cost=wire_total / delivered_bytes if delivered_bytes else None,
        energy_per_mb=energy_total / (delivered_bytes / 1e6) if delivered_bytes else None,
        delay_capped=((sum(min(d, DELAY_CAP) for _, d in delivered)
                       + DELAY_CAP * (offered_pairs - len(delivered))) / offered_pairs
                      if offered_pairs else None),
        original_delay=(sum(original_delays) / len(original_delays)) if original_delays else 0.0,
        converged_all=all(s == states[0] for s in states),
        converged_on=all(s == powered[0] for s in powered) if powered else None,
        shutdowns=shutdowns, restarts=restarts, first_shutdown=first_shutdown,
        uptime=uptime / (n * cfg.num_ticks),
    )
    detail = dict(decisions=decisions, events=events, ledger=ledger, replicas=replicas, on=on,
                  believed=believed, accepted=accepted)
    return result, detail
