"""
crdt.py — A simplified Delta-CRDT for the BW-deltaSync research prototype.

RESEARCH-HONESTY NOTE:
This module does NOT invent a new CRDT. It implements a textbook Grow-only
Set (GSet), exactly the running example used in:

    P.S. Almeida, A. Shoker, C. Baquero, "Delta State Replicated Data
    Types", JPDC 2018; and
    V. Enes, P.S. Almeida, C. Baquero, J. Leitao, "Efficient
    Synchronization of State-based CRDTs", ICDE 2019 (Fig. 2b).

For a GSet, the join operator is set union (commutative, associative,
idempotent -> Strong Eventual Consistency), and every element is
join-irreducible, so the *unique irredundant join decomposition* of a
state is simply the set of its individual elements:

    decompose(s) = { {e} | e in s }

which means the *minimal delta* between two states a and b (Enes et al.,
Sec. III-B, function Delta(a,b)) reduces to plain set difference:

    Delta(a, b) = a - b

This module implements exactly that (see `CRDTState.effective_delta_against`).
Nothing here claims to improve on that theory -- it is the simplest
faithful instance of it, chosen so the BW-deltaSync controller (in
controller.py) has a real, literature-grounded "Q_eff" to reason about.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, Iterable, Set


@dataclass(frozen=True)
class Update:
    """One immutable CRDT element (a single local edit/message/event).

    Using a GSet of these plays the role of a shared append-only log
    (e.g. a chat/notes feed) -- a natural stand-in for "mobile app data"
    without needing a more complex CRDT (map/counter/sequence) for what
    is fundamentally a protocol-adaptivity experiment, not a CRDT-design
    experiment.
    """

    origin_id: str
    seq: int
    size_bytes: float
    created_tick: int
    urgency: float

    @property
    def uid(self):
        return (self.origin_id, self.seq)


def estimate_compressed_size(size_bytes: float, ratio: float = 0.6) -> float:
    """A simple, deterministic stand-in for payload compression.

    Not a claim about any specific codec: `ratio` is the fraction of
    bytes remaining after compression (0.6 => 40% smaller). This is a
    modeling simplification appropriate for a research prototype, stated
    explicitly rather than presented as a validated compression model.
    """
    return size_bytes * ratio


class CRDTState:
    """A replica's local GSet state: elements : Set[Update]."""

    def __init__(self):
        self.elements: Set[Update] = set()

    def add_local(self, update: Update) -> None:
        """Local mutator (the GSet `add` operator, Shapiro et al. 2011)."""
        self.elements.add(update)

    def join(self, other_elements: Iterable[Update]) -> int:
        """CRDT merge = set union. Idempotent, commutative, associative.

        Returns the number of *genuinely new* elements absorbed (for
        logging), but callers must not depend on this for correctness --
        calling join() twice with the same input is always safe.
        """
        before = len(self.elements)
        self.elements |= set(other_elements)
        return len(self.elements) - before

    def size_bytes(self) -> float:
        return sum(u.size_bytes for u in self.elements)

    def effective_delta_against(self, known: FrozenSet[Update]) -> Set[Update]:
        """Delta(local_state, known) per Enes et al. Sec. III-B.

        For a GSet this is exactly set difference, because every element
        is its own join-irreducible decomposition.
        """
        return self.elements - known

    def snapshot(self) -> FrozenSet[Update]:
        return frozenset(self.elements)

    def __len__(self):
        return len(self.elements)
