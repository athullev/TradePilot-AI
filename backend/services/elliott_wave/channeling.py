"""
Channel geometry and break events (spec D4, D5, D13, D14).

A channel projects a price at a specified time (trading-bar index); it never
creates a target date. Each construction is usable only from the
availability of its last required anchor. K1-K6 are source constructions;
K7 and K8 anchor choices are engineering conventions (E).
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class Line:
    t_a: int
    p_a: int
    t_b: int
    p_b: int

    def __post_init__(self):
        if self.t_b == self.t_a:
            raise ValueError("Zero time difference: invalid channel geometry.")
        if self.t_b < self.t_a:
            raise ValueError("Anchors must be in time order.")

    @property
    def slope(self) -> Fraction:
        return Fraction(self.p_b - self.p_a, self.t_b - self.t_a)

    def at(self, t: int) -> Fraction:
        return Fraction(self.p_a) + self.slope * (t - self.t_a)

    def parallel_through(self, t_k: int, p_k: int) -> "Line":
        # Represent the parallel with a second synthetic point one bar later (exact Fraction slope kept by at()).
        return _Parallel(self, t_k, p_k)


class _Parallel(Line):
    def __init__(self, base: Line, t_k: int, p_k: int):
        object.__setattr__(self, "t_a", t_k)
        object.__setattr__(self, "p_a", p_k)
        object.__setattr__(self, "t_b", t_k + base.t_b - base.t_a)
        object.__setattr__(self, "p_b", p_k + base.p_b - base.p_a)
        object.__setattr__(self, "_slope", base.slope)

    @property
    def slope(self) -> Fraction:
        return self._slope


CONSTRUCTIONS = {
    "K1": {"pages": "28", "target": 3, "rule": "line(0,2) parallel through 1", "for": "3 or C"},
    "K2": {"pages": "28-29", "target": 4, "rule": "line(1,3) parallel through 2", "for": "4"},
    "K3": {"pages": "29", "target": 5, "rule": "line(2,4) parallel through 3", "for": "5 (method one)"},
    "K4": {"pages": "29-30", "target": 5, "rule": "line(2,4) parallel through 1", "for": "5 (method two)"},
    "K5": {"pages": "30", "target": 4, "rule": "line(0,B)", "for": "triangle D"},
    "K6": {"pages": "30", "target": 5, "rule": "line(A,C)", "for": "triangle E"},
    "K7": {"pages": "31", "target": None, "rule": "first zigzag origin-B line, parallel through A", "for": "double zigzag"},
    "K8": {"pages": "12-14,19-20", "target": None, "rule": "lines 1-3 and 2-4 (AC and BD)", "for": "diagonal / triangle sides"},
}

IMPULSE_FAMILIES = ("IMPULSE", "FAILURE")
ABC_FAMILIES = ("ZIGZAG", "FLAT", "EXPANDED_FLAT", "RUNNING_FLAT")
TRIANGLE_FAMILIES = ("TRIANGLE_CONTRACTING", "TRIANGLE_EXPANDING", "TRIANGLE_RUNNING")


def _frac(x: Fraction, tick: float) -> float:
    return float(x) * tick


def build_channels(family: str, prices: Sequence[int], times: Sequence[int], known_at: Sequence[int],
                   tick: float, k7_anchors: Optional[Tuple[Tuple[int, int], ...]] = None) -> List[Dict[str, Any]]:
    """Every applicable construction whose anchors are observed."""
    n = len(prices)
    out: List[Dict[str, Any]] = []

    def add(kid: str, base: Tuple[int, int], parallel: Optional[int], target: Optional[int]):
        a, b = base
        if max(a, b, parallel if parallel is not None else 0) >= n:
            return
        line = Line(times[a], prices[a], times[b], prices[b])
        far = line.parallel_through(times[parallel], prices[parallel]) if parallel is not None else None
        anchors = [a, b] + ([parallel] if parallel is not None else [])
        available = max(known_at[i] for i in anchors)
        rec = {
            "channel_id": f"{kid}:{a}-{b}" + (f"|{parallel}" if parallel is not None else ""),
            "construction": kid, "rule": CONSTRUCTIONS[kid]["rule"], "pages": CONSTRUCTIONS[kid]["pages"],
            "anchors": anchors, "anchor_times": [times[i] for i in anchors], "available_at_index": available,
            "slope_ticks_per_bar": str(line.slope), "slope_price_per_bar": _frac(line.slope, tick),
            "time_basis": "TRADING_BAR_INDEX", "target_pivot": target, "single_line": far is None,
            "_line": line, "_far": far,
        }
        if target is not None and target < n:
            t = times[target]
            projected = far.at(t) if far is not None else line.at(t)
            rec["realized"] = {"target_time": t, "line_price": _frac(projected, tick),
                               "actual": prices[target] * tick, "signed_deviation": _frac(prices[target] - projected, tick)}
        out.append(rec)

    if family in IMPULSE_FAMILIES or family in ABC_FAMILIES:
        add("K1", (0, 2), 1, 3)
    if family in IMPULSE_FAMILIES:
        add("K2", (1, 3), 2, 4)
        add("K3", (2, 4), 3, 5)
        add("K4", (2, 4), 1, 5)
    if family in TRIANGLE_FAMILIES:
        add("K5", (0, 2), None, 4)
        add("K6", (1, 3), None, 5)
    if family in ("DIAGONAL",) + TRIANGLE_FAMILIES and n >= 5:
        l13 = Line(times[1], prices[1], times[3], prices[3])
        l24 = Line(times[2], prices[2], times[4], prices[4])
        rec = {"channel_id": "K8:1-3|2-4", "construction": "K8", "rule": CONSTRUCTIONS["K8"]["rule"],
               "pages": CONSTRUCTIONS["K8"]["pages"], "anchors": [1, 2, 3, 4],
               "available_at_index": max(known_at[i] for i in (1, 2, 3, 4)),
               "slope_13": str(l13.slope), "slope_24": str(l24.slope),
               "converging": None, "time_basis": "TRADING_BAR_INDEX", "single_line": False,
               "target_pivot": None, "_line": l13, "_far": l24}
        width_start = abs(l13.at(times[2]) - l24.at(times[2]))
        if n >= 6:
            width_end = abs(l13.at(times[5]) - l24.at(times[5]))
            rec["converging"] = width_end < width_start
        out.append(rec)
    if family == "COMBINATION" and k7_anchors and len(k7_anchors) >= 3:
        (t0, p0), (ta, pa), (tb, pb) = k7_anchors[:3]
        line = Line(t0, p0, tb, pb)
        far = line.parallel_through(ta, pa)
        out.append({"channel_id": "K7:W", "construction": "K7", "rule": CONSTRUCTIONS["K7"]["rule"],
                    "pages": "31", "anchors": ["W.0", "W.A", "W.B"], "available_at_index": None,
                    "slope_ticks_per_bar": str(line.slope), "time_basis": "TRADING_BAR_INDEX",
                    "single_line": False, "target_pivot": None, "convention": "E", "_line": line, "_far": far})
    return out


def project_at(channel: Dict[str, Any], t: int, tick: float) -> Dict[str, Optional[float]]:
    line, far = channel["_line"], channel.get("_far")
    p1 = line.at(t)
    if far is None:
        return {"line": _frac(p1, tick), "upper": None, "lower": None, "mid": None, "width": None}
    p2 = far.at(t)
    hi, lo = max(p1, p2), min(p1, p2)
    return {"line": None, "upper": _frac(hi, tick), "lower": _frac(lo, tick), "mid": _frac((hi + lo) / 2, tick),
            "width": _frac(hi - lo, tick), "far": _frac(p2, tick), "base": _frac(p1, tick)}


def break_events(channel: Dict[str, Any], bars: Sequence[Tuple[int, int, int, int]], tick_ticks: int = 1,
                 atr_ticks: Optional[float] = None) -> Dict[str, Any]:
    """
    Wick excursions, sustained (two-close) breaks and re-entry for bars after
    availability. ``bars``: (index, high, low, close) in ticks. epsilon =
    max(h, 0.05*ATR_at_construction).
    """
    eps = Fraction(max(tick_ticks, 0.05 * atr_ticks if atr_ticks else 0)).limit_denominator(10_000)
    line, far = channel["_line"], channel.get("_far")
    events: List[Dict[str, Any]] = []
    outside_run = {"above": 0, "below": 0}
    broken: Optional[str] = None
    inside = 0
    eligible = 0
    for index, high, low, close in bars:
        if far is None:
            continue
        a, b = line.at(index), far.at(index)
        hi, lo = max(a, b), min(a, b)
        if hi == lo:
            continue
        eligible += 1
        if lo - eps <= low and high <= hi + eps:
            inside += 1
        if high > hi + eps:
            events.append({"type": "WICK_EXCURSION", "side": "above", "index": index})
        if low < lo - eps:
            events.append({"type": "WICK_EXCURSION", "side": "below", "index": index})
        side = "above" if close > hi else "below" if close < lo else None
        for s in ("above", "below"):
            outside_run[s] = outside_run[s] + 1 if side == s else 0
            if outside_run[s] == 2 and broken != s:
                broken = s
                events.append({"type": "SUSTAINED_BREAK", "side": s, "index": index})
        if broken and side is None:
            events.append({"type": "RE_ENTRY", "side": broken, "index": index})
            broken = None
    return {"events": events, "containment": (inside / eligible) if eligible else None,
            "eligible_bars": eligible, "epsilon_ticks": float(eps), "policy": "D4 v1 (two closes, epsilon=max(h,0.05ATR))"}


def channel_score(channels: Sequence[Dict[str, Any]], tolerance_price: float) -> Optional[float]:
    """Target proximity of realised constructions (one per method family)."""
    fits = {}
    for ch in channels:
        realized = ch.get("realized")
        if not realized or tolerance_price <= 0:
            continue
        family = ch["construction"]
        fit = max(0.0, 1.0 - abs(realized["signed_deviation"]) / tolerance_price)
        fits[family] = max(fits.get(family, 0.0), fit)
    if not fits:
        return None
    return sum(fits.values()) / len(fits)


def public(channel: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in channel.items() if not k.startswith("_")}
