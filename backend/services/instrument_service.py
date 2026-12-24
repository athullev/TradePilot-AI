"""
Instrument discovery (all symbols the terminal exposes), watchlist and
live quotes for watchlist symbols only.

- Discovery uses ``symbols_get`` and is cached (refreshed at most every
  ``DISCOVERY_TTL_SECONDS``). It does not subscribe to anything.
- Only watchlist symbols are added to MT5 Market Watch and quoted.
- "Tradable" comes from MT5 ``trade_mode``; a discovered symbol is never
  assumed tradable.
- Trading sessions are not exposed by the MT5 Python API
  (SymbolInfoSessionTrade exists only in MQL5), so they are reported as
  unavailable rather than guessed.
"""

import threading
import time
from datetime import datetime, timezone
from typing import Optional

from services import trading_store
from services.mt5_gateway import (
    SYMBOL_CALC_MODE,
    SYMBOL_TRADE_MODE,
    MT5Gateway,
    as_dict,
    gateway as default_gateway,
)


DISCOVERY_TTL_SECONDS = 600
MAX_WATCHLIST = 30
DEFAULT_WATCHLIST = ("USTEC", "US30")
MAX_TICK_AGE_SECONDS = 60
SESSIONS_NOTE = (
    "Trading session times are not exposed by the MT5 Python API "
    "(SymbolInfoSessionTrade is MQL5-only); check the symbol "
    "specification in the MT5 terminal."
)


def _category(path: str) -> str:
    return (path or "").split("\\")[0] or "Other"


def _tradable(trade_mode) -> bool:
    return trade_mode in (1, 2, 4)


def summarise_symbol(info: dict) -> dict:
    trade_mode = info.get("trade_mode")
    return {
        "symbol": info.get("name"),
        "description": info.get("description") or "",
        "category": _category(info.get("path", "")),
        "path": info.get("path", ""),
        "trade_mode": SYMBOL_TRADE_MODE.get(trade_mode, "unknown"),
        "tradable": _tradable(trade_mode),
        "calc_mode": SYMBOL_CALC_MODE.get(info.get("trade_calc_mode"), "unknown"),
        "digits": info.get("digits"),
        "currency_profit": info.get("currency_profit"),
        "exchange": info.get("exchange") or None,
    }


def describe_symbol(info: dict) -> dict:
    summary = summarise_symbol(info)
    point = info.get("point")
    tick_value_loss = info.get("trade_tick_value_loss")
    summary.update({
        "point": point,
        "tick_size": info.get("trade_tick_size"),
        "tick_value": info.get("trade_tick_value"),
        "tick_value_loss": tick_value_loss,
        "tick_value_profit": info.get("trade_tick_value_profit"),
        "contract_size": info.get("trade_contract_size"),
        "volume_min": info.get("volume_min"),
        "volume_max": info.get("volume_max"),
        "volume_step": info.get("volume_step"),
        "stops_level_points": info.get("trade_stops_level"),
        "freeze_level_points": info.get("trade_freeze_level"),
        "filling_mode_flags": info.get("filling_mode"),
        "execution_mode": info.get("trade_exemode"),
        "spread_points": info.get("spread"),
        "spread_float": bool(info.get("spread_float")),
        "currency_margin": info.get("currency_margin"),
        "sessions": {"available": False, "note": SESSIONS_NOTE},
    })
    return summary


class InstrumentService:
    def __init__(self, gateway: MT5Gateway = default_gateway):
        self.gateway = gateway
        self._lock = threading.Lock()
        self._catalog: list = []
        self._catalog_at: float = 0.0
        self._quotes: dict = {}
        self._daily_reference: dict = {}

    # ---------------- discovery ----------------

    def discover(self, force: bool = False) -> list:
        with self._lock:
            fresh = time.monotonic() - self._catalog_at < DISCOVERY_TTL_SECONDS
            if self._catalog and fresh and not force:
                return self._catalog

        if not self.gateway.ensure_connected():
            return self._catalog

        symbols = self.gateway.call("symbols_get") or ()
        catalog = [summarise_symbol(as_dict(s)) for s in symbols]
        catalog.sort(key=lambda s: (s["category"], s["symbol"] or ""))

        with self._lock:
            self._catalog = catalog
            self._catalog_at = time.monotonic()
        return catalog

    def search(self, query: str = "", category: Optional[str] = None,
               tradable_only: bool = False, limit: int = 100, offset: int = 0) -> dict:
        catalog = self.discover()
        q = (query or "").strip().lower()

        def matches(item):
            if category and item["category"].lower() != category.lower():
                return False
            if tradable_only and not item["tradable"]:
                return False
            if q and q not in item["symbol"].lower() and q not in item["description"].lower():
                return False
            return True

        hits = [item for item in catalog if matches(item)]
        if q:
            hits.sort(key=lambda s: (s["symbol"].lower() != q, not s["symbol"].lower().startswith(q), s["symbol"]))

        categories = {}
        for item in catalog:
            categories.setdefault(item["category"], {"count": 0, "tradable": 0})
            categories[item["category"]]["count"] += 1
            categories[item["category"]]["tradable"] += int(item["tradable"])

        watch = {row["symbol"]: row for row in self.watchlist()}
        page = []
        for item in hits[offset: offset + limit]:
            entry = dict(item)
            entry["in_watchlist"] = item["symbol"] in watch
            entry["favourite"] = bool(watch.get(item["symbol"], {}).get("favourite"))
            page.append(entry)

        return {
            "total_discovered": len(catalog),
            "total_matches": len(hits),
            "offset": offset,
            "limit": limit,
            "categories": categories,
            "instruments": page,
        }

    def details(self, symbol: str) -> Optional[dict]:
        if not self.gateway.ensure_connected():
            return None
        info = as_dict(self.gateway.call("symbol_info", symbol))
        if not info:
            return None
        return describe_symbol(info)

    # ---------------- watchlist ----------------

    def watchlist(self) -> list:
        with trading_store.connect() as db:
            if not trading_store.get_setting("watchlist_seeded", False):
                for position, symbol in enumerate(DEFAULT_WATCHLIST):
                    db.execute(
                        "INSERT OR IGNORE INTO watchlist(symbol, favourite, position, added_at) "
                        "VALUES (?, 0, ?, ?)",
                        (symbol, position, trading_store.utc_now()),
                    )
                db.commit()
                trading_store.set_setting("watchlist_seeded", True)
            rows = db.execute(
                "SELECT symbol, favourite, position, added_at FROM watchlist ORDER BY position, symbol"
            ).fetchall()
        return [dict(r) | {"favourite": bool(r["favourite"])} for r in rows]

    def add_to_watchlist(self, symbol: str) -> list:
        symbol = symbol.strip()
        current = self.watchlist()
        if any(row["symbol"] == symbol for row in current):
            return current
        if len(current) >= MAX_WATCHLIST:
            raise ValueError(f"The watchlist is limited to {MAX_WATCHLIST} instruments.")
        if self.gateway.ensure_connected():
            if self.gateway.call("symbol_info", symbol) is None:
                raise LookupError(f"MT5 does not expose a symbol named {symbol}.")
        else:
            raise ConnectionError("MT5 is not connected; cannot verify the symbol.")
        with trading_store.connect() as db:
            db.execute(
                "INSERT INTO watchlist(symbol, favourite, position, added_at) VALUES (?, 0, ?, ?)",
                (symbol, len(current), trading_store.utc_now()),
            )
        return self.watchlist()

    def remove_from_watchlist(self, symbol: str) -> list:
        with trading_store.connect() as db:
            db.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))
        self._quotes.pop(symbol, None)
        return self.watchlist()

    def set_favourite(self, symbol: str, favourite: bool) -> list:
        with trading_store.connect() as db:
            updated = db.execute(
                "UPDATE watchlist SET favourite = ? WHERE symbol = ?", (int(favourite), symbol)
            ).rowcount
        if not updated:
            raise LookupError(f"{symbol} is not in the watchlist.")
        return self.watchlist()

    # ---------------- live quotes (watchlist only) ----------------

    def refresh_quotes(self) -> dict:
        """Poll ticks for watchlist symbols. Called by the runtime loop."""
        symbols = [row["symbol"] for row in self.watchlist()]
        if not self.gateway.ensure_connected():
            for symbol in symbols:
                entry = self._quotes.setdefault(symbol, {"symbol": symbol})
                entry["status"] = "disconnected"
            return self._quotes

        now = datetime.now(timezone.utc)
        for symbol in symbols:
            entry = self._quotes.setdefault(symbol, {"symbol": symbol})
            try:
                info = as_dict(self.gateway.call("symbol_info", symbol))
                if not info:
                    entry.update({"status": "unknown_symbol", "error": "Symbol not found."})
                    continue
                if not info.get("visible"):
                    self.gateway.call("symbol_select", symbol, True)
                tick = as_dict(self.gateway.call("symbol_info_tick", symbol))
                if not tick or not tick.get("time_msc"):
                    entry.update({"status": "waiting_for_tick", "error": None})
                    continue
                tick_time = self.gateway.server_msc_to_utc(tick["time_msc"])
                age = (now - tick_time).total_seconds()
                bid, ask = tick.get("bid") or None, tick.get("ask") or None
                valid = bid is not None and ask is not None and 0 < bid <= ask
                reference = self._daily_reference_close(symbol)
                mid = (bid + ask) / 2 if valid else None
                entry.update({
                    "status": "fresh" if valid and -5 <= age <= MAX_TICK_AGE_SECONDS else ("stale" if valid else "invalid_quote"),
                    "bid": bid if valid else None,
                    "ask": ask if valid else None,
                    "spread": round(ask - bid, 10) if valid else None,
                    "spread_points": round((ask - bid) / info["point"]) if valid and info.get("point") else None,
                    "digits": info.get("digits"),
                    "tick_time": tick_time.isoformat(),
                    "age_seconds": round(age, 1),
                    "previous_daily_close": reference,
                    "change": round(mid - reference, 10) if mid is not None and reference else None,
                    "change_percent": round((mid - reference) / reference * 100, 3) if mid is not None and reference else None,
                    "tradable": _tradable(info.get("trade_mode")),
                    "trade_mode": SYMBOL_TRADE_MODE.get(info.get("trade_mode"), "unknown"),
                    "error": None,
                    "checked_at": now.isoformat(),
                })
            except Exception as error:
                entry.update({"status": "error", "error": str(error)})

        for stale in set(self._quotes) - set(symbols):
            self._quotes.pop(stale, None)
        return self._quotes

    def quotes(self) -> list:
        order = [row["symbol"] for row in self.watchlist()]
        return [self._quotes.get(s, {"symbol": s, "status": "waiting_for_poll"}) for s in order]

    def _daily_reference_close(self, symbol: str):
        """Previous completed broker D1 close, cached per UTC hour."""
        key = (symbol, datetime.now(timezone.utc).strftime("%Y%m%d%H"))
        if key in self._daily_reference:
            return self._daily_reference[key]
        rates = self.gateway.call("copy_rates_from_pos", symbol, 16408, 0, 2)
        value = float(rates[0]["close"]) if rates is not None and len(rates) >= 2 else None
        self._daily_reference[key] = value
        return value


instrument_service = InstrumentService()
