"""
Read-only MT5 market-data port for the Elliott subsystem (spec E, H1, H2).

By default every call goes through ``mt5_isolation.IsolatedMT5Gateway``: a
dedicated worker process with a hard per-call timeout, serialization,
throttling and a circuit breaker (Phase 1). The worker attaches to the
already-running terminal without credentials. This port itself never calls
initialize, login or shutdown, and never reads account details. Setting
TRADEPILOT_ELLIOTT_MT5_ISOLATION=shared restores the legacy behaviour (the
host's in-process ``MT5Gateway``, with no timeout); this is not recommended.

Allowlisted functions only. Any other name - including order_send,
order_check, positions_get and orders_get - raises ``ForbiddenCallError``
before reaching the gateway. ``symbol_select`` mutates Market Watch and is
disabled unless TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT=1.
"""

from __future__ import annotations

import logging
import os
import re
import time as _time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .mt5_isolation import IsolationError
from .records import Bar

logger = logging.getLogger(__name__)

READ_ONLY_CALLS = frozenset({
    "terminal_info", "version", "last_error", "symbols_total", "symbols_get", "symbol_info",
    "symbol_info_tick", "copy_rates_from_pos", "copy_rates_range", "copy_rates_from",
})
GATED_CALLS = frozenset({"symbol_select"})
FORBIDDEN_CALLS = frozenset({"order_send", "order_check", "positions_get", "orders_get", "initialize", "login",
                             "shutdown", "account_info", "order_calc_margin", "order_calc_profit",
                             "positions_total", "orders_total", "history_orders_get", "history_deals_get"})

# Official MetaTrader5 timeframe constants (documented values), used only when the installed
# package does not expose the TIMEFRAME_* attribute; such a resolution is reported UNVERIFIED.
DOCUMENTED_TIMEFRAMES = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 16385, "H4": 16388, "D1": 16408,
                         "W1": 32769, "MN1": 49153}
TIMEFRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400,
                     "W1": 604800, "MN1": 2592000}

ERROR_CLASSES = {
    1: ("OK", False), -1: ("GENERIC_FAIL", True), -2: ("INVALID_PARAMS", False), -3: ("NO_MEMORY", True),
    -4: ("NOT_FOUND", False), -5: ("INVALID_VERSION", False), -6: ("AUTH_FAILED", False),
    -7: ("UNSUPPORTED", False), -8: ("AUTO_TRADING_DISABLED", False), -10000: ("INTERNAL_FAIL", True),
    -10001: ("IPC_SEND_FAIL", True), -10002: ("IPC_RECEIVE_FAIL", True), -10003: ("IPC_INIT_FAIL", True),
    -10004: ("IPC_NO_CONNECTION", True), -10005: ("IPC_TIMEOUT", True),
}
MIN_PACKAGE_VERSION = (5, 0, 45)


class ForbiddenCallError(PermissionError):
    pass


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def classify_error(err: Any) -> Dict[str, Any]:
    code, message = None, None
    if isinstance(err, (tuple, list)) and err:
        code = err[0]
        message = err[1] if len(err) > 1 else None
    name, transient = ERROR_CLASSES.get(code, ("UNKNOWN", False))
    # Never echo account identifiers that a terminal message might contain.
    safe = re.sub(r"\d{5,}", "<redacted>", str(message)) if message else None
    return {"code": code, "class": name, "transient": transient, "message": safe}


CATEGORY_RULES: Tuple[Tuple[str, re.Pattern], ...] = (
    ("CRYPTO", re.compile(r"crypto|bitcoin|\bbtc|\beth|ltc|xrp|doge|sol(ana)?\b", re.I)),
    ("METALS", re.compile(r"metal|\bxau|\bxag|\bxpt|\bxpd|gold|silver|platinum|palladium", re.I)),
    ("ENERGY", re.compile(r"energ|oil|brent|wti|natgas|natural gas|\bxng|\bxbr|\bxti|ukoil|usoil", re.I)),
    ("COMMODITIES", re.compile(r"commodit|agri|softs|coffee|cocoa|sugar|wheat|corn|soy|cotton|copper", re.I)),
    ("INDICES", re.compile(r"ind(ex|ices|exes)|\bus30|ustec|nas100|nasdaq ?100|spx|sp500|us500|dax|ger\d|uk100|jp225|"
                           r"hk50|aus200|stoxx|cac|fra40", re.I)),
    ("ETFS", re.compile(r"\betf", re.I)),
    ("FX", re.compile(r"forex|\bfx\b|currenc", re.I)),
)
CALC_MODE_CATEGORY = {0: "FX", 5: "FX", 1: "FUTURES", 33: "FUTURES", 34: "FUTURES", 32: "EQUITIES",
                      36: "EQUITIES", 35: "BONDS", 37: "BONDS"}
EXCHANGE_CALC_MODES = {1, 32, 33, 34, 35, 36, 37}


def classify_symbol(meta: Dict[str, Any]) -> Dict[str, Any]:
    """Category only where metadata supports it; UNKNOWN is valid. Returns the evidence used."""
    path = str(meta.get("path") or "")
    text = " ".join(str(meta.get(k) or "") for k in ("path", "description", "name"))
    calc = meta.get("trade_calc_mode")
    if meta.get("expiration_time"):
        return {"category": "FUTURES", "basis": "expiration_time present"}
    if calc in EXCHANGE_CALC_MODES:
        cat = CALC_MODE_CATEGORY[calc]
        if cat == "EQUITIES" and re.search(r"\betf", text, re.I):
            return {"category": "ETFS", "basis": "exchange-stock calc mode with ETF description"}
        return {"category": cat, "basis": f"exchange trade_calc_mode={calc}"}
    for cat, rx in CATEGORY_RULES:
        if rx.search(path):
            return {"category": cat, "basis": f"path matches {cat}"}
    if calc in CALC_MODE_CATEGORY:
        cat = CALC_MODE_CATEGORY[calc]
        if cat == "EQUITIES" and re.search(r"\betf", text, re.I):
            return {"category": "ETFS", "basis": "exchange-stock calc mode with ETF description"}
        return {"category": cat, "basis": f"trade_calc_mode={calc}"}
    for cat, rx in CATEGORY_RULES:
        if rx.search(text):
            return {"category": cat, "basis": f"description matches {cat}"}
    name = str(meta.get("name") or "")
    if re.fullmatch(r"[A-Z]{6}", name) and meta.get("currency_profit") and meta.get("currency_base") \
            and name[:3] == meta.get("currency_base") and name[3:] == meta.get("currency_profit"):
        return {"category": "FX", "basis": "six-letter name equals base+profit currencies"}
    return {"category": "UNKNOWN", "basis": "insufficient metadata"}


SYMBOL_FIELDS = ("name", "path", "description", "currency_base", "currency_profit", "currency_margin",
                 "trade_calc_mode", "trade_mode", "trade_exemode", "digits", "point", "trade_tick_size",
                 "trade_tick_value", "trade_tick_value_profit", "trade_tick_value_loss", "trade_contract_size",
                 "volume_min", "volume_max", "volume_step", "trade_stops_level", "trade_freeze_level",
                 "expiration_time", "start_time", "visible", "select", "custom", "exchange", "isin", "basis",
                 "spread", "spread_float")


def _as_dict(record: Any) -> Dict[str, Any]:
    if record is None:
        return {}
    if hasattr(record, "_asdict"):
        return dict(record._asdict())
    if isinstance(record, dict):
        return dict(record)
    return {k: getattr(record, k) for k in dir(record) if not k.startswith("_")}


def symbol_metadata(record: Any) -> Dict[str, Any]:
    raw = _as_dict(record)
    meta = {k: raw.get(k) for k in SYMBOL_FIELDS if k in raw}
    meta["category"], meta["category_basis"] = (lambda c: (c["category"], c["basis"]))(classify_symbol(meta))
    return meta


@dataclass
class RatesResult:
    symbol: str
    timeframe: str
    bars: List[Bar]                 # completed bars only
    forming: Optional[Bar]          # last bar from the terminal, possibly still forming
    requested: int
    received: int
    time_basis: str
    error: Optional[Dict[str, Any]] = None
    duplicates_collapsed: int = 0   # identical repeated rows collapsed by timestamp (F-T06)


class ReadOnlyMT5Port:
    def __init__(self, gateway: Any = None, allow_symbol_select: Optional[bool] = None, clock=_time.time):
        self._gateway = gateway
        self.allow_symbol_select = (_flag("TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT", False)
                                    if allow_symbol_select is None else allow_symbol_select)
        self.clock = clock
        self.calls: List[str] = []

    @property
    def gateway(self):
        if self._gateway is None:
            if os.environ.get("TRADEPILOT_ELLIOTT_MT5_ISOLATION", "process").strip().lower() == "shared":
                from services.mt5_gateway import gateway as shared
            else:
                from .mt5_isolation import shared_gateway
                shared = shared_gateway()
            self._gateway = shared
        return self._gateway

    def isolation_health(self) -> Optional[Dict[str, Any]]:
        health = getattr(self._gateway, "health", None)
        return health() if callable(health) else None

    # ---------------- guarded call ----------------

    def _check(self, name: str) -> None:
        if name in FORBIDDEN_CALLS or (name not in READ_ONLY_CALLS and name not in GATED_CALLS):
            raise ForbiddenCallError(f"{name} is not permitted on the Elliott read-only port.")
        if name in GATED_CALLS and not self.allow_symbol_select:
            raise ForbiddenCallError("symbol_select is disabled (TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT).")
        self.calls.append(name)

    def _call(self, name: str, *args, **kwargs):
        self._check(name)
        return self.gateway.call(name, *args, **kwargs)

    def last_error(self) -> Dict[str, Any]:
        try:
            return classify_error(self._call("last_error"))
        except Exception as error:  # pragma: no cover - defensive
            return {"code": None, "class": "UNKNOWN", "transient": False, "message": type(error).__name__}

    # ---------------- capability ----------------

    def status(self) -> Dict[str, Any]:
        try:
            nowait = getattr(self.gateway, "call_nowait", None)
            if callable(nowait):
                self._check("terminal_info")
                info = nowait("terminal_info")
            else:
                info = self._call("terminal_info")
        except IsolationError as error:
            if error.error["class"] == "BUSY":
                return {"state": "BUSY", "reason": "MT5 worker busy with a scan request; not re-probed.",
                        "last_known": error.error.get("last_known"), "isolation": self.isolation_health()}
            return {"state": "UNAVAILABLE", "reason": error.error["class"], "error": error.error,
                    "isolation": self.isolation_health()}
        except Exception as error:
            return {"state": "UNAVAILABLE", "reason": type(error).__name__}
        if info is None:
            return {"state": "DISCONNECTED", "error": self.last_error(),
                    "note": "Waiting for the application's MT5 connection; this port never initializes a terminal."}
        d = _as_dict(info)
        return {"state": "CONNECTED", "build": d.get("build"), "connected": d.get("connected"),
                "package": package_version(), "isolation": self.isolation_health()}

    def resolve_timeframe(self, name: str) -> Dict[str, Any]:
        if name not in DOCUMENTED_TIMEFRAMES:
            return {"timeframe": name, "supported": False, "reason": "Not in the documented capability set."}
        client = getattr(self.gateway, "client", None)
        value = getattr(client, f"TIMEFRAME_{name}", None) if client is not None else None
        if value is not None:
            ok = value == DOCUMENTED_TIMEFRAMES[name]
            return {"timeframe": name, "supported": True, "value": int(value), "verified": True,
                    "matches_documentation": ok, "seconds": TIMEFRAME_SECONDS[name]}
        return {"timeframe": name, "supported": True, "value": DOCUMENTED_TIMEFRAMES[name], "verified": False,
                "seconds": TIMEFRAME_SECONDS[name], "reason": "Package constant not exposed; documented value used."}

    # ---------------- discovery ----------------

    def discover(self) -> Dict[str, Any]:
        """Full universe via symbols_get() with no group filter (non-lossy by construction)."""
        total = None
        try:
            total = self._call("symbols_total")
        except ForbiddenCallError:
            raise
        except Exception:
            total = None
        try:
            records = self._call("symbols_get")
        except IsolationError as error:
            return {"ok": False, "error": error.error, "symbols": [], "total_reported": total}
        if records is None:
            return {"ok": False, "error": self.last_error(), "symbols": [], "total_reported": total}
        symbols = [symbol_metadata(r) for r in records]
        complete = total is None or total == len(symbols)
        return {"ok": True, "symbols": symbols, "total_reported": total, "received": len(symbols),
                "complete": complete, "filter": None,
                "note": None if complete else "symbols_total differs from symbols_get length; scope reported."}

    def symbol_visible(self, symbol: str) -> Optional[bool]:
        """Current Market Watch visibility (cheap; never triggers a history download). None if unknown."""
        try:
            info = self._call("symbol_info", symbol)
        except IsolationError:
            return None
        if info is None:
            return None
        return bool(_as_dict(info).get("visible"))

    def quote(self, symbol: str) -> Dict[str, Any]:
        try:
            tick = self._call("symbol_info_tick", symbol)
        except IsolationError as error:
            return {"symbol": symbol, "available": False, "error": error.error}
        if tick is None:
            return {"symbol": symbol, "available": False, "error": self.last_error()}
        d = _as_dict(tick)
        server_msc = d.get("time_msc") or (d.get("time", 0) * 1000)
        utc = self._to_utc(server_msc / 1000.0)
        age = None if utc is None else max(0.0, self.clock() - utc)
        return {"symbol": symbol, "available": True, "bid": d.get("bid"), "ask": d.get("ask"),
                "time": utc, "time_basis": "UTC" if utc is not None else "BROKER_SERVER_CLOCK",
                "server_time": server_msc / 1000.0, "age_seconds": age}

    def select(self, symbol: str) -> bool:
        return bool(self._call("symbol_select", symbol, True))

    # ---------------- history ----------------

    def _to_utc(self, server_seconds: float) -> Optional[float]:
        offset = getattr(self.gateway, "offset_hours", None)
        if offset is None:
            return None
        return float(server_seconds) - float(offset) * 3600.0

    def rates(self, symbol: str, timeframe: str, count: int) -> RatesResult:
        tf = self.resolve_timeframe(timeframe)
        if not tf["supported"]:
            return RatesResult(symbol, timeframe, [], None, count, 0, "NONE",
                               {"class": "UNSUPPORTED_TIMEFRAME", "transient": False, "message": tf["reason"]})
        try:
            raw = self._call("copy_rates_from_pos", symbol, tf["value"], 0, int(count))
        except IsolationError as error:
            return RatesResult(symbol, timeframe, [], None, count, 0, "NONE", error.error)
        if raw is None or len(raw) == 0:
            return RatesResult(symbol, timeframe, [], None, count, 0, "NONE", self.last_error())
        names = raw.dtype.names if hasattr(raw, "dtype") else tuple(raw[0].keys())
        seconds = TIMEFRAME_SECONDS[timeframe]
        offset_known = getattr(self.gateway, "offset_hours", None) is not None
        basis = "UTC" if offset_known else "BROKER_SERVER_CLOCK"
        rows = []
        for row in raw:
            get = (lambda k: row[k].item() if hasattr(row[k], "item") else row[k])
            t = int(get("time"))
            t = int(self._to_utc(t)) if offset_known else t
            rows.append((t, float(get("open")), float(get("high")), float(get("low")), float(get("close")),
                         int(get("tick_volume")), int(get("spread")) if "spread" in names else None,
                         int(get("real_volume")) if "real_volume" in names and get("real_volume") else None))
        rows.sort(key=lambda r: r[0])
        # F-T06: "Reject contradictory duplicates. Collapse identical repeats by key only within
        # the same revision." Rows sharing a timestamp must agree on OHLC.
        dedup: Dict[int, tuple] = {}
        conflicts = []
        for r in rows:
            prev = dedup.get(r[0])
            if prev is not None and prev[1:5] != r[1:5]:
                conflicts.append(r[0])
            dedup.setdefault(r[0], r)
        if conflicts:
            return RatesResult(symbol, timeframe, [], None, count, len(rows), basis,
                               {"class": "CONTRADICTORY_DUPLICATE", "transient": False,
                                "message": f"{len(set(conflicts))} timestamp(s) carry conflicting OHLC rows; "
                                           f"earliest {min(conflicts)}."})
        collapsed = len(rows) - len(dedup)
        rows = [dedup[t] for t in sorted(dedup)]
        bars = [Bar(index=i, time=r[0], open=r[1], high=r[2], low=r[3], close=r[4], tick_volume=r[5],
                    spread_points=r[6], real_volume=r[7],
                    available_at=r[0] + seconds if timeframe != "MN1" else None, final=True)
                for i, r in enumerate(rows)]
        # The last bar returned by copy_rates_from_pos(pos=0) is the current bar: treat it as forming.
        forming = None
        if bars:
            last = bars.pop()
            forming = Bar(index=last.index, time=last.time, open=last.open, high=last.high, low=last.low,
                          close=last.close, tick_volume=last.tick_volume, spread_points=last.spread_points,
                          final=False)
        if timeframe == "MN1":
            # MN1 availability is the next bar's open (actual broker boundary), never a synthetic 30 days.
            fixed = []
            for i, b in enumerate(bars):
                nxt = bars[i + 1].time if i + 1 < len(bars) else (forming.time if forming else None)
                fixed.append(Bar(index=b.index, time=b.time, open=b.open, high=b.high, low=b.low, close=b.close,
                                 tick_volume=b.tick_volume, spread_points=b.spread_points,
                                 real_volume=b.real_volume, available_at=nxt, final=nxt is not None))
            bars = [b for b in fixed if b.final]
        return RatesResult(symbol, timeframe, bars, forming, count, len(rows), basis,
                           duplicates_collapsed=collapsed)


def package_version() -> Dict[str, Any]:
    try:
        import MetaTrader5 as mt5  # noqa: WPS433 - version probe only
        raw = getattr(mt5, "__version__", None)
    except Exception:
        return {"installed": False}
    parts = tuple(int(p) for p in re.findall(r"\d+", str(raw))[:3]) if raw else ()
    return {"installed": True, "version": raw, "supported": bool(parts) and parts >= MIN_PACKAGE_VERSION}


def _is_weekend_closure(start: int, end: int, seconds: int) -> bool:
    """
    A gap whose missing span lies entirely on Saturday/Sunday (in the bars' own clock) is a
    routine weekly closure, reported separately. Holidays and other closures stay gaps.
    """
    import datetime as _dt

    t = start + seconds
    while t < end:
        d = _dt.datetime.fromtimestamp(t, _dt.timezone.utc)
        # Saturday/Sunday, or Friday evening (UTC-based clocks close FX around 21:00-22:00 Friday).
        if not (d.weekday() >= 5 or (d.weekday() == 4 and d.hour >= 20)):
            return False
        t += max(seconds, 3600)
    return True


def quality_report(result: RatesResult, now: Optional[float] = None) -> Dict[str, Any]:
    """Requested vs received history, gaps, staleness. Gaps on closed markets are reported, not judged."""
    bars = result.bars
    seconds = TIMEFRAME_SECONDS.get(result.timeframe, 0)
    gaps, closures = [], 0
    for a, b in zip(bars, bars[1:]):
        if seconds and b.time - a.time > seconds and result.timeframe not in ("MN1", "W1"):
            if _is_weekend_closure(a.time, b.time, seconds):
                closures += 1
                continue
            gaps.append({"from": a.time, "to": b.time, "missing_bars": (b.time - a.time) // seconds - 1})
    bad = sum(1 for b in bars if not (b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high))
    last = bars[-1].time if bars else None
    stale = None
    freshness = "NOT_CHECKED"
    if result.time_basis != "UTC":
        # Bar times are broker-server clock with an unknown UTC offset (spec E3): comparing them
        # with the host UTC clock would be biased by the offset, so staleness is not judged.
        freshness = "UNKNOWN_OFFSET"
    elif now is not None and last is not None and seconds:
        stale = (now - (last + seconds)) > 3 * seconds
        freshness = "STALE" if stale else "FRESH"
    return {"requested": result.requested, "received": result.received, "completed": len(bars),
            "first": bars[0].time if bars else None, "last": last, "gaps": len(gaps), "gap_sample": gaps[:10],
            "last_gap": gaps[-1] if gaps else None,
            "weekend_closures": closures,
            "invalid_ohlc": bad, "clean_ratio": (1 - bad / len(bars)) if bars else None,
            "coverage": (len(bars) / result.requested) if result.requested else None,
            "stale": stale, "freshness": freshness, "time_basis": result.time_basis,
            "terminal_limited": result.received < result.requested}
