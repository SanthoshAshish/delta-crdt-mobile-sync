"""Tests of the acknowledgement protocol. Seeds 1-5 check correctness only.

Run:  python test_acknowledgements.py   Writes to output/tests/.
"""
import csv
import hashlib
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
OUT = os.path.join(HERE, "output", "tests")
sys.path.insert(0, SRC)

import ack as A                  # noqa: E402
import compression as Z          # noqa: E402
import controller as C           # noqa: E402
import experiments as E          # noqa: E402
import lifecycle_sim as L        # noqa: E402
import simulator as S            # noqa: E402
from crdt import Update          # noqa: E402

FAILED = []
SIZE = 1000.0


def check(label, ok):
    print(f"{'PASS' if ok else 'FAIL'}  {label}")
    if not ok:
        FAILED.append(label)


def trace(ticks, updates=(), contacts=(), charging=None, battery=0.9, ids=("R0", "R1")):
    """updates: (tick, origin). contacts: (tick, a, b). charging: {replica: ticks}."""
    ids, charging = list(ids), charging or {}
    cfg = S.ScenarioConfig(name="unit", num_replicas=len(ids), num_ticks=ticks, seed=0,
                           initial_battery=battery)
    ups, seq = [[] for _ in range(ticks)], {r: 0 for r in ids}
    for t, origin in updates:
        seq[origin] += 1
        ups[t].append(Update(origin, seq[origin], SIZE, t, 0.95))
    return S.Trace(cfg, ids, {r: [500.0] * ticks for r in ids}, {r: [1.0] * ticks for r in ids},
                   {r: [t in charging.get(r, ()) for t in range(ticks)] for r in ids}, ups,
                   [[(a, b) for t2, a, b in contacts if t2 == t] for t in range(ticks)])


def run(tr, strategy=None, **kw):
    kw.setdefault("knowledge", "ack")
    return L.run(tr, strategy or C.BasicDeltaStrategy(), **kw)


def sends(detail, a, b):
    """{tick: sorted sequence numbers} for data sent a -> b."""
    return {e[0]: sorted(s for _, s in e[5]) for e in detail["events"] if e[1:3] == (a, b)}


def contacts(*ticks):
    return [(t, "R0", "R1") for t in ticks]


# --- 1. out of order ---
s = A.summarize([("R0", 3)])
check("summary of only update 3: prefix 0, exception 3", s == {"R0": (0, frozenset({3}))}
      and A.expand(s) == {("R0", 3)} and A.summary_bytes(s) == 16 + 8 + 8)
s = A.summarize([("R0", 1), ("R0", 2), ("R0", 3)])
check("after 1 and 2 arrive it compacts to prefix 3",
      s == {"R0": (3, frozenset())} and A.summary_bytes(s) == 24)

three = [(0, "R0")] * 3


def give_only_third(tick, replicas, on):
    if tick == 0:
        replicas["R1"].crdt.add_local(next(u for u in replicas["R0"].crdt.elements if u.seq == 3))


known = {}
res, det = run(trace(4, three, contacts(1, 3)), C.FixedPeriodDeltaStrategy(period=1),
               observer=give_only_third, reply_arrivals=lambda t, a, b: [t + 1],
               knowledge_observer=lambda t, b, r: known.update({t: set(b["R0", "R1"])}))
check("simulator: a receiver holding only update 3 is still sent all three (sender cannot know)",
      sends(det, "R0", "R1") == {1: [1, 2, 3]} and known[2] == {("R0", 1), ("R0", 2), ("R0", 3)})

# --- 2 and 4. lost reply, then duplicate data ---
one = [(0, "R0")]


def forward(detail):
    """Data bytes sent R0 -> R1."""
    return SIZE * sum(len(x) for x in sends(detail, "R0", "R1").values())


def lose_first(t, a, b):
    return [] if (t, a) == (0, "R0") else [t + 1]


states = []
res, det = run(trace(4, one, contacts(0, 2)), reply_arrivals=lose_first,
               observer=lambda t, r, on: states.append(len(r["R1"].crdt)))
check("lost reply: data stays pending and is resent",
      sends(det, "R0", "R1") == {0: [1], 2: [1]} and res["replies_lost"] == 1)
check("duplicate data: state unchanged, delivered once, cost counted twice",
      states == [1, 1, 1, 1] and res["delivered_pairs"] == 1 and forward(det) == 2 * SIZE
      and det["believed"]["R0", "R1"] == {("R0", 1)})

# primary mode: a peer that sent an update is known to hold it, so nothing goes back
res, det = run(trace(6, one, contacts(0, 2, 4)))
check("primary mode: no data is sent back to the peer it came from",
      sends(det, "R0", "R1") == {0: [1]} and sends(det, "R1", "R0") == {}
      and res["redundant_receptions"] == 0 and det["believed"]["R1", "R0"] == {("R0", 1)})
# ablation without that inference
res, det = run(trace(6, one, contacts(0, 2, 4)), ack=L.AckSettings(infer_from_data=False))
check("return leg: the receiver echoes the update once, then both sides know",
      sends(det, "R0", "R1") == {0: [1]} and sends(det, "R1", "R0") == {0: [1]}
      and res["redundant_receptions"] == 1)

# --- 3. duplicate and stale replies ---
k = set()
A.absorb(k, A.summarize([("R0", 1), ("R0", 2)]))
A.absorb(k, A.summarize([("R0", 1)]))
A.absorb(k, A.summarize([("R0", 1)]))
check("stale and duplicate summaries never shrink knowledge", k == {("R0", 1), ("R0", 2)})
sizes = []
res, det = run(trace(12, [(0, "R0"), (2, "R0")], contacts(0, 2, 6, 9)),
               reply_arrivals=lambda t, a, b: [t + 1, t + 7] if t == 0 else [t + 1],
               knowledge_observer=lambda t, b, r: sizes.append(len(b["R0", "R1"])))
check("a stale duplicate arriving late leaves knowledge intact and causes no resend",
      sends(det, "R0", "R1") == {0: [1], 2: [2]} and sizes == sorted(sizes) and sizes[-1] == 2)

# --- 5. delayed reply ---
seen = {}
res, det = run(trace(8, one, contacts(0, 2, 4, 5)), ack=L.AckSettings(delay=5),
               knowledge_observer=lambda t, b, r: seen.update({t: len(b["R0", "R1"])}))
check("delay 5: unused before tick 5, resent meanwhile, used at tick 5",
      sends(det, "R0", "R1") == {0: [1], 2: [1], 4: [1]} and seen[4] == 0 and seen[5] == 1)

# --- 6. power cycles ---
cost = (5.0 + 0.0008 * SIZE) * 0.0004
# sender has battery for exactly one send, so it is off when the reply arrives
res, det = run(trace(8, one, contacts(0, 5), charging={"R0": range(3, 8)},
                     battery=cost + 0.0004), ack=L.AckSettings(delay=1))
check("reply to a powered-off sender is lost; after restart the data is resent",
      res["replies_lost"] == 1 and sends(det, "R0", "R1") == {0: [1], 5: [1]}
      and res["delivered_pairs"] == 1 and res["restarts"] == 1)

snap = {}


def kill_receiver(tick, replicas, on):
    snap[tick] = (on["R1"], len(replicas["R1"].crdt))
    if tick == 2:
        replicas["R1"].battery = 0.0


res, det = run(trace(10, one, contacts(0, 2, 8), charging={"R1": range(5, 10)}),
               observer=kill_receiver)
check("receiver power cycle: data and the sender's knowledge intact, nothing resent",
      snap[3] == (False, 1) and snap[8] == (True, 1) and sends(det, "R0", "R1") == {0: [1]}
      and det["believed"]["R0", "R1"] == {("R0", 1)})

ticks_on = {}
res, det = run(trace(12, [(0, "R0"), (8, "R0")], contacts(0, 10), battery=0.0004 + cost,
                     charging={"R0": range(3, 12), "R1": range(3, 12)}),
               observer=lambda t, r, on: ticks_on.update({t: (on["R0"], len(r["R0"].crdt))}))
check("sender power cycle: state kept, next update gets number 2, only it is sent",
      not ticks_on[1][0] and ticks_on[1][1] == 1 and [u.seq for u in det["accepted"]] == [1, 2]
      and sends(det, "R0", "R1")[10] == [1, 2])

res, det = run(trace(8, [(0, "R0"), (2, "R0"), (6, "R0")], contacts(7), battery=0.0005,
                     charging={"R0": range(4, 8), "R1": range(4, 8)}))
check("dropped updates use no sequence number (1, 2 ... without gaps)",
      res["dropped"] >= 1 and [u.seq for u in det["accepted"]]
      == list(range(1, res["accepted"] + 1)))

# --- 7. overhead ---
res, det = run(trace(2, one, contacts(0)))
reply = 24           # header 16 + one origin 8; one message and one reply
check("overhead by hand: one 24-byte reply; totals and energy match",
      res["reply_bytes"] == reply and res["data_bytes"] == SIZE
      and res["total_bytes"] == SIZE + reply
      and abs(res["total_energy"] - (5.0 + 0.0008 * SIZE + 0.0008 * reply)) < 1e-12)
res, det = run(trace(2, one, contacts(0)), ack=L.AckSettings(wake_cost=5.0, data_header=16.0))
check("with full wake cost and 16-byte data headers",
      res["data_bytes"] == SIZE + 16 and abs(
          res["total_energy"] - (10.0 + 0.0008 * (SIZE + 16) + 0.0008 * reply)) < 1e-12)
# receiver keeps just enough to merge but not to reply
low = trace(2, one, contacts(0), battery=0.0004 + 1e-6, charging={"R0": range(2)})
res, det = run(low)
check("receiver that cannot afford the reply still merges, and sends none",
      res["delivered_pairs"] == 1 and res["replies"] == 0 and res["replies_unaffordable"] == 1)


# --- 8. no hidden access ---
def probe(tamper):
    ctxs = []

    class Rec(C.FixedPeriodDeltaStrategy):
        def decide(self, c, pair_key=None):
            if pair_key == ("R0", "R1"):
                ctxs.append((c.tick, c.raw_delta_bytes, c.receiver_known_fraction, c.urgency))
            return super().decide(c, pair_key)

    def inject(tick, replicas, on):
        if tamper and tick == 1:
            replicas["R1"].crdt.join(replicas["R0"].crdt.elements)

    _, d = run(trace(5, [(0, "R0"), (1, "R0")], contacts(0, 3)), Rec(period=1), observer=inject)
    return ctxs, sends(d, "R0", "R1")


check("secretly changing the receiver changes neither the sender's inputs nor its payload",
      probe(False) == probe(True) and probe(True)[1][3] == [2])

# --- 9. safety invariant and totals on full development runs ---
settings = {"primary": L.AckSettings(), "loss10": L.AckSettings(loss=0.1),
            "loss30": L.AckSettings(loss=0.3), "delay5": L.AckSettings(delay=5),
            "wake": L.AckSettings(wake_cost=5.0), "header": L.AckSettings(data_header=16.0),
            "no_infer": L.AckSettings(infer_from_data=False)}
traces = {c.name: S.generate_trace(c) for c in E.SCENARIOS}
bad = {k: [] for k in ("safety", "energy", "bytes", "ledger", "pairs")}
rows, runs = [], 0
for scenario, tr in traces.items():
    for name, factory in Z.core_configurations().items():
        for label, st in settings.items():
            for shutdown in (True, False):
                where = (scenario, name, label, shutdown)

                def safe(tick, believed, replicas):
                    held = {r: {u.uid for u in x.crdt.elements} for r, x in replicas.items()}
                    if any(not k <= held[b] for (_, b), k in believed.items()):
                        bad["safety"].append(where)

                r, d = L.run(tr, factory(), knowledge="ack", ack=st, shutdown=shutdown,
                             knowledge_observer=safe)
                runs += 1
                wake = st.wake_cost * r["replies"]
                if abs(5 * r["transmissions"] + 0.0008 * r["total_bytes"] + 2 * r["compressed"]
                       + wake - r["total_energy"]) > 1e-6:
                    bad["energy"].append(where)
                if r["data_bytes"] + r["reply_bytes"] != r["total_bytes"]:
                    bad["bytes"].append(where)
                for rid, rep in d["replicas"].items():
                    led = d["ledger"][rid]
                    if abs(tr.config.initial_battery + led["charged"] - led["passive"]
                           - led["radio"] - rep.battery) > 1e-9:
                        bad["ledger"].append(where)
                if r["dropped_pairs"] + r["delivered_pairs"] + r["pending_pairs"] != r["offered_pairs"]:
                    bad["pairs"].append(where)
                if label == "primary" and shutdown:
                    rows.append(dict(scenario=scenario, config=name, seed=tr.config.seed, **r))
for key, text in [("safety", "believed knowledge is a subset of the truth at every tick"),
                  ("energy", "energy identity including replies"),
                  ("bytes", "data + reply = total bytes"),
                  ("ledger", "battery ledger balances"),
                  ("pairs", "dropped + delivered + pending = offered pairs")]:
    check(f"{text} ({runs} runs)", not bad[key])
    if bad[key]:
        print("      ", bad[key][:3])

# --- 10. same results whatever order Python iterates sets in ---
probe_code = ("import sys; sys.path.insert(0, sys.argv[1]);"
              "import compression as Z, experiments as E, lifecycle_sim as L, simulator as S;"
              "print([sorted(L.run(S.generate_trace(c), f(), knowledge='ack',"
              " ack=L.AckSettings(loss=0.3))[0].items())"
              " for c in E.SCENARIOS for f in Z.core_configurations().values()])")
digests = {hashlib.sha256(subprocess.run(
    [sys.executable, "-B", "-c", probe_code, SRC], capture_output=True, check=True,
    env=dict(os.environ, PYTHONHASHSEED=seed)).stdout).hexdigest() for seed in ("1", "2", "3")}
check("bit-identical under three set orderings (60 runs each, 30% loss)", len(digests) == 1)

os.makedirs(OUT, exist_ok=True)
with open(os.path.join(OUT, "dev_ack_seeds1-5.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
print("info  primary setting: largest exception list in any reply:",
      max(r["max_exceptions"] for r in rows),
      f"| reply share of bytes {min(r['reply_bytes'] / r['total_bytes'] for r in rows):.4%}"
      f" to {max(r['reply_bytes'] / r['total_bytes'] for r in rows):.4%}")
print("GATE PASSED" if not FAILED else f"GATE FAILED: {len(FAILED)} check(s)")
sys.exit(1 if FAILED else 0)
