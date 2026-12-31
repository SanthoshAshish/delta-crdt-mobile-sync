"""
controller.py -- Decision engines for the BW-deltaSync research prototype.

RESEARCH-HONESTY NOTE: this file does not claim to invent Delta-CRDTs,
minimal-delta computation, batching, compression, or adaptive
synchronization -- each of those mechanisms is established prior work
(see the literature review earlier in this project). What is being
investigated here is a specific, simple, rule-based *combination* of six
runtime signals (bandwidth, network quality, energy, causally-filtered
delta size, urgency, and receiver knowledge) into one controller that
picks SEND / AGGREGATE / COMPRESS / DEFER. Three baseline strategies
(full-state, basic delta, fixed-period delta) are also implemented so
BW-deltaSync's marginal contribution can be measured, not assumed.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

# ---------------------------------------------------------------------------
# Action vocabulary
# ---------------------------------------------------------------------------

NOOP = "NOOP"
SEND = "SEND"
SEND_FULL = "SEND_FULL"       # only used by the Full-state baseline
AGGREGATE = "AGGREGATE"
COMPRESS = "COMPRESS"
DEFER = "DEFER"

TRANSMITTING_ACTIONS = {SEND, SEND_FULL, COMPRESS}


@dataclass
class DecisionContext:
    """Everything a strategy needs to decide, for one (sender, receiver)
    sync opportunity at one simulation tick.
    """

    bandwidth_kbps: float          # B  (raw, will be normalized internally)
    connectivity_quality: float    # C  in [0, 1]
    energy: float                  # E  in [0, 1] (battery fraction)
    charging: bool
    raw_delta_bytes: float         # size of sender's un-filtered pending delta
    receiver_known_fraction: float # fraction of raw_delta already known to receiver (K)
    urgency: float                 # U  in [0, 1]
    tick: int = None               # current simulation tick (used only by the staleness-valve variant)

    # Config (kept on the context so every strategy sees the same knobs)
    bandwidth_ref_kbps: float = 500.0
    q_max_bytes: float = 64_000.0


def normalize_bandwidth(bandwidth_kbps: float, bandwidth_ref_kbps: float) -> float:
    return max(0.0, min(bandwidth_kbps / bandwidth_ref_kbps, 1.0))


def compute_q_eff(ctx: DecisionContext) -> float:
    """Q_eff = raw_delta_size x (1 - receiver_known_fraction).

    This is the K-gate: causal/replica knowledge is applied BEFORE any
    resource scoring happens, exactly mirroring Enes et al.'s
    Delta(a,b) / RR optimization -- it is a precondition, not a sixth
    weighted term.
    """
    frac_known = max(0.0, min(ctx.receiver_known_fraction, 1.0))
    return max(0.0, ctx.raw_delta_bytes * (1.0 - frac_known))


# ---------------------------------------------------------------------------
# BW-deltaSync
# ---------------------------------------------------------------------------

class BWDeltaSyncController:
    """The proposed adaptive multi-signal controller.

    A = 0.4*B_norm + 0.3*C + 0.3*E
    P = 0.6*U + 0.4*Q_norm
    theta_A = theta_P = 0.5
    """

    W_B, W_C, W_E = 0.4, 0.3, 0.3
    W_U, W_Q = 0.6, 0.4
    THETA_A = 0.5
    THETA_P = 0.5
    U_CRITICAL = 0.9
    E_CRITICAL = 0.05
    Q_NORM_BACKLOG_LIMIT = 0.7

    def __init__(self, w_b=None, w_c=None, w_e=None, w_u=None, w_q=None,
                 theta_a=None, theta_p=None):
        """Purely mechanical parametrization for sensitivity analysis --
        every argument defaults to the exact class-level constant above
        (i.e. omitting all arguments reproduces the literal spec's
        behavior identically). No decision logic is changed here.
        """
        if w_b is not None: self.W_B = w_b
        if w_c is not None: self.W_C = w_c
        if w_e is not None: self.W_E = w_e
        if w_u is not None: self.W_U = w_u
        if w_q is not None: self.W_Q = w_q
        if theta_a is not None: self.THETA_A = theta_a
        if theta_p is not None: self.THETA_P = theta_p

    def decide_verbose(self, ctx: DecisionContext) -> Dict:
        q_eff = compute_q_eff(ctx)

        if q_eff <= 0:
            return dict(action=NOOP, A=None, P=None, Q_norm=0.0, Q_eff=0.0,
                         reason="no novel content for receiver (K-gate)")

        b_norm = normalize_bandwidth(ctx.bandwidth_kbps, ctx.bandwidth_ref_kbps)
        q_norm = max(0.0, min(q_eff / ctx.q_max_bytes, 1.0))

        A = self.W_B * b_norm + self.W_C * ctx.connectivity_quality + self.W_E * ctx.energy
        P = self.W_U * ctx.urgency + self.W_Q * q_norm

        # --- base quadrant ---
        if A >= self.THETA_A and P >= self.THETA_P:
            action = SEND
        elif A >= self.THETA_A and P < self.THETA_P:
            action = AGGREGATE
        elif A < self.THETA_A and P >= self.THETA_P:
            action = COMPRESS
        else:
            action = DEFER
        reason = "base quadrant"

        # --- override 4: don't aggregate indefinitely on a big backlog ---
        if action == AGGREGATE and q_norm > self.Q_NORM_BACKLOG_LIMIT:
            action = SEND  # A >= theta_A is guaranteed inside AGGREGATE quadrant
            reason = "backlog override (Q_norm > 0.7)"

        # --- override 2: urgency ---
        if ctx.urgency >= self.U_CRITICAL:
            action = SEND if b_norm >= self.THETA_A else COMPRESS
            reason = "urgency override (U >= 0.9)"

        # --- override 3: critical energy, not charging ---
        if ctx.energy < self.E_CRITICAL and not ctx.charging and action == SEND:
            action = COMPRESS if P >= self.THETA_P else DEFER
            reason = "critical-energy override (E < 0.05, not charging)"

        return dict(action=action, A=A, P=P, Q_norm=q_norm, Q_eff=q_eff, reason=reason)

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        return self.decide_verbose(ctx)["action"]


class BWDeltaSyncWithStalenessValve(BWDeltaSyncController):
    """A labeled EXTENSION of BW-deltaSync -- NOT part of the literal
    protocol spec that was given for implementation.

    Testing the literal spec (BWDeltaSyncController above) showed that
    AGGREGATE/DEFER have no built-in timeout: a pair with a small,
    low-urgency, well-conditioned residual delta can be re-scored as
    AGGREGATE every single contact opportunity, forever, because it
    never crosses P >= theta_P and never crosses the Q_norm > 0.7
    backlog-override threshold either. In experiments this produced
    non-convergence within the simulation horizon even in the most
    favorable scenario (stable_good).

    This subclass adds exactly one more override -- a per-(sender,
    receiver) staleness timer -- so that a pending, non-empty delta is
    never withheld for more than `t_max` ticks, regardless of A/P.
    It is reported SEPARATELY from the literal-spec results so the
    bytes/energy-vs-bounded-staleness tradeoff this introduces is
    visible rather than silently baked in.
    """

    def __init__(self, t_max: int = 30, w_b=None, w_c=None, w_e=None, w_u=None,
                 w_q=None, theta_a=None, theta_p=None):
        super().__init__(w_b=w_b, w_c=w_c, w_e=w_e, w_u=w_u, w_q=w_q,
                          theta_a=theta_a, theta_p=theta_p)
        self.t_max = t_max
        self._last_tx_tick: Dict[Tuple[str, str], int] = {}

    def decide_verbose(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> Dict:
        result = super().decide_verbose(ctx)
        tick = ctx.tick if ctx.tick is not None else 0

        if result["action"] not in (NOOP,):
            last_tx = self._last_tx_tick.get(pair_key, -10**9)
            idle = tick - last_tx
            if result["action"] in (AGGREGATE, DEFER) and idle > self.t_max:
                b_norm = normalize_bandwidth(ctx.bandwidth_kbps, ctx.bandwidth_ref_kbps)
                result = dict(result)
                result["action"] = SEND if b_norm >= self.THETA_A else COMPRESS
                result["reason"] = f"staleness override (idle={idle} > t_max={self.t_max})"
            if result["action"] in TRANSMITTING_ACTIONS:
                self._last_tx_tick[pair_key] = tick

        return result

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        return self.decide_verbose(ctx, pair_key)["action"]


# ---------------------------------------------------------------------------
# Baselines
# ---------------------------------------------------------------------------

class FullStateStrategy:
    """Baseline 1: always ship the sender's ENTIRE local state.

    Ignores K entirely (classic state-based CRDT synchronization,
    Shapiro et al. 2011) -- included to quantify the cost such naivety
    incurs relative to any delta-aware approach.
    """

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        return SEND_FULL


class BasicDeltaStrategy:
    """Baseline 2: plain delta-CRDT sync -- always send the minimal
    (K-filtered) delta immediately, with no resource-awareness at all.
    This represents "just use Enes et al.'s optimal deltas" with no
    scheduling policy on top.
    """

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        return SEND if compute_q_eff(ctx) > 0 else NOOP


class BasicDeltaCompressedStrategy:
    """Baseline 2b: identical to BasicDeltaStrategy -- same minimal
    K-filtered delta (compute_q_eff), sent immediately every
    opportunity, no urgency/network/energy inputs, no aggregation, no
    deferral -- EXCEPT: if the (uncompressed) delta size exceeds a
    fixed byte threshold, it is compressed using the exact same
    mechanism BW-deltaSync uses (the COMPRESS action, which the
    simulator executes via crdt.estimate_compressed_size with the same
    default ratio, and the same COMPRESS_CPU_COST energy term).

    CLARIFICATION ON "the same compression threshold": BW-deltaSync's
    COMPRESS action is triggered by resource CONDITIONS (A < theta_A
    and P >= theta_P), not by delta size alone -- there is no
    standalone "compress if delta > X bytes" rule in its spec. The only
    fixed byte-size constant BW-deltaSync actually defines is
    q_max_bytes (DecisionContext default: 64,000 bytes), used to
    normalize Q_eff into Q_norm. That constant is reused here as the
    threshold, since it's the only size reference that exists to reuse.
    This baseline exists specifically to separate "savings from having
    compression available" from "savings from adaptive scheduling."
    """

    def __init__(self, size_threshold_bytes: float = 64_000.0):
        self.size_threshold_bytes = size_threshold_bytes

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        q_eff = compute_q_eff(ctx)
        if q_eff <= 0:
            return NOOP
        return COMPRESS if q_eff > self.size_threshold_bytes else SEND


class FixedPeriodDeltaStrategy:
    """Baseline 3: minimal delta, but only actually attempted every
    `period` ticks per (sender, receiver) pair -- naive periodic
    batching with no adaptivity to conditions (cf. the "periodically"
    trigger in Enes et al.'s Algorithm 1, or PS-CRDTs' developer-driven
    `save()` batching, but on a fixed clock instead of an adaptive one).
    """

    def __init__(self, period: int = 5):
        self.period = period
        self._counters: Dict[Tuple[str, str], int] = {}

    def decide(self, ctx: DecisionContext, pair_key: Tuple[str, str] = None) -> str:
        tick_count = self._counters.get(pair_key, 0)
        self._counters[pair_key] = tick_count + 1
        due = (tick_count % self.period) == 0
        if not due:
            return AGGREGATE  # buffering, waiting for its scheduled tick
        return SEND if compute_q_eff(ctx) > 0 else NOOP
