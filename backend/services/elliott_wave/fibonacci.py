"""
Fibonacci ratio register and projection kernel (spec D3, D9-D12).

One record per eligible ratio and source, computed only once its anchors
are known. Approximate relationships add evidence; they never decide
eligibility (that is the predicate registry's job).

T_raw = O + d*r*L. Retracement d opposes the reference move; extension d
follows the target leg sign. r_obs = d*(P-O)/L. tau = max(k*h, dr*L, b*ATR)
with trial k=2, dr=0.02, b=0. fit = max(0, 1-|P-T|/tau) on directionally
valid matched observations only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .numeric import decimal_str, round_to_tick

# ratio family groups so rounded and precise variants are never scored twice
_FAMILY = {"0.23": "0.236", "0.236": "0.236", "1.61": "1.618", "1.618": "1.618", "2.61": "2.618", "2.618": "2.618"}


@dataclass(frozen=True)
class RatioEntry:
    id: str
    pages: str
    evidence_class: str           # G, Q or X
    ref: Tuple[str, str]          # reference start/end tokens
    origin: str                   # origin token
    direction: str                # "s", "-s" (relative to the first leg of the structure)
    ratios: Tuple[str, ...]       # printed values, kept verbatim
    target_leg: str               # label of the leg whose end the projection targets
    families: Tuple[str, ...]     # template families the entry applies to
    note: str = ""
    reusable: bool = True         # FEX: illustration only, never a reusable target
    requires: Tuple[str, ...] = ()  # extra hypothesis tags (e.g. EXTENDED_5)


IMPULSE_FAMILIES = ("IMPULSE", "FAILURE", "DIAGONAL")
ABC_FAMILIES = ("ZIGZAG", "FLAT", "EXPANDED_FLAT", "RUNNING_FLAT")
TRIANGLE_FAMILIES = ("TRIANGLE_CONTRACTING", "TRIANGLE_EXPANDING", "TRIANGLE_RUNNING")
# FA/FAz need a preceding five that passes the impulse outer gates (hypothesis tag set by the
# caller from already-known pivots only; spec D11).
AFTER_IMPULSE = "AFTER_IMPULSE"

REGISTER: Tuple[RatioEntry, ...] = (
    RatioEntry("F00", "31-32", "G", ("ref_start", "ref_end"), "next", "context",
               ("0.236", "0.382", "0.618", "1", "1.618", "2.618"), "-", (), "General proportions; never score every pairing.",
               reusable=False),
    RatioEntry("F01", "32", "G", ("PREV", "P0"), "P0", "s", ("0.382", "0.618"), "1", IMPULSE_FAMILIES,
               "Previous correction start to finish; missing prior leg means no target."),
    RatioEntry("F02", "32", "G", ("P0", "P1"), "P1", "-s", ("0.382", "0.5", "0.618"), "2", IMPULSE_FAMILIES,
               "At least 38.2%, often 61.8% or more; flag >76% only."),
    RatioEntry("F03", "32", "Q", ("P0", "P1"), "P2", "s", ("1", "1.618", "1.61", "2.61"), "3", IMPULSE_FAMILIES,
               "Stated 161%/261% kept apart from 1.618/2.618; triangle conflict."),
    RatioEntry("F04", "32-33", "G", ("P2", "P3"), "P3", "-s", ("0.23", "0.236", "0.382", "0.14"), "4", IMPULSE_FAMILIES,
               "23% floor, 23.6% general, 38.2% common, 14% strong-trend exception."),
    RatioEntry("F05", "32-33", "G", ("P0", "P1"), "P4", "s", ("1", "0.618"), "5", IMPULSE_FAMILIES,
               "Equality particularly when 3 is longest."),
    RatioEntry("F05b", "32-33", "G", ("P2", "P3"), "P4", "s", ("1", "0.618"), "5", IMPULSE_FAMILIES,
               "0.618 when 3 longest."),
    RatioEntry("F05c", "32-33", "Q", ("P0", "P3"), "P4", "s", ("0.618",), "5", IMPULSE_FAMILIES,
               "Net interpreted as displacement 0->3."),
    RatioEntry("F05d", "33", "G", ("P2", "P3"), "P4", "s", ("1.618",), "5", IMPULSE_FAMILIES,
               "Fifth-extension hypothesis only.", requires=("EXTENDED_5",)),
    RatioEntry("F05e", "33", "Q", ("P0", "P3"), "P4", "s", ("1.618",), "5", IMPULSE_FAMILIES,
               "Same net ambiguity as F05c.", requires=("EXTENDED_5",)),
    RatioEntry("FA", "33", "G", ("IMPULSE_START", "IMPULSE_END"), "IMPULSE_END", "-impulse", ("0.382",), "A",
               ABC_FAMILIES + TRIANGLE_FAMILIES,
               "Whole previous impulse 0-5; source context: A of a triangle, B or 4 (role not asserted).",
               requires=(AFTER_IMPULSE,)),
    RatioEntry("FAz", "33", "G", ("IMPULSE_P4", "IMPULSE_END"), "IMPULSE_END", "-impulse", ("0.618",), "A",
               ("ZIGZAG",), "Previous fifth alone (zigzag A).", requires=(AFTER_IMPULSE,)),
    RatioEntry("FB", "32-33", "G", ("P0", "P1"), "P1", "-s", ("0.382", "0.5", "0.618"), "B", ABC_FAMILIES,
               "Generic retracements; structural cap lives in B gates."),
    RatioEntry("FBf", "33", "G", ("P0", "P1"), "P1", "-s", ("1",), "B", ("FLAT",), "Approximately equal."),
    RatioEntry("FBx", "33", "G", ("P0", "P1"), "P1", "-s", ("1.382",), "B", ("EXPANDED_FLAT",),
               "Origin crossing remains separate."),
    RatioEntry("FC", "32-33", "G", ("P0", "P1"), "P2", "s", ("0.618", "1", "1.618"), "C", ABC_FAMILIES,
               "Below 61.8% suggests failure; equality or 161.8% common."),
    RatioEntry("FCt", "33", "G", ("P0", "P1"), "P2", "s", ("0.618",), "C", ("TRIANGLE_CONTRACTING",), "Compare to A."),
    RatioEntry("FD", "33", "G", ("P1", "P2"), "P3", "-s", ("0.618",), "D", ("TRIANGLE_CONTRACTING",), "Compare to B."),
    RatioEntry("FE", "34", "G", ("P2", "P3"), "P4", "s", ("0.618",), "E", ("TRIANGLE_CONTRACTING",),
               "Compare to C; independent LE<=LC gate."),
    RatioEntry("FX", "34", "Q", ("P0", "P1"), "P1", "-s", ("0.382", "0.618"), "X", ("COMBINATION",),
               "Minimum 38.2% language; preceding ABC = the W component."),
    RatioEntry("FX", "34", "Q", ("P0", "P1"), "P1", "-s", ("0.382", "0.618"), "X1", ("COMBINATION",),
               "FX for the first connector of a triple: preceding ABC = W."),
    RatioEntry("FX", "34", "Q", ("P2", "P3"), "P3", "-s", ("0.382", "0.618"), "X2", ("COMBINATION",),
               "FX for the second connector of a triple: preceding ABC = Y."),
    RatioEntry("FDZ", "16-17,31,34", "G", ("-", "-"), "-", "local", (), "-", (), "No numeric Y/W multiple.",
               reusable=False),
    RatioEntry("FEX", "42-43", "X", ("-", "-"), "-", "up", ("0.25", "1.62", "2.62"), "-", (),
               "Dow chart labels; excluded from reusable targets.", reusable=False),
)

REGISTER_BY_ID: Dict[str, RatioEntry] = {}
for _entry in REGISTER:  # first entry per row id (FX: the X form; X1/X2 forms are extra slots of row FX)
    REGISTER_BY_ID.setdefault(_entry.id, _entry)
del _entry


@dataclass(frozen=True)
class Tolerance:
    k_ticks: int = 2
    delta_r: Decimal = Decimal("0.02")
    beta_atr: Decimal = Decimal("0")

    def tau(self, tick: float, ref_length: Decimal, atr: Optional[Decimal] = None) -> Decimal:
        parts = [Decimal(self.k_ticks) * Decimal(repr(float(tick))), self.delta_r * ref_length]
        if self.beta_atr > 0 and atr is not None:
            parts.append(self.beta_atr * atr)
        tau = max(parts)
        if tau <= 0:
            raise ValueError("Tolerance must be positive.")
        return tau


def project(origin: Decimal, direction: int, ratio: Decimal, ref_length: Decimal) -> Decimal:
    if ref_length <= 0:
        raise ValueError("Reference length must be positive (zero spans are undefined).")
    if direction not in (-1, 1):
        raise ValueError("Direction must be +1 or -1.")
    return origin + direction * ratio * ref_length


def match(target: Decimal, origin: Decimal, direction: int, ratio: Decimal, ref_length: Decimal,
          actual: Decimal, tau: Decimal, tick: float) -> Dict[str, Any]:
    error = actual - target
    r_obs = Decimal(direction) * (actual - origin) / ref_length
    valid = r_obs > 0
    fit = max(Decimal(0), Decimal(1) - abs(error) / tau) if valid else Decimal(0)
    return {
        "actual": decimal_str(actual), "signed_error": decimal_str(error), "abs_error": decimal_str(abs(error)),
        "tick_error": decimal_str(error / Decimal(repr(float(tick)))),
        "r_obs": decimal_str(r_obs, 6), "abs_ratio_error": decimal_str(abs(r_obs - ratio), 6),
        "directionally_valid": valid, "hit": valid and abs(error) <= tau, "fit": float(round(fit, 6)),
    }


def _token_price(token: str, prices: Sequence[Decimal], context: Dict[str, Decimal]) -> Optional[Decimal]:
    if token.startswith("P") and token[1:].isdigit():
        i = int(token[1:])
        return prices[i] if i < len(prices) else None
    return context.get(token)


def _direction(entry: RatioEntry, s: int, context: Dict[str, Any]) -> Optional[int]:
    if entry.direction == "s":
        return s
    if entry.direction == "-s":
        return -s
    if entry.direction == "-impulse":
        return -context.get("impulse_s", 0) or None
    return None


def projections_for(family: str, labels: Sequence[str], prices: Sequence[Decimal], s: int, tick: float,
                    tolerance: Tolerance = Tolerance(), context: Optional[Dict[str, Any]] = None,
                    hypotheses: Sequence[str] = (), knowable_index: Optional[Sequence[int]] = None
                    ) -> List[Dict[str, Any]]:
    """
    Every eligible register record for one candidate. ``prices`` are the
    observed boundary prices P0..Pk (Decimal). A record whose target pivot is
    observed carries an actual match; otherwise it is a pending projection.
    """
    context = dict(context or {})
    out: List[Dict[str, Any]] = []
    for entry in REGISTER:
        if not entry.reusable or family not in entry.families:
            continue
        if any(req not in hypotheses for req in entry.requires):
            continue
        if entry.target_leg not in labels:
            continue
        target_pivot = labels.index(entry.target_leg) + 1
        start = _token_price(entry.ref[0], prices, context)
        end = _token_price(entry.ref[1], prices, context)
        origin = _token_price(entry.origin, prices, context)
        if start is None or end is None or origin is None:
            continue  # anchors not yet known: no record (never a derived guess)
        ref_length = abs(end - start)
        direction = _direction(entry, s, context)
        if ref_length == 0 or direction is None:
            continue
        tau = tolerance.tau(tick, ref_length)
        for printed in entry.ratios:
            r = Decimal(printed)
            target = project(origin, direction, r, ref_length)
            eid = f"{entry.id}:{printed}" if entry.target_leg not in ("X1", "X2") else \
                f"{entry.id}[{entry.target_leg}]:{printed}"
            record = {
                "evidence_id": eid, "row": entry.id, "pages": entry.pages,
                "class": entry.evidence_class, "ratio": printed, "ratio_family": _FAMILY.get(printed, printed),
                "reference": list(entry.ref), "origin": entry.origin, "direction": direction,
                "target_leg": entry.target_leg, "target_pivot": target_pivot,
                "target_raw": decimal_str(target), "target_display": decimal_str(round_to_tick(target, tick)),
                "tolerance": decimal_str(tau), "zone": [decimal_str(target - tau), decimal_str(target + tau)],
                "note": entry.note,
            }
            if knowable_index is not None and target_pivot - 1 < len(knowable_index):
                record["earliest_eligible_index"] = knowable_index[target_pivot - 1]
            if target_pivot < len(prices):
                record["state"] = "REALIZED"
                record["match"] = match(target, origin, direction, r, ref_length, prices[target_pivot], tau, tick)
            else:
                record["state"] = "PENDING"
                record["match"] = None
            if entry.id == "F02" and record["state"] == "REALIZED":
                r_obs = Decimal(record["match"]["r_obs"])
                record["warning_over_76pct"] = r_obs > Decimal("0.76")
            out.append(record)
    return out


def fibonacci_score(records: Sequence[Dict[str, Any]]) -> Optional[float]:
    """Average of the best fit per independent realised reference (one per row+family)."""
    best: Dict[Tuple[str, str], float] = {}
    for rec in records:
        if rec.get("state") != "REALIZED" or not rec["match"]["directionally_valid"]:
            continue
        key = (rec["target_leg"], rec["row"])
        best[key] = max(best.get(key, 0.0), rec["match"]["fit"])
    if not best:
        return None
    return sum(best.values()) / len(best)


def clusters(records: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Group pending zones while a common intersection survives (prospective only)."""
    zones = []
    for rec in records:
        if rec.get("state") != "PENDING":
            continue
        zones.append((Decimal(rec["zone"][0]), Decimal(rec["zone"][1]), rec["evidence_id"], rec["row"]))
    zones.sort(key=lambda z: (z[0], z[2]))
    groups: List[Dict[str, Any]] = []
    current = None
    for low, high, eid, row in zones:
        if current is not None:
            new_low, new_high = max(current["low"], low), min(current["high"], high)
            if new_low <= new_high:
                current.update(low=new_low, high=new_high)
                current["members"].append(eid)
                current["rows"].add(row)
                continue
            groups.append(current)
        current = {"low": low, "high": high, "members": [eid], "rows": {row}}
    if current is not None:
        groups.append(current)
    return [{"low": decimal_str(g["low"]), "high": decimal_str(g["high"]), "members": g["members"],
             "independent_references": len(g["rows"]), "prospective": True}
            for g in groups if len(g["members"]) > 1]
