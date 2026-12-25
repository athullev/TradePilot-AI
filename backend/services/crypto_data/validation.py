"""
Validation of one batch of candles for ONE instrument and timeframe.

Rows that cannot be trusted are dropped and counted, never repaired:

* ``invalid_ohlc``          non-numeric, non-finite or non-positive prices; high below open/close/low;
                            low above open/close/high; negative volume or spread.
* ``timestamp_invalid``     missing, non-integer or non-positive open time.
* ``timestamp_misaligned``  open time off the batch's grid. The grid phase is the most common
                            ``time % seconds`` in the batch, so D1/H4 bars opening at a broker-day
                            boundary that is not UTC midnight are accepted when consistent.
* ``timestamp_future``      open time more than ``future_tolerance`` after now.
* ``forming``               the bar has not closed yet (open <= now < open + seconds): dropped
                            silently, it is not an error.
* ``out_of_order``          rows that arrived out of time order (sorted, counted).
* ``duplicates``            repeated identical rows (collapsed to one).
* ``conflicting_duplicates`` the same open time with different values: every row of that time is
                            dropped, because neither can be preferred.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

PRICE_FIELDS = ("open", "high", "low", "close")
ISSUE_KEYS = ("invalid_ohlc", "timestamp_invalid", "timestamp_misaligned", "timestamp_future", "out_of_order",
              "duplicates", "conflicting_duplicates")


def _number(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    return v if math.isfinite(v) else None


def _clean_row(row: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    t = row.get("time")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or not math.isfinite(t) or t <= 0 or int(t) != t:
        return None, "timestamp_invalid"
    prices = {f: _number(row.get(f)) for f in PRICE_FIELDS}
    if any(p is None or p <= 0 for p in prices.values()):
        return None, "invalid_ohlc"
    o, h, lo, c = prices["open"], prices["high"], prices["low"], prices["close"]
    if h < max(o, c, lo) or lo > min(o, c, h):
        return None, "invalid_ohlc"
    vol = row.get("tick_volume", 0)
    spread = row.get("spread")
    if (_number(vol) is None and vol is not None) or (vol is not None and vol < 0):
        return None, "invalid_ohlc"
    if spread is not None and (_number(spread) is None or spread < 0):
        return None, "invalid_ohlc"
    return {"time": int(t), "open": o, "high": h, "low": lo, "close": c, "tick_volume": int(vol or 0),
            "spread": None if spread is None else int(spread),
            "real_volume": row.get("real_volume")}, None


def validate_bars(rows: List[Dict[str, Any]], seconds: int, now: float,
                  future_tolerance: float = 60.0) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    issues = {k: 0 for k in ISSUE_KEYS}
    issues["forming"] = 0
    cleaned: List[Dict[str, Any]] = []
    previous = None
    for row in rows:
        t = row.get("time") if isinstance(row, dict) else None
        if isinstance(t, (int, float)) and previous is not None and t < previous:
            issues["out_of_order"] += 1
        if isinstance(t, (int, float)):
            previous = t
        bar, problem = _clean_row(row if isinstance(row, dict) else {})
        if problem:
            issues[problem] += 1
            continue
        if bar["time"] > now + future_tolerance:
            issues["timestamp_future"] += 1
            continue
        if bar["time"] + seconds > now:
            issues["forming"] += 1
            continue
        cleaned.append(bar)

    if cleaned and seconds > 0:
        phase = Counter(b["time"] % seconds for b in cleaned).most_common(1)[0][0]
        aligned = [b for b in cleaned if b["time"] % seconds == phase]
        issues["timestamp_misaligned"] += len(cleaned) - len(aligned)
        cleaned = aligned

    by_time: Dict[int, List[Dict[str, Any]]] = {}
    for b in cleaned:
        by_time.setdefault(b["time"], []).append(b)
    out = []
    for t in sorted(by_time):
        group = by_time[t]
        first = group[0]
        same = [g for g in group if all(g[f] == first[f] for f in PRICE_FIELDS)]
        if len(same) != len(group):
            issues["conflicting_duplicates"] += len(group)
            continue
        issues["duplicates"] += len(group) - 1
        out.append(first)
    return out, issues
