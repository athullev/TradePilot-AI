"""
Broker OHLC candles from MT5 ``copy_rates_from_pos``.

- Source: the broker's own bars (built by MT5 from bid prices for these
  CFD/forex/stock symbols). Labelled "Broker OHLC", distinct from the
  quote-derived midpoint candles of /market-data/quote-bars.
- ``tick_volume`` is the number of price updates, not traded volume.
  ``real_volume`` is reported only when the broker supplies a non-zero
  value.
- Bar times are in the broker server clock and are converted to UTC with
  the configured server offset (D1 bars therefore start at the broker's
  midnight, not UTC midnight).
- Caching: the first request loads up to ``limit`` bars; later requests
  fetch only the last few bars and merge them (incremental update of the
  forming bar). Full history is never re-downloaded on each poll.
- Gaps: consecutive bars further apart than one timeframe are reported.
  Most gaps are market closures (nights, weekends, holidays); they are
  listed, never filled.
"""

import threading
import time
from typing import Optional

from services.mt5_gateway import TIMEFRAMES, MT5Gateway, gateway as default_gateway


MAX_BARS = 2000
INCREMENTAL_BARS = 3
REFRESH_MIN_SECONDS = 1.0
SOURCE_LABEL = "Broker OHLC (MT5 copy_rates)"
NOTES = [
    "Open/high/low/close are the broker's own bars from MT5.",
    "tick_volume counts price updates; it is not traded volume.",
    "Times are UTC, converted from the broker server clock.",
    "Gaps are listed, never filled; most are market closures.",
]


class CandleError(ValueError):
    pass


class CandleService:
    def __init__(self, gateway: MT5Gateway = default_gateway):
        self.gateway = gateway
        self._lock = threading.Lock()
        self._cache = {}

    def get_candles(self, symbol: str, timeframe: str, limit: int = 500) -> dict:
        if timeframe not in TIMEFRAMES:
            raise CandleError(f"Unsupported timeframe {timeframe!r}. Use one of {', '.join(TIMEFRAMES)}.")
        if not 1 <= int(limit) <= MAX_BARS:
            raise CandleError(f"limit must be between 1 and {MAX_BARS}.")
        limit = int(limit)
        mt5_timeframe, seconds = TIMEFRAMES[timeframe]
        key = (symbol, timeframe)

        if not self.gateway.ensure_connected():
            cached = self._cache.get(key)
            return self._response(symbol, timeframe, seconds, cached["bars"][-limit:] if cached else [],
                                  status="disconnected" if not cached else "stale_cache")

        with self._lock:
            cached = self._cache.get(key)

        now = time.monotonic()
        if cached and len(cached["bars"]) >= limit:
            if now - cached["fetched_at"] >= REFRESH_MIN_SECONDS:
                latest = self._fetch(symbol, mt5_timeframe, INCREMENTAL_BARS)
                if latest is not None:
                    bars = self._merge(cached["bars"], latest)
                    cached = {"bars": bars[-MAX_BARS:], "fetched_at": now}
        else:
            fetched = self._fetch(symbol, mt5_timeframe, limit)
            if fetched is None:
                return self._response(symbol, timeframe, seconds, [], status="no_data",
                                      message=self.gateway.last_error or f"MT5 returned no bars for {symbol}.")
            cached = {"bars": fetched, "fetched_at": now}

        with self._lock:
            self._cache[key] = cached

        return self._response(symbol, timeframe, seconds, cached["bars"][-limit:], status="success")

    def _fetch(self, symbol: str, mt5_timeframe: int, count: int) -> Optional[list]:
        rates = self.gateway.call("copy_rates_from_pos", symbol, mt5_timeframe, 0, count)
        if rates is None or len(rates) == 0:
            return None
        names = rates.dtype.names if hasattr(rates, "dtype") else rates[0].keys()
        bars = []
        for row in rates:
            get = (lambda k: row[k].item() if hasattr(row[k], "item") else row[k])
            real_volume = get("real_volume") if "real_volume" in names else 0
            bars.append({
                "time": int(self.gateway.server_seconds_to_utc(get("time")).timestamp()),
                "open": float(get("open")),
                "high": float(get("high")),
                "low": float(get("low")),
                "close": float(get("close")),
                "tick_volume": int(get("tick_volume")),
                "spread_points": int(get("spread")) if "spread" in names else None,
                "real_volume": int(real_volume) if real_volume else None,
            })
        return bars

    @staticmethod
    def _merge(existing: list, latest: list) -> list:
        by_time = {bar["time"]: bar for bar in existing}
        for bar in latest:
            by_time[bar["time"]] = bar
        return [by_time[t] for t in sorted(by_time)]

    @staticmethod
    def find_gaps(bars: list, seconds: int) -> list:
        gaps = []
        for previous, current in zip(bars, bars[1:]):
            difference = current["time"] - previous["time"]
            if difference > seconds:
                gaps.append({
                    "after": previous["time"],
                    "before": current["time"],
                    "missing_bars": difference // seconds - 1,
                })
        return gaps

    def _response(self, symbol, timeframe, seconds, bars, *, status, message=None) -> dict:
        gaps = self.find_gaps(bars, seconds)
        return {
            "status": status,
            "message": message,
            "symbol": symbol,
            "timeframe": timeframe,
            "timeframe_seconds": seconds,
            "source": SOURCE_LABEL,
            "data_kind": "broker_ohlc",
            "bars": bars,
            "bar_count": len(bars),
            "last_bar_time": bars[-1]["time"] if bars else None,
            "gaps": {"count": len(gaps), "largest": max(gaps, key=lambda g: g["missing_bars"]) if gaps else None},
            "real_volume_available": any(b["real_volume"] for b in bars),
            "notes": NOTES,
        }


candle_service = CandleService()
