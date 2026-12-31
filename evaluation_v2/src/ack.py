"""Acknowledgement protocol of plan section 3.4 (pure functions, no simulator state).

A reply summarises what the receiver holds: for each origin, the highest
unbroken sequence number plus any updates held beyond a gap (exceptions).

Assumptions: the set only grows; (origin, seq) names one unchanging update;
merged data is durable before the reply is sent; replies are truthful.
"""
import random

HEADER_BYTES = 16
ENTRY_BYTES = 8          # per origin listed, and per exception


def summarize(uids):
    """{origin: (unbroken_prefix, frozenset_of_exceptions)}"""
    held = {}
    for origin, seq in uids:
        held.setdefault(origin, set()).add(seq)
    out = {}
    for origin, seqs in held.items():
        top = 0
        while top + 1 in seqs:
            top += 1
        out[origin] = (top, frozenset(s for s in seqs if s > top))
    return out


def expand(summary):
    """The set of (origin, seq) a summary asserts are held."""
    return {(o, s) for o, (top, extra) in summary.items()
            for s in [*range(1, top + 1), *extra]}


def absorb(knowledge, summary):
    """Union only, so duplicated or stale replies can never remove knowledge."""
    knowledge |= expand(summary)


def summary_bytes(summary):
    exceptions = sum(len(extra) for _, extra in summary.values())
    return HEADER_BYTES + ENTRY_BYTES * len(summary) + ENTRY_BYTES * exceptions


def reply_lost(seed, tick, sender, receiver, probability):
    """Same outcome for every strategy: depends only on the contact's identity."""
    return random.Random(f"ack:{seed}:{tick}:{sender}:{receiver}").random() < probability
