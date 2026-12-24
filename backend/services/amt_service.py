"""
Auction Market Theory analysis for any discovered instrument, fed only
with data MT5 genuinely provides.

What is computed (and from what):
- Market Profile (TPO): from broker M30 OHLC ranges. Each 30-minute bar
  adds one TPO to every price row its high-low range touches: the classic
  Market Profile construction. POC = row with most TPOs (ties: nearest
  the profile centre, then lower price). Value area = 70% of TPOs, grown
  from the POC one row at a time towards the side with more TPOs (ties:
  upper side first).
- Value migration: today's value area/POC versus the previous session's.
- Acceptance/rejection: the existing BreakoutAcceptanceEngine (2
  consecutive M30 closes outside the previous session's value area).
- Market regime: the existing MarketRegimeClassifier.
- Strategy models: the existing StrategyEngine rules, unchanged.

What is NOT computed without genuine trade data: volume profile, CVD,
delta, footprint, imbalances, absorption, exhaustion, tape speed, large
orders. ``order_flow_capability`` asks MT5 for executed-trade ticks
(COPY_TICKS_TRADE with buy/sell flags); only if they exist could those
metrics be genuine. On the audited terminal no symbol has them.

Every metric carries provenance: source, method, timestamp, instrument,
availability and validation state.
"""

import math
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

from services.breakout_acceptance import BreakoutAcceptanceEngine
from services.candle_service import CandleService, candle_service as default_candles
from services.instruments import CFD_ANALYSIS_PARAMETERS
from services.market_regime import MarketRegimeClassifier
from services.mt5_gateway import (
    COPY_TICKS_TRADE,
    TICK_FLAG_BUY,
    TICK_FLAG_SELL,
    MT5Gateway,
    as_dict,
    gateway as default_gateway,
)
from services.session_calendar import analytical_day_window, analytical_session_date
from services.strategy_engine import StrategyEngine


VALUE_AREA_PERCENT = 70
TARGET_ROWS = 40
CAPABILITY_TTL_SECONDS = 600

ORDER_FLOW_METRICS = (
    "volume_profile", "cvd", "delta", "footprint", "imbalances",
    "absorption", "exhaustion", "tape_speed", "large_orders",
)

ORDER_FLOW_UNAVAILABLE_REASON = (
    "MT5 supplies only bid/ask quotes for this instrument (no executed "
    "trades with buy/sell aggressor flags). These metrics require genuine "
    "trade-level data and are never derived from quotes."
)


def _provenance(metric, symbol, *, available, source, method, timestamp, validation, value=None, reason=None):
    return {
        "metric": metric,
        "instrument": symbol,
        "available": available,
        "value": value,
        "source": source,
        "method": method,
        "timestamp": timestamp,
        "validation": validation,
        "reason": reason,
    }


def build_bar_profile(bars: list, tick_size: float, row_size: Optional[float] = None) -> Optional[dict]:
    """TPO profile from 30-minute OHLC bars (see module docstring)."""
    if not bars:
        return None
    if tick_size is None or tick_size <= 0:
        raise ValueError("A positive broker tick size is required.")

    high = max(b["high"] for b in bars)
    low = min(b["low"] for b in bars)

    if row_size is None:
        span_ticks = max(1, round((high - low) / tick_size))
        row_ticks = max(1, math.ceil(span_ticks / TARGET_ROWS))
    else:
        row_ticks = max(1, round(row_size / tick_size))
    row = row_ticks * tick_size

    def row_index(price):
        return math.floor(round(price / tick_size) / row_ticks)

    counts = {}
    for bar in bars:
        for index in range(row_index(bar["low"]), row_index(bar["high"]) + 1):
            counts[index] = counts.get(index, 0) + 1

    indices = sorted(counts)
    total = sum(counts.values())
    centre = (indices[0] + indices[-1]) / 2
    poc = min(indices, key=lambda i: (-counts[i], abs(i - centre), i))

    included = {poc}
    covered = counts[poc]
    upper, lower = poc + 1, poc - 1
    target = total * VALUE_AREA_PERCENT / 100
    while covered < target and (upper <= indices[-1] or lower >= indices[0]):
        up = counts.get(upper, 0) if upper <= indices[-1] else -1
        down = counts.get(lower, 0) if lower >= indices[0] else -1
        if up >= down:
            included.add(upper); covered += max(up, 0); upper += 1
        else:
            included.add(lower); covered += max(down, 0); lower -= 1

    def price(index):
        return round(index * row, 10)

    return {
        "row_size": round(row, 10),
        "tpo_total": total,
        "poc": round(price(poc) + row / 2, 10),
        "poc_row": {"low": price(poc), "high": price(poc + 1)},
        "vah": price(max(included) + 1),
        "val": price(min(included)),
        "high": high,
        "low": low,
        "periods": len(bars),
        "rows": [
            {"price_low": price(i), "price_high": price(i + 1), "tpo_count": counts.get(i, 0),
             "in_value_area": i in included, "is_poc": i == poc}
            for i in range(indices[-1], indices[0] - 1, -1)
        ],
    }


def value_migration(current: Optional[dict], previous: Optional[dict]) -> dict:
    if not current or not previous:
        return {"state": "unknown", "message": "Needs two sessions with a profile."}
    if current["val"] > previous["vah"]:
        state, msg = "higher_separated", "Value moved higher with no overlap."
    elif current["vah"] < previous["val"]:
        state, msg = "lower_separated", "Value moved lower with no overlap."
    elif current["poc"] > previous["poc"]:
        state, msg = "higher_overlapping", "Value overlaps the prior session and the POC is higher."
    elif current["poc"] < previous["poc"]:
        state, msg = "lower_overlapping", "Value overlaps the prior session and the POC is lower."
    else:
        state, msg = "unchanged", "POC unchanged from the prior session."
    return {"state": state, "message": msg}


class AMTService:
    def __init__(self, gateway: MT5Gateway = default_gateway, candles: CandleService = default_candles):
        self.gateway = gateway
        self.candles = candles
        self.strategy_engine = StrategyEngine()
        self._capabilities = {}

    # ---------------- order-flow capability ----------------

    def order_flow_capability(self, symbol: str) -> dict:
        cached = self._capabilities.get(symbol)
        if cached and time.monotonic() - cached[0] < CAPABILITY_TTL_SECONDS:
            return cached[1]

        result = {"symbol": symbol, "genuine_trade_data": False, "checked_at": datetime.now(timezone.utc).isoformat()}
        if not self.gateway.ensure_connected():
            result["reason"] = "MT5 not connected."
            return result

        since = datetime.now(timezone.utc) - timedelta(hours=1)
        ticks = self.gateway.call("copy_ticks_from", symbol, since, 2000, COPY_TICKS_TRADE)
        count = 0 if ticks is None else len(ticks)
        flagged = 0
        if count:
            flagged = sum(1 for t in ticks if int(t["flags"]) & (TICK_FLAG_BUY | TICK_FLAG_SELL))
        result.update({
            "trade_ticks_last_hour": count,
            "aggressor_flagged_ticks": flagged,
            "genuine_trade_data": flagged > 0,
            "reason": None if flagged else ORDER_FLOW_UNAVAILABLE_REASON,
        })
        self._capabilities[symbol] = (time.monotonic(), result)
        return result

    # ---------------- analysis ----------------

    def analyse(self, symbol: str, now: Optional[datetime] = None) -> dict:
        now = now or datetime.now(timezone.utc)
        stamp = now.isoformat()

        spec = as_dict(self.gateway.call("symbol_info", symbol)) if self.gateway.ensure_connected() else {}
        if not spec:
            return {"symbol": symbol, "status": "unavailable", "reason": self.gateway.last_error or "Symbol not available from MT5.", "checked_at": stamp}

        tick_size = spec.get("trade_tick_size") or spec.get("point")
        params = CFD_ANALYSIS_PARAMETERS.get(symbol)
        row_size = params.tpo_row_size_points if params else None

        candles = self.candles.get_candles(symbol, "M30", 200)
        bars = candles["bars"]

        session_date = analytical_session_date(now)
        start, end = analytical_day_window(session_date)
        prev_start, prev_end = analytical_day_window(session_date - timedelta(days=1))
        current_bars = [b for b in bars if start.timestamp() <= b["time"] < end.timestamp()]
        previous_bars = [b for b in bars if prev_start.timestamp() <= b["time"] < prev_end.timestamp()]
        if not previous_bars:
            # Weekend/holiday: use the latest earlier session that has bars.
            earlier = [b for b in bars if b["time"] < start.timestamp()]
            if earlier:
                last_date = analytical_session_date(datetime.fromtimestamp(earlier[-1]["time"], timezone.utc))
                prev_start, prev_end = analytical_day_window(last_date)
                previous_bars = [b for b in earlier if prev_start.timestamp() <= b["time"] < prev_end.timestamp()]

        current = build_bar_profile(current_bars, tick_size, row_size) if current_bars else None
        previous = build_bar_profile(previous_bars, tick_size, row_size) if previous_bars else None
        last_close = bars[-1]["close"] if bars else None
        reference = previous or current

        provenance = []
        method = "TPO from broker M30 OHLC ranges; 70% value area grown from POC"
        for name, profile, label in (("current_profile", current, "current session"), ("previous_profile", previous, "previous session")):
            provenance.append(_provenance(
                name, symbol, available=profile is not None, source="MT5 copy_rates M30 (broker OHLC)",
                method=method, timestamp=stamp,
                validation="computed" if profile else "insufficient_data",
                value={k: profile[k] for k in ("poc", "vah", "val", "periods")} if profile else None,
                reason=None if profile else f"No M30 bars for the {label}.",
            ))

        regime = None
        if reference and last_close:
            buffer = params.regime_buffer_points if params else reference["row_size"]
            try:
                regime = MarketRegimeClassifier(transition_buffer=buffer).classify(last_close, reference["vah"], reference["val"])
            except ValueError as error:
                regime = {"regime": "unknown", "message": str(error)}
        provenance.append(_provenance(
            "market_regime", symbol, available=regime is not None, source="MT5 broker OHLC + value area",
            method="MarketRegimeClassifier(last close vs previous-session value area)", timestamp=stamp,
            validation="computed" if regime else "insufficient_data", value=regime,
        ))

        acceptance = None
        if previous and current_bars:
            engine = BreakoutAcceptanceEngine(required_closes=2)
            for bar in current_bars:
                acceptance = engine.process_bar(
                    {"close": bar["close"], "timestamp": datetime.fromtimestamp(bar["time"], timezone.utc)},
                    previous["vah"], previous["val"],
                )
        provenance.append(_provenance(
            "acceptance", symbol, available=acceptance is not None, source="MT5 broker OHLC + previous value area",
            method="BreakoutAcceptanceEngine (2 consecutive M30 closes outside value)", timestamp=stamp,
            validation="computed" if acceptance else "insufficient_data", value=acceptance,
        ))

        migration = value_migration(current, previous)
        provenance.append(_provenance(
            "value_migration", symbol, available=migration["state"] != "unknown", source="MT5 broker OHLC",
            method="Current vs previous session value area and POC", timestamp=stamp,
            validation="computed" if migration["state"] != "unknown" else "insufficient_data", value=migration,
        ))

        capability = self.order_flow_capability(symbol)
        for metric in ORDER_FLOW_METRICS:
            provenance.append(_provenance(
                metric, symbol, available=False,
                source="MT5 executed-trade ticks" if capability["genuine_trade_data"] else "none",
                method="Requires genuine executed trades with aggressor side", timestamp=stamp,
                validation="unavailable",
                reason=capability.get("reason") or "Genuine trade ticks exist but this metric is not wired for this instrument yet.",
            ))

        strategies = None
        if reference and last_close:
            raw = self.strategy_engine.evaluate_all(
                current_price=last_close, vah=reference["vah"], val=reference["val"],
                breakout_accepted=bool(acceptance and acceptance.get("breakout_accepted")),
            )
            strategies = {}
            for name, result in raw.items():
                annotated = dict(result)
                if not capability["genuine_trade_data"] and result["status"] in ("awaiting_confirmation", "insufficient_data", "not_eligible"):
                    annotated["order_flow_inputs"] = "unavailable"
                    annotated["note"] = (
                        "Order-flow confirmations (CVD, absorption, footprint, tape speed, "
                        "large orders) are unavailable, so this model cannot confirm a signal."
                    )
                strategies[name] = annotated

        return {
            "symbol": symbol,
            "status": "ok" if current or previous else "no_data",
            "checked_at": stamp,
            "session": {"rule": "analytical day (New York 18:00 roll)", "date": session_date.isoformat(),
                        "start": start.isoformat(), "end": end.isoformat()},
            "last_close": last_close,
            "tick_size": tick_size,
            "row_size_source": "configured" if params else "automatic (~40 rows across the session range)",
            "current_profile": current,
            "previous_profile": previous,
            "value_migration": migration,
            "acceptance": acceptance,
            "regime": regime,
            "order_flow": capability,
            "strategies": strategies,
            "provenance": provenance,
            "profile_label": "Market Profile (TPO) from broker M30 OHLC",
        }


amt_service = AMTService()
