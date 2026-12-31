"""Compression policies that wrap a scheduling strategy (plan section 1).

The wrapped strategy still decides WHEN to transmit. Whenever it answers SEND
or COMPRESS ("transmit now"), the policy alone picks the form:

  N  never compress
  A  always compress
  H  compress when the payload exceeds 64,000 bytes
  E  compress only when that costs strictly less energy

All other actions pass through unchanged. Nothing in the original modules is
modified; costs come from their constants.
"""
from controller import (BasicDeltaStrategy, FixedPeriodDeltaStrategy,
                        BWDeltaSyncController, BWDeltaSyncWithStalenessValve,
                        BasicDeltaCompressedStrategy, SEND, COMPRESS, compute_q_eff)
from crdt import estimate_compressed_size
from simulator import COMPRESS_CPU_COST, ENERGY_PER_BYTE

TRANSMIT_NOW = (SEND, COMPRESS)
LARGE_PAYLOAD_BYTES = 64_000.0


def energy_saving(payload_bytes, ratio=0.6, cpu=COMPRESS_CPU_COST):
    """Energy units saved by compressing one transmission (negative = loses)."""
    saved_bytes = payload_bytes - estimate_compressed_size(payload_bytes, ratio)
    return saved_bytes * ENERGY_PER_BYTE - cpu


def use_compression(policy, payload_bytes, ratio=0.6, cpu=COMPRESS_CPU_COST):
    if policy == "N":
        return False
    if policy == "A":
        return True
    if policy == "H":
        return payload_bytes > LARGE_PAYLOAD_BYTES
    if policy == "E":
        # tolerance: at exactly 6,250 bytes floating point leaves about 4e-16
        return energy_saving(payload_bytes, ratio, cpu) > 1e-9
    raise ValueError(policy)


class WithCompression:
    def __init__(self, scheduler, policy, ratio=0.6, cpu=COMPRESS_CPU_COST):
        self.ratio, self.cpu = ratio, cpu
        self.scheduler = scheduler
        self.policy = policy

    def decide(self, ctx, pair_key=None):
        action = self.scheduler.decide(ctx, pair_key)
        if action not in TRANSMIT_NOW:
            return action
        return COMPRESS if use_compression(
            self.policy, compute_q_eff(ctx), self.ratio, self.cpu) else SEND


SCHEDULERS = {
    "imm": BasicDeltaStrategy,
    "fix": lambda: FixedPeriodDeltaStrategy(period=5),
    "bw": lambda: BWDeltaSyncWithStalenessValve(t_max=30),
}


def core_configurations(ratio=0.6, cpu=COMPRESS_CPU_COST):
    # pass the same ratio and cpu to the simulator
    """The 12 core configurations of plan section 1: name -> factory."""
    configs = {f"{s}-{p}": (lambda s=s, p=p: WithCompression(SCHEDULERS[s](), p, ratio, cpu))
               for s in ("imm", "fix", "bw") for p in ("N", "A", "E")}
    configs["imm-H"] = lambda: BasicDeltaCompressedStrategy(size_threshold_bytes=LARGE_PAYLOAD_BYTES)
    configs["bw-orig"] = lambda: BWDeltaSyncWithStalenessValve(t_max=30)
    configs["bw-base-orig"] = BWDeltaSyncController
    return configs
