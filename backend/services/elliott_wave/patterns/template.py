"""Typed pattern descriptor and stage invalidation watchers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

from ..records import Invalidation
from .geometry import Geometry


@dataclass(frozen=True)
class Template:
    id: str
    name: str
    profile: str
    pages: str
    labels: Tuple[str, ...]
    children: Tuple[str, ...]
    tests: Tuple[str, ...]
    family: str
    evidence: Tuple[str, ...] = ()
    context: str = ""
    ambiguity: str = ""
    synthetic_path: Tuple[float, ...] = ()
    test_notes: str = ""
    top_level: bool = True          # False: reference-only base or connector (never a discovery)
    version: str = "1.1.0-proposed"

    @property
    def n_legs(self) -> int:
        return len(self.labels)

    def descriptor(self) -> Dict:
        return {
            "id": self.id, "name": self.name, "profile": self.profile, "pages": self.pages,
            "labels": list(self.labels), "children": list(self.children), "tests": list(self.tests),
            "family": self.family, "evidence": list(self.evidence), "context": self.context,
            "ambiguity": self.ambiguity, "top_level": self.top_level, "version": self.version,
        }


def _dir(g: Geometry, leg: int) -> int:
    """Direction of leg ``leg`` (1-based) as +1 up / -1 down."""
    return g.s * (-1) ** (leg - 1)


def _side(direction: int) -> str:
    return "above" if direction > 0 else "below"


def _beyond_origin(g: Geometry, pivot: int, rule: str, inclusive: bool = False, reason: str = "") -> Invalidation:
    """Price must not pass pivot ``pivot`` against the first leg direction."""
    return Invalidation(rule, g.prices[pivot], _side(-g.s), "inclusive" if inclusive else "strict", "wick", reason)


def _cap(g: Geometry, leg: int, max_len_num: int, max_len_den: int, rule: str, reason: str,
         inclusive_limit: bool = True) -> Invalidation:
    """Developing leg ``leg`` must not exceed a length cap measured from its start pivot."""
    start = g.prices[leg - 1]
    direction = _dir(g, leg)
    allowed = (max_len_num // max_len_den) if inclusive_limit else ((max_len_num - 1) // max_len_den)
    return Invalidation(rule, start + direction * allowed, _side(direction), "strict", "wick", reason)


def stage_invalidations(t: Template, g: Geometry) -> List[Invalidation]:
    """
    Watchers enforceable before the next pivot of a developing prefix.
    k = observed legs; the developing leg is k+1.
    """
    k = g.observed
    if k >= t.n_legs:
        return []
    nxt = k + 1
    out: List[Invalidation] = []
    fam = t.family
    if fam in ("IMPULSE", "FAILURE"):
        if k <= 2:
            out.append(_beyond_origin(g, 0, "ORIGIN2", reason="Wave 2 may not pass the origin of wave 1."))
        else:
            out.append(_beyond_origin(g, 1, "CLEAR4", inclusive=True,
                                      reason="Wave 4 may not enter wave-1 territory (touch is disputed)."))
        if "DEEP4" in t.tests and k >= 3:
            out.append(_cap(g, 4, 620 * g.L(3), 1000, "DEEP4", "Wave 4 may not retrace more than 62% of wave 3."))
        if "NOTBEYOND5" in t.tests and nxt == 5:
            # p15 "Wave 5 fails to go beyond the end of wave 3": arrival allowed, passage invalidates.
            out.append(Invalidation("NOTBEYOND5", g.prices[3], _side(g.s), "strict", "wick",
                                    "A failure's fifth may reach but not pass the end of wave 3."))
    elif fam == "DIAGONAL":
        if nxt in (2, 3, 4, 5):
            caps = [g.L(1)] if nxt in (2, 3, 4) else [g.L(i) for i in (1, 2, 3, 4)]
            out.append(_cap(g, nxt, min(caps), 1, "LONG1" if nxt < 5 else "SHORT5",
                            "Leg length cap from the diagonal length hierarchy."))
        if nxt == 4:
            out.append(_beyond_origin(g, 2, "HOLD2", reason="Wave 4 may not pass the origin of wave 3."))
    elif fam == "TRIANGLE_CONTRACTING":
        if nxt in (2, 3, 4, 5):
            caps = [g.L(1)]
            if nxt == 5:
                caps += [g.L(i) for i in (2, 3, 4)]
            out.append(_cap(g, nxt, min(caps), 1, "LONG1" if nxt < 5 else "SHORT5/ELEC",
                            "Contracting triangle length hierarchy."))
        if nxt == 4:
            out.append(_beyond_origin(g, 2, "HOLD2", reason="D may not pass the origin of C."))
    elif fam in ("TRIANGLE_EXPANDING", "TRIANGLE_RUNNING"):
        if nxt == 4:
            out.append(_beyond_origin(g, 2, "HOLD2", reason="D may not pass the origin of C."))
    elif fam == "ZIGZAG":
        if "BMAX" in t.tests:
            # B (leg 2) may not retrace more than 61.8% of A, during B and while C develops.
            out.append(_cap(g, 2, 618 * g.L(1), 1000, "BMAX", "B may not retrace more than 61.8% of A.")
                       if k == 1 else
                       Invalidation("BMAX", g.prices[1] - g.s * (618 * g.L(1) // 1000), _side(-g.s), "strict", "wick",
                                    "A new B extreme beyond 61.8% of A invalidates the zigzag."))
        if "CNOTBEYOND" in t.tests and k == 2:
            out.append(Invalidation("CNOTBEYOND", g.prices[1], _side(g.s), "strict", "wick",
                                    "C may arrive at but not pass the end of A."))
    elif fam == "FLAT":
        if "CBEFORE" in t.tests and k == 2:
            out.append(Invalidation("CBEFORE", g.prices[1], _side(g.s), "inclusive", "wick",
                                    "C must stop short of the end of A."))
    elif fam == "RUNNING_FLAT":
        if k == 2:
            out.append(Invalidation("CMAX", g.prices[1], _side(g.s), "strict", "wick",
                                    "C may not retrace more than 100% of B."))
            if "CBEFORE" in t.tests:
                out.append(Invalidation("CBEFORE", g.prices[1], _side(g.s), "inclusive", "wick",
                                        "C must fail to reach the end of A."))
    if not out:
        out.append(Invalidation("NONE", None, "none", "strict", "wick",
                                "No scalar level is enforceable for this stage from the template rules."))
    return out
