"""Per-update deadline variant (plan section 3.3). Replaces T_max; controller.py is unchanged.

Fires at a contact when the oldest pending update has been held by the sender
for more than `deadline` ticks (strictly) and the base controller, after its
overrides, says AGGREGATE or DEFER. It keeps no state of its own: the
simulator supplies ctx.oldest_pending_age.

Pending means what the sender would transmit: in exact-knowledge mode the
updates the receiver lacks; otherwise those not yet sent (limited) or not yet
known to be held (acknowledgement). It does not bound end-to-end delivery.
"""
from compression import WithCompression
from controller import (BWDeltaSyncController, AGGREGATE, DEFER, SEND, COMPRESS,
                        normalize_bandwidth)


class BWDeltaSyncWithDeadline(BWDeltaSyncController):
    def __init__(self, deadline=30, **kwargs):
        super().__init__(**kwargs)
        self.deadline = deadline

    def decide(self, ctx, pair_key=None):
        action = super().decide(ctx, pair_key)
        if action in (AGGREGATE, DEFER) and ctx.oldest_pending_age > self.deadline:
            fast = normalize_bandwidth(ctx.bandwidth_kbps, ctx.bandwidth_ref_kbps) >= self.THETA_A
            return SEND if fast else COMPRESS
        return action


def configurations():
    configs = {f"dl-{p}": (lambda p=p: WithCompression(BWDeltaSyncWithDeadline(), p))
               for p in "NAE"}
    configs["dl-orig"] = BWDeltaSyncWithDeadline
    return configs
