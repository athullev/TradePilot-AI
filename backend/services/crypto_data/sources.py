"""
Market-data sources for the multi-crypto data engine.

The engine never talks to MetaTrader 5 directly. It asks a ``MarketDataSource`` for candles and a
quote of ONE exact broker symbol at a time:

* ``PortSource`` adapts the existing read-only ``ReadOnlyMT5Port`` (the same port, gateway, worker
  isolation, launch containment and one-shot safeguards the Elliott scanner uses). It is only
  constructed by the operator runner (``run.py``); tests never construct it with a real terminal.
* Tests use a synthetic source with the same interface (``tests/crypto_data/synthetic_market.py``).

A source must return the symbol it actually served. The engine rejects a result whose symbol differs
from the one requested (cross-instrument contamination guard).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol


@dataclass
class FetchResult:
    symbol: str
    timeframe: str
    rows: List[Dict[str, Any]]                  # completed bars: time, open, high, low, close, tick_volume, spread
    time_basis: str = "UTC"                     # "UTC" or "BROKER_SERVER_CLOCK" (offset unknown)
    error: Optional[Dict[str, Any]] = None      # {"class": ..., "transient": bool, "message": ...}
    pre_issues: Dict[str, int] = field(default_factory=dict)   # issues the source already corrected


@dataclass
class QuoteResult:
    symbol: str
    available: bool
    bid: Optional[float] = None
    ask: Optional[float] = None
    time: Optional[float] = None                # UTC epoch seconds of the tick, if known
    time_basis: str = "UTC"
    error: Optional[Dict[str, Any]] = None


class MarketDataSource(Protocol):
    def fetch_bars(self, symbol: str, timeframe: str, count: int) -> FetchResult: ...

    def quote(self, symbol: str) -> QuoteResult: ...


class PortSource:
    """Adapter over ``ReadOnlyMT5Port``: read-only calls only (copy_rates_from_pos, symbol_info_tick)."""

    def __init__(self, port: Any):
        self.port = port

    def fetch_bars(self, symbol: str, timeframe: str, count: int) -> FetchResult:
        result = self.port.rates(symbol, timeframe, count)
        rows = [{"time": b.time, "open": b.open, "high": b.high, "low": b.low, "close": b.close,
                 "tick_volume": b.tick_volume, "spread": b.spread_points, "real_volume": b.real_volume}
                for b in result.bars]
        return FetchResult(symbol=result.symbol, timeframe=timeframe, rows=rows, time_basis=result.time_basis,
                           error=result.error if not rows else None,
                           pre_issues={"duplicates": result.duplicates_collapsed,
                                       "out_of_order": result.out_of_order, "misaligned": result.misaligned})

    def quote(self, symbol: str) -> QuoteResult:
        q = self.port.quote(symbol)
        return QuoteResult(symbol=q.get("symbol", symbol), available=bool(q.get("available")), bid=q.get("bid"),
                           ask=q.get("ask"), time=q.get("time"), time_basis=q.get("time_basis", "UTC"),
                           error=q.get("error"))
