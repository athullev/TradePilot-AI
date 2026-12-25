"""
Candidate geometry (spec D1).

P_i is boundary i in integer ticks, t_i its closed-bar index. s = sign(P1-P0),
q_i = s*(P_i - P0), L_i = |P_i - P_(i-1)|. Leg i's path envelope is the
closed (low, high) range of every bar between its two boundary bars. The
normalised path minimum uses lows when s=+1 and highs when s=-1.

A geometry may be a prefix: fewer observed boundaries than the template
needs. Predicates whose operands are missing return PENDING.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from ..records import ChildStatus, Range


@dataclass(frozen=True)
class ChildEvidence:
    """What the finer resolution shows inside one leg (depth 1)."""

    required: str                       # I, R, R3, I5, ZZ, FL, X
    status: ChildStatus
    observed_legs: Optional[int] = None  # direct sub-legs seen at the finer scale; None = no finer data
    kinds: Tuple[str, ...] = ()         # kinds the observed sub-legs witness
    detail: str = ""
    pivot_ids: Tuple[str, ...] = ()
    # Source-conflict tags ("TEMPLATE:GATE:ALTERNATIVE") when the required kind is supported
    # only by a disputed interpretation. Such a child is never VERIFIED (spec B2, B3).
    disputed: Tuple[str, ...] = ()

    def as_dict(self) -> Dict:
        return {"required": self.required, "status": self.status.value, "observed_legs": self.observed_legs,
                "kinds": list(self.kinds), "detail": self.detail, "pivot_ids": list(self.pivot_ids),
                "disputed": list(self.disputed)}


def stub_child(required: str, kind: Optional[str] = None, legs: Optional[int] = None) -> ChildEvidence:
    """Typed child stub for unit tests of an outer rule (F-T01)."""
    if kind is None:
        return ChildEvidence(required, ChildStatus.PENDING, legs, (), "stub: unobserved")
    kinds = (kind,) if kind not in ("I", "R") else (kind,)
    ok = _kind_satisfies(required, kinds, legs)
    return ChildEvidence(required, ChildStatus.VERIFIED if ok else ChildStatus.FAIL, legs, kinds, "stub")


def _kind_satisfies(required: str, kinds: Sequence[str], legs: Optional[int]) -> bool:
    k = set(kinds)
    if required == "I":
        return "I" in k
    if required == "I5":
        return "I" in k and legs == 5
    if required == "R":
        return bool(k & {"R", "ZZ", "FL", "R3", "R5"})
    if required == "R3":
        return bool(k & {"R", "R3", "ZZ", "FL"}) and legs == 3
    if required == "X":
        return bool(k & {"R", "ZZ", "FL", "R3", "R5"})
    if required == "ZZ":
        return "ZZ" in k
    if required == "FL":
        return "FL" in k
    return False


@dataclass(frozen=True)
class Geometry:
    prices: Tuple[int, ...]
    times: Tuple[int, ...]
    paths: Tuple[Range, ...]
    n_legs: int
    tick: float = 1.0
    role: Optional[str] = None
    children: Tuple[Optional[ChildEvidence], ...] = ()
    pivot_ids: Tuple[str, ...] = ()

    def __post_init__(self):
        if len(self.prices) < 2:
            raise ValueError("A geometry needs at least one observed leg.")
        if len(self.times) != len(self.prices):
            raise ValueError("prices and times must have equal length.")
        if len(self.paths) != len(self.prices) - 1:
            raise ValueError("One path envelope per observed leg is required.")
        if len(self.prices) - 1 > self.n_legs:
            raise ValueError("More observed legs than the template arity.")
        for a, b in zip(self.times, self.times[1:]):
            if b <= a:
                raise ValueError("Boundary times must strictly increase.")
        for a, b in zip(self.prices, self.prices[1:]):
            if a == b:
                raise ValueError("Zero-length leg.")
        s = 1 if self.prices[1] > self.prices[0] else -1
        for i in range(1, len(self.prices)):
            expected = s * (-1) ** (i - 1)
            actual = 1 if self.prices[i] > self.prices[i - 1] else -1
            if actual != expected:
                raise ValueError(f"Leg {i} breaks alternation.")

    # ---- construction ----
    @classmethod
    def from_prices(cls, prices: Sequence[float], n_legs: Optional[int] = None, *, tick: float = 1.0,
                    role: Optional[str] = None, times: Optional[Sequence[int]] = None,
                    children: Sequence[Optional[ChildEvidence]] = (), paths: Optional[Sequence[Range]] = None
                    ) -> "Geometry":
        ticks = tuple(int(round(p / tick)) for p in prices)
        n = n_legs if n_legs is not None else len(ticks) - 1
        if paths is None:
            paths = tuple((min(a, b), max(a, b)) for a, b in zip(ticks, ticks[1:]))
        return cls(prices=ticks, times=tuple(times) if times is not None else tuple(range(len(ticks))),
                   paths=tuple(paths), n_legs=n, tick=tick, role=role, children=tuple(children))

    # ---- derived quantities ----
    @property
    def observed(self) -> int:
        return len(self.prices) - 1

    @property
    def s(self) -> int:
        return 1 if self.prices[1] > self.prices[0] else -1

    def has(self, pivot: int) -> bool:
        return pivot < len(self.prices)

    def q(self, i: int) -> int:
        return self.s * (self.prices[i] - self.prices[0])

    def L(self, i: int) -> int:
        return abs(self.prices[i] - self.prices[i - 1])

    def path(self, leg: int) -> Range:
        return self.paths[leg - 1]

    def min_q_of_leg(self, leg: int) -> int:
        low, high = self.path(leg)
        p0 = self.prices[0]
        return (low - p0) if self.s == 1 else (p0 - high)

    def overlap_width(self, leg_a: int, leg_b: int) -> int:
        la, ha = self.path(leg_a)
        lb, hb = self.path(leg_b)
        return min(ha, hb) - max(la, lb)

    def child(self, leg: int) -> Optional[ChildEvidence]:
        if leg - 1 < len(self.children):
            return self.children[leg - 1]
        return None

    def mirrored(self, about: int = 0) -> "Geometry":
        """Reflect prices about a constant (F-T01 mirror fixtures)."""
        return Geometry(prices=tuple(2 * about - p for p in self.prices), times=self.times,
                        paths=tuple((2 * about - h, 2 * about - l) for l, h in self.paths), n_legs=self.n_legs,
                        tick=self.tick, role=self.role, children=self.children, pivot_ids=self.pivot_ids)
