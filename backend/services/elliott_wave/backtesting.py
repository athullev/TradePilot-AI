"""
Replay and evaluation (spec F4, F5, F-T11 to F-T16). SIMULATION ONLY.

The replay cursor releases completed bars in available_at order; the
analysis sees only what is known. Fills happen on a later bar open after
the decision, never at the signal candle's high, low or close. OHLC mode is
MODELLED: ask = bid + spread_points * point; when stop and target are both
reachable in one bar the primary run takes the stop (conservative) and the
target-first sensitivity is reported separately. Gaps through stops fill at
the open, never the stop price.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from .records import Bar

RUN_POLICY = "F4-replay-1.0.0-proposed"


@dataclass
class SimConfig:
    slippage_ticks: int = 0
    commission_per_lot_round_trip: float = 0.0
    value_per_tick: float = 1.0
    lots: float = 1.0
    latency_bars: int = 1          # fill at the open of bar decision_index + latency_bars
    ambiguity: str = "STOP_FIRST"  # or TARGET_FIRST for the sensitivity run
    point: Optional[float] = None


@dataclass
class Intent:
    intent_id: str
    decision_index: int
    direction: int
    stop: float
    target: float
    planned_risk_cash: Optional[float] = None


def _spread_price(bar: Bar, point: Optional[float]) -> float:
    if point is None or bar.spread_points is None:
        return 0.0
    return bar.spread_points * point


def simulate_intent(intent: Intent, bars: Sequence[Bar], tick: float, cfg: SimConfig) -> Dict[str, Any]:
    """OHLC-mode fill and exit for one frozen intent. Bars are the full stream (by index)."""
    fill_idx = intent.decision_index + cfg.latency_bars
    if fill_idx >= len(bars):
        return {"intent_id": intent.intent_id, "state": "UNFILLED", "reason": "No bar after decision."}
    s = intent.direction
    slip = cfg.slippage_ticks * tick
    fb = bars[fill_idx]
    spread = _spread_price(fb, cfg.point)
    entry = fb.open + spread + slip if s > 0 else fb.open - slip   # long pays modelled ask; short receives bid
    if (entry - intent.stop) * s <= 0:
        return {"intent_id": intent.intent_id, "state": "REJECTED_GAP", "fill_index": fill_idx,
                "reason": "Entry gapped beyond the frozen stop.", "entry": entry}
    if (intent.target - entry) * s <= 0:
        return {"intent_id": intent.intent_id, "state": "REJECTED_GAP", "fill_index": fill_idx,
                "reason": "Entry gapped beyond the frozen target.", "entry": entry}
    exit_price = exit_idx = None
    reason = None
    ambiguous = False
    for j in range(fill_idx, len(bars)):
        b = bars[j]
        sp = _spread_price(b, cfg.point)
        # Long exits on bid; short covers on ask (bid + spread).
        lo, hi, op = (b.low, b.high, b.open) if s > 0 else (b.low + sp, b.high + sp, b.open + sp)
        first = j == fill_idx
        if not first:
            gap_stop = (op - intent.stop) * s <= 0
            gap_target = (op - intent.target) * s >= 0
            if gap_stop:
                exit_price, exit_idx, reason = op - s * slip, j, "STOP_GAP"
                break
            if gap_target:
                # No favourable gap improvement: fill at the target, not the better open.
                exit_price, exit_idx, reason = intent.target, j, "TARGET"
                break
        stop_hit = (lo <= intent.stop) if s > 0 else (hi >= intent.stop)
        target_hit = (hi > intent.target) if s > 0 else (lo < intent.target)   # trade-through required
        if stop_hit and target_hit:
            ambiguous = True
            if cfg.ambiguity == "STOP_FIRST":
                exit_price, exit_idx, reason = intent.stop - s * slip, j, "STOP_AMBIGUOUS"
            else:
                exit_price, exit_idx, reason = intent.target, j, "TARGET_AMBIGUOUS"
            break
        if stop_hit:
            exit_price, exit_idx, reason = intent.stop - s * slip, j, "STOP"
            break
        if target_hit:
            exit_price, exit_idx, reason = intent.target, j, "TARGET"
            break
    if exit_price is None:
        last = bars[-1]
        mark = last.close if s > 0 else last.close + _spread_price(last, cfg.point)
        pnl = (mark - entry) * s / tick * cfg.value_per_tick * cfg.lots
        return {"intent_id": intent.intent_id, "state": "OPEN_AT_END", "entry": entry, "fill_index": fill_idx,
                "mark": mark, "unrealized": pnl, "note": "Marked to liquidation side; never counted as closed."}
    gross = (exit_price - entry) * s / tick * cfg.value_per_tick * cfg.lots
    net = gross - cfg.commission_per_lot_round_trip * cfg.lots
    return {"intent_id": intent.intent_id, "state": "CLOSED", "entry": entry, "fill_index": fill_idx,
            "entry_time": fb.time, "exit": exit_price, "exit_index": exit_idx, "exit_time": bars[exit_idx].time,
            "exit_reason": reason, "ambiguous": ambiguous, "pnl": net, "gross": gross,
            "planned_risk": intent.planned_risk_cash, "basis": "MODELLED_OHLC"}


# ---------------------------------------------------------------- metrics (F-T16)

def performance(closed: Sequence[Dict[str, Any]], equity: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    trades = [t for t in closed if t.get("state") == "CLOSED"]
    n = len(trades)
    out: Dict[str, Any] = {"N": n}
    if n == 0:
        for k in ("win_rate", "mean_r", "profit_factor", "expectancy", "net", "avg_holding_seconds"):
            out[k] = None
        out["reason"] = "No closed simulations: undefined denominators."
        return out
    p = [t["pnl"] for t in trades]
    out["wins"] = sum(1 for x in p if x > 0)
    out["zero"] = sum(1 for x in p if x == 0)
    out["win_rate"] = out["wins"] / n
    rs = [t["pnl"] / t["planned_risk"] for t in trades if t.get("planned_risk")]
    out["mean_r"] = (sum(rs) / len(rs)) if rs else None
    pos, neg = sum(x for x in p if x > 0), sum(x for x in p if x < 0)
    out["profit_factor"] = (pos / abs(neg)) if neg else None
    if not neg:
        out["profit_factor_reason"] = "No losing trade: undefined."
    out["expectancy"] = sum(p) / n
    out["net"] = sum(p)
    hold = [t["exit_time"] - t["entry_time"] for t in trades if t.get("exit_time") is not None]
    out["avg_holding_seconds"] = (sum(hold) / len(hold)) if hold else None
    out["ambiguous_fills"] = sum(1 for t in trades if t.get("ambiguous"))
    if equity:
        out.update(max_drawdown(equity))
    return out


def max_drawdown(equity: Sequence[float]) -> Dict[str, Any]:
    peak = None
    dd_rel, dd_abs = 0.0, 0.0
    for e in equity:
        peak = e if peak is None else max(peak, e)
        if peak > 0:
            dd_rel = max(dd_rel, (peak - e) / peak)
        dd_abs = max(dd_abs, peak - e)
    return {"max_drawdown": dd_rel if peak and peak > 0 else None, "max_drawdown_abs": dd_abs}


# ---------------------------------------------------------------- walk-forward (F-T15)

def walk_forward_folds(n_bars: int, train: int, validation: int, test: int, embargo: int,
                       holdout: int = 0) -> Dict[str, Any]:
    """Chronological folds with an embargo gap and a final never-tuned holdout."""
    if min(train, validation, test) <= 0 or embargo < 0:
        raise ValueError("Window sizes must be positive and embargo nonnegative.")
    usable = n_bars - holdout
    folds = []
    start = 0
    while True:
        tr = (start, start + train)
        va = (tr[1] + embargo, tr[1] + embargo + validation)
        te = (va[1] + embargo, va[1] + embargo + test)
        if te[1] > usable:
            break
        folds.append({"fold": len(folds), "train": tr, "validation": va, "test": te, "embargo": embargo})
        start += test
    return {"folds": folds, "holdout": (usable, n_bars) if holdout else None, "policy": RUN_POLICY}


def regime_labels(closes: Sequence[float], lookback: int, vol_lookback: int, k: float = 0.5) -> List[Optional[str]]:
    """BULLISH/BEARISH/SIDEWAYS from past return vs prior volatility (no look-ahead)."""
    out: List[Optional[str]] = []
    for i in range(len(closes)):
        if i < max(lookback, vol_lookback) + 1:
            out.append(None)
            continue
        ret = closes[i] - closes[i - lookback]
        diffs = [closes[j] - closes[j - 1] for j in range(i - vol_lookback, i)]
        mean = sum(diffs) / len(diffs)
        vol = math.sqrt(sum((d - mean) ** 2 for d in diffs) / len(diffs)) * math.sqrt(lookback)
        out.append("SIDEWAYS" if vol == 0 or abs(ret) <= k * vol else ("BULLISH" if ret > 0 else "BEARISH"))
    return out


# ---------------------------------------------------------------- replay

def replay(bars: Sequence[Bar], analyse: Callable[[Sequence[Bar], int], Dict[str, Any]], step: int = 1,
           start: int = 0) -> Iterable[Tuple[int, Dict[str, Any]]]:
    """
    Release bars in available_at order and call ``analyse(prefix, as_of)`` with only known bars.
    The full future list is a cursor source only.
    """
    ordered = sorted(bars, key=lambda b: ((b.available_at if b.available_at is not None else b.time), b.time))
    for i in range(max(start, 1), len(ordered) + 1, step):
        prefix = ordered[:i]
        as_of = prefix[-1].available_at if prefix[-1].available_at is not None else prefix[-1].time
        yield i - 1, analyse(prefix, as_of)


def run_manifest(**parts: Any) -> Dict[str, Any]:
    body = {"policy": RUN_POLICY, **parts}
    body["manifest_digest"] = hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()
    return body
