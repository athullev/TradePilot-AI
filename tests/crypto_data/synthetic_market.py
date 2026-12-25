"""
Broker-independent synthetic crypto market for the data-engine tests: deterministic candles and
quotes per instrument with its own trading schedule, price level and tick size, plus fault injection.
No MT5, no network. Symbol names are arbitrary test labels, not assumptions about any broker.
"""
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from services.crypto_data.sources import FetchResult, QuoteResult

SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}


def always_open(t: int) -> bool:
    return True


def daily_maintenance(hour: int = 21) -> Callable[[int], bool]:
    """Closed every day during one UTC hour."""
    return lambda t: datetime.fromtimestamp(t, timezone.utc).hour != hour


def weekend_pause(t: int) -> bool:
    """Closed all Saturday and Sunday before 12:00 UTC."""
    d = datetime.fromtimestamp(t, timezone.utc)
    return not (d.weekday() == 5 or (d.weekday() == 6 and d.hour < 12))


@dataclass
class SyntheticInstrument:
    symbol: str
    base: float
    tick: float
    digits: int
    is_open: Callable[[int], bool] = always_open
    spread_points: int = 30
    listed_since: Optional[int] = None          # no bars before this time (short history)

    def price(self, t: int) -> float:
        p = self.base * (1 + 0.02 * math.sin(t / 604800 * 2 * math.pi) + 0.002 * math.sin(t / 3600.0))
        return round(round(p / self.tick) * self.tick, self.digits)

    def bar_exists(self, t: int, seconds: int) -> bool:
        if self.listed_since is not None and t < self.listed_since:
            return False
        step = min(seconds, 60)
        return any(self.is_open(t + k) for k in range(0, seconds, step))

    def bar(self, t: int, seconds: int) -> Dict[str, Any]:
        o, c = self.price(t), self.price(t + seconds)
        pad = 3 * self.tick
        return {"time": t, "open": o, "high": round(max(o, c) + pad, self.digits),
                "low": round(min(o, c) - pad, self.digits), "close": c, "tick_volume": 100 + t % 7,
                "spread": self.spread_points + (t // 60) % 3, "real_volume": 0}


@dataclass
class SyntheticSource:
    instruments: Dict[str, SyntheticInstrument]
    clock: Callable[[], float]
    faults: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    calls: List[tuple] = field(default_factory=list)
    time_basis: str = "UTC"

    def fetch_bars(self, symbol: str, timeframe: str, count: int) -> FetchResult:
        self.calls.append(("fetch_bars", symbol, timeframe, count))
        f = self.faults.get(symbol, {})
        if f.get("raise"):
            raise RuntimeError("synthetic transport failure")
        if f.get("error") or symbol not in self.instruments:
            return FetchResult(symbol, timeframe, [], error={"class": "IPC_TIMEOUT", "transient": True,
                                                             "message": "synthetic"})
        inst = self.instruments[symbol]
        seconds = SECONDS[timeframe]
        now = int(self.clock())
        end = min(now, int(f.get("stop_at", now)))
        t = (end // seconds) * seconds              # forming bar (or the bar at the stop time)
        rows: List[Dict[str, Any]] = []
        horizon = t - 400 * 86400              # like copy_rates_from_pos: the last `count` bars that exist
        while len(rows) < count and t > horizon:
            if inst.listed_since is not None and t + seconds <= inst.listed_since:
                break
            if inst.bar_exists(t, seconds) and t not in f.get("drop", ()):
                rows.append(inst.bar(t, seconds))
            t -= seconds
        rows.reverse()
        if f.get("revise_last"):
            rows[-3] = {**rows[-3], "close": round(rows[-3]["close"] + inst.tick, inst.digits),
                        "high": round(rows[-3]["high"] + inst.tick, inst.digits)}         # an already-stored bar
        for _ in range(f.get("duplicates", 0)):
            rows.insert(len(rows) // 2, dict(rows[len(rows) // 2]))
        for k in range(f.get("conflicts", 0)):
            i = len(rows) // 3 + k
            rows.insert(i, {**rows[i], "close": round(rows[i]["close"] + 5 * inst.tick, inst.digits),
                            "high": round(rows[i]["high"] + 5 * inst.tick, inst.digits)})
        if f.get("invalid"):
            i = len(rows) // 4
            rows[i] = {**rows[i], "high": rows[i]["low"] - inst.tick}             # high below low
            rows[i + 1] = {**rows[i + 1], "open": float("nan")}
            rows[i + 2] = {**rows[i + 2], "close": -1.0}
        if f.get("misaligned"):
            i = len(rows) // 5
            rows[i] = {**rows[i], "time": rows[i]["time"] + 7}
        if f.get("future"):
            rows.append({**rows[-1], "time": rows[-1]["time"] + 50 * seconds})
        if f.get("shuffle"):
            rows[5], rows[6] = rows[6], rows[5]
        served = f.get("wrong_symbol", symbol)
        return FetchResult(served, timeframe, rows, time_basis=f.get("time_basis", self.time_basis))

    def quote(self, symbol: str) -> QuoteResult:
        self.calls.append(("quote", symbol))
        f = self.faults.get(symbol, {})
        if f.get("raise") or f.get("no_quote") or symbol not in self.instruments:
            return QuoteResult(symbol, False, error={"class": "NOT_FOUND"})
        inst = self.instruments[symbol]
        now = int(self.clock())
        t = min(now, int(f.get("stop_at", now)))
        while not inst.is_open(t):
            t -= 60
        bid = inst.price(t)
        spread = inst.spread_points * f.get("spread_mult", 1)
        ask = round(bid + spread * inst.tick, inst.digits)
        if f.get("crossed_quote"):
            bid, ask = ask, bid
        return QuoteResult(f.get("wrong_symbol", symbol), True, bid=bid, ask=ask, time=float(t))


def registry_meta(name: str, inst: Optional[SyntheticInstrument] = None, path: str = "Crypto\\", calc: int = 2,
                  visible: bool = True, **over) -> Dict[str, Any]:
    tick = inst.tick if inst else 0.01
    digits = inst.digits if inst else 2
    meta = {"name": name, "path": path + name, "description": name, "currency_base": "USD", "currency_profit": "USD",
            "currency_margin": "USD", "trade_calc_mode": calc, "trade_mode": 4, "trade_exemode": 2, "digits": digits,
            "point": tick, "trade_tick_size": tick, "trade_tick_value": tick, "trade_contract_size": 1.0,
            "volume_min": 0.01, "volume_max": 10.0, "volume_step": 0.01, "trade_stops_level": 0,
            "trade_freeze_level": 0, "expiration_time": 0, "spread": 30, "spread_float": True, "visible": visible,
            "custom": False, "exchange": "", "isin": "", "basis": ""}
    meta.update(over)
    return meta
