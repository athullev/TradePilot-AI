"""
Enumerations and immutable records shared by the Elliott Wave domain.

Prices inside predicates are integer ticks; decimal values appear only at
the boundaries (see ``numeric``). Times are UTC epoch seconds plus a
closed-bar index; the index is the time basis of every geometric test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple


class EvidenceClass(str, Enum):
    H = "H"  # explicit structural constraint
    G = "G"  # guideline / approximate target
    Q = "Q"  # incomplete or contradictory source language
    X = "X"  # illustration only
    E = "E"  # engineering design choice
    P = "P"  # proposed operational interpretation


class Decision(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    PENDING = "PENDING"
    DISPUTED = "DISPUTED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Lifecycle(str, Enum):
    DEVELOPING = "DEVELOPING"
    COMPLETED = "COMPLETED"
    INVALIDATED = "INVALIDATED"
    SUPERSEDED = "SUPERSEDED"


class Certainty(str, Enum):
    VERIFIED_TO_DEPTH = "VERIFIED_TO_DEPTH"
    UNCERTAIN = "UNCERTAIN"
    DISPUTED = "DISPUTED"


class ScenarioRole(str, Enum):
    PRIMARY = "PRIMARY"
    ALTERNATE_1 = "ALTERNATE_1"
    ALTERNATE_2 = "ALTERNATE_2"
    RETAINED = "RETAINED"


class ResultStatus(str, Enum):
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"
    NO_VALID_COUNT = "NO_VALID_COUNT"
    UNCERTAIN = "UNCERTAIN"
    VIABLE = "VIABLE"
    DOMINANT = "DOMINANT"


class ChildStatus(str, Enum):
    VERIFIED = "VERIFIED"        # observed children witness the required kind
    PENDING = "PENDING"          # not observable at the inspected depth
    UNCERTAIN = "UNCERTAIN"      # several kinds still fit; parent depends on it
    FAIL = "FAIL"                # a known child of the wrong kind
    NOT_REQUIRED = "NOT_REQUIRED"


class PivotKind(str, Enum):
    HIGH = "HIGH"
    LOW = "LOW"


class PivotStatus(str, Enum):
    PROVISIONAL = "PROVISIONAL"
    CONFIRMED = "CONFIRMED"


class Profile(str, Enum):
    CLASSIC = "CLASSIC_PROFILE"
    MODERN = "MODERN_PROFILE"
    COMPARISON = "COMPARISON_PROFILE"


PROFILE_VERSION = "1.1.0-proposed"

# p8 nine-degree table, largest first. The engine assigns degree only relative to its own
# scales (spec A2, C6); an absolute degree name is never inferred from price or calendar time.
DEGREE_NAMES = ("Grand Supercycle", "Supercycle", "Cycle", "Primary", "Intermediate", "Minor", "Minute",
                "Minuette", "Sub minuette")


def relative_degree(scale: str, scales_fine_to_coarse: Sequence[str]) -> Dict[str, Any]:
    """Relative degree record: ordinal 0 = finest analysed scale."""
    ordinal = list(scales_fine_to_coarse).index(scale) if scale in scales_fine_to_coarse else None
    return {"scale": scale, "relative_ordinal": ordinal, "scale_count": len(scales_fine_to_coarse),
            "absolute_degree": None, "degree_table": "p8 (names only; not assigned)",
            "note": "Relative degree by analysed scale; absolute Elliott degree is not inferred (spec A2, C6)."}


@dataclass(frozen=True)
class Bar:
    """One completed (or, for previews only, forming) OHLC bar."""

    index: int
    time: int              # open time, UTC epoch seconds (or broker clock, see time_basis)
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0
    spread_points: Optional[int] = None
    real_volume: Optional[int] = None
    available_at: Optional[int] = None  # epoch seconds when the bar became final
    final: bool = True


@dataclass(frozen=True)
class StreamKey:
    broker: str
    symbol: str
    timeframe: str
    price_basis: str = "BID"
    contract_version: str = "unversioned"

    def id(self) -> str:
        return f"{self.broker}|{self.symbol}|{self.timeframe}|{self.price_basis}|{self.contract_version}"


@dataclass(frozen=True)
class Pivot:
    """A confirmed (append-only) or provisional turning point."""

    id: str
    kind: PivotKind
    index: int             # bar index of the extreme
    price_ticks: int
    known_at_index: int    # bar index whose completion confirmed it
    status: PivotStatus
    scale: str
    method: str
    threshold_ticks: Optional[int] = None
    atr_ticks: Optional[float] = None
    time: Optional[int] = None
    confirmed_time: Optional[int] = None

    def as_dict(self, tick: float) -> Dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value,
            "index": self.index,
            "price": self.price_ticks * tick,
            "price_ticks": self.price_ticks,
            "known_at_index": self.known_at_index,
            "status": self.status.value,
            "scale": self.scale,
            "method": self.method,
            "threshold_ticks": self.threshold_ticks,
            "time": self.time,
            "confirmed_time": self.confirmed_time,
        }


@dataclass(frozen=True)
class Finding:
    """Outcome of one predicate on one candidate."""

    rule_id: str
    evidence_class: str
    decision: Decision
    observed: Dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    pages: str = ""
    alternative: Optional[str] = None  # e.g. DISPUTED_ROLE_EXCEPTION

    def as_dict(self) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "class": self.evidence_class,
            "decision": self.decision.value,
            "observed": self.observed,
            "reason": self.reason,
            "pages": self.pages,
            "alternative": self.alternative,
        }


@dataclass(frozen=True)
class Invalidation:
    """A price watcher. ``level`` None means undefined (reason given)."""

    rule_id: str
    level_ticks: Optional[int]
    side: str              # "above" or "below": the forbidden side
    comparator: str        # "strict" (beyond) or "inclusive" (at or beyond)
    basis: str = "wick"    # "wick" (high/low) or "close"
    reason: str = ""

    def breached(self, low_ticks: int, high_ticks: int, close_ticks: int) -> bool:
        if self.level_ticks is None:
            return False
        if self.basis == "close":
            low_ticks = high_ticks = close_ticks
        if self.side == "below":
            return low_ticks < self.level_ticks if self.comparator == "strict" else low_ticks <= self.level_ticks
        return high_ticks > self.level_ticks if self.comparator == "strict" else high_ticks >= self.level_ticks

    def as_dict(self, tick: float) -> Dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "level": None if self.level_ticks is None else self.level_ticks * tick,
            "level_ticks": self.level_ticks,
            "side": self.side,
            "comparator": self.comparator,
            "basis": self.basis,
            "reason": self.reason,
        }


Range = Tuple[int, int]  # closed (low, high) price envelope in ticks
LegPath = List[Range]
