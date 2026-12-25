"""
Broker-server time model (Phase 3; spec E3).

MetaTrader 5 reports bar and tick times as epoch-like seconds of the broker SERVER's wall clock.
The broker's UTC offset is never assumed:

* ``UTC``           the operator states the server runs on UTC.
* ``FIXED_OFFSET``  a constant offset in hours (``TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS``).
* ``IANA``          a named time zone with daylight saving (``TRADEPILOT_MT5_SERVER_TZ``, e.g.
                    ``Europe/Athens`` for the common EET/EEST broker clock).
* ``UNKNOWN``       nothing configured. Times stay on ``BROKER_SERVER_CLOCK`` and absolute freshness
                    is never judged.

Precedence: ``TRADEPILOT_MT5_SERVER_TZ``, then ``TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS``, then
an offset supplied by the host gateway, then UNKNOWN.

Offset-free facts are still available without UTC. Bar completion and data lag are judged
against the latest TICK time, which is on the same server clock.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

FRESHNESS_STATES = {
    "LIVE": "Quote is current (UTC-verified), the latest completed bar is the previous bar, and the stream advanced "
            "since the last pass.",
    "FRESH": "Quote is current (UTC-verified) and the latest completed bar is the previous bar.",
    "DELAYED": "History lags the latest quote by more than one bar but at most the stale threshold.",
    "STALE": "History lags the latest quote beyond the stale threshold, or a current market has no recent bar.",
    "MARKET_CLOSED": "History is consistent with the last quote, but that quote is old (UTC-verified): market not "
                     "trading.",
    "UNKNOWN_OFFSET": "History is consistent with the latest quote, but the broker UTC offset is unknown, so it is "
                      "not known whether that quote is current.",
    "NO_QUOTE": "No quote available; freshness cannot be judged.",
    "NOT_CHECKED": "Freshness not evaluated.",
}
STALE_BARS = 3


@dataclass(frozen=True)
class BrokerClock:
    mode: str = "UNKNOWN"                 # UTC | FIXED_OFFSET | IANA | UNKNOWN
    offset_hours: Optional[float] = None
    tz_name: Optional[str] = None
    source: str = "none"

    @property
    def known(self) -> bool:
        return self.mode != "UNKNOWN"

    @property
    def basis(self) -> str:
        return "UTC" if self.known else "BROKER_SERVER_CLOCK"

    def _zone(self):
        from zoneinfo import ZoneInfo
        return ZoneInfo(self.tz_name)

    def to_utc(self, server_seconds: float) -> Optional[float]:
        return self.convert(server_seconds)[0]

    def convert(self, server_seconds: float) -> Tuple[Optional[float], Dict[str, Any]]:
        """Server wall-clock seconds -> UTC epoch seconds, with DST flags (ambiguous / nonexistent)."""
        if self.mode == "UTC":
            return float(server_seconds), {}
        if self.mode == "FIXED_OFFSET":
            return float(server_seconds) - float(self.offset_hours) * 3600.0, {}
        if self.mode == "IANA":
            wall = datetime(1970, 1, 1) + timedelta(seconds=float(server_seconds))   # naive server wall clock
            zone = self._zone()
            first = wall.replace(tzinfo=zone, fold=0)
            second = wall.replace(tzinfo=zone, fold=1)
            flags: Dict[str, Any] = {}
            if first.utcoffset() != second.utcoffset():
                # Ambiguous (fall back: the wall hour repeats) or nonexistent (spring forward: hour skipped).
                round_trip = first.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
                flags["nonexistent" if round_trip != wall else "ambiguous"] = True
            return first.astimezone(timezone.utc).timestamp(), flags
        return None, {}

    def offset_at(self, server_seconds: float) -> Optional[float]:
        utc = self.to_utc(server_seconds)
        return None if utc is None else (float(server_seconds) - utc) / 3600.0

    def describe(self) -> Dict[str, Any]:
        return {"mode": self.mode, "offset_hours": self.offset_hours, "tz": self.tz_name, "source": self.source,
                "basis": self.basis}


def clock_from_env(gateway_offset: Optional[float] = None) -> BrokerClock:
    tz = (os.environ.get("TRADEPILOT_MT5_SERVER_TZ") or "").strip()
    if tz:
        if tz.upper() == "UTC":
            return BrokerClock("UTC", 0.0, "UTC", "TRADEPILOT_MT5_SERVER_TZ")
        try:
            from zoneinfo import ZoneInfo
            ZoneInfo(tz)
            return BrokerClock("IANA", None, tz, "TRADEPILOT_MT5_SERVER_TZ")
        except Exception:
            return BrokerClock("UNKNOWN", None, None, f"invalid TRADEPILOT_MT5_SERVER_TZ={tz!r}")
    raw = (os.environ.get("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS") or "").strip()
    if raw:
        try:
            value = float(raw)
            if -14 <= value <= 14:
                return BrokerClock("UTC" if value == 0 else "FIXED_OFFSET", value, None,
                                   "TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS")
        except ValueError:
            pass
        return BrokerClock("UNKNOWN", None, None, "invalid TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS")
    if gateway_offset is not None:
        return BrokerClock("FIXED_OFFSET", float(gateway_offset), None, "host gateway offset")
    return BrokerClock()


def bar_complete(open_server: int, tf_seconds: int, server_now: Optional[float]) -> bool:
    """A bar is complete once the server clock has reached its close. Unknown now -> not complete."""
    return server_now is not None and float(server_now) >= open_server + tf_seconds


def classify_freshness(last_open_server: Optional[int], tf_seconds: int, server_now: Optional[float],
                       clock: BrokerClock, host_utc_now: Optional[float], advanced: Optional[bool] = None,
                       quote_live_seconds: Optional[float] = None) -> Dict[str, Any]:
    """
    Freshness of a stream from its latest COMPLETED bar open (server clock), the latest tick time
    (server clock) and, only if the offset is known, the host UTC clock.
    """
    if last_open_server is None or not tf_seconds:
        return {"freshness": "NOT_CHECKED", "stale": None, "lag_bars": None, "quote_age_seconds": None}
    if server_now is None:
        return {"freshness": "NO_QUOTE", "stale": None, "lag_bars": None, "quote_age_seconds": None}
    # Bars between the last completed bar's close and the latest tick (offset-free).
    lag = int((float(server_now) - (last_open_server + tf_seconds)) // tf_seconds)
    lag = max(0, lag)
    if lag > STALE_BARS:
        state = "STALE"
    elif lag > 1:
        state = "DELAYED"
    else:
        state = None
    quote_age = None
    if clock.known and host_utc_now is not None:
        quote_age = max(0.0, float(host_utc_now) - clock.to_utc(server_now))
    if state is None:
        if quote_age is None:
            state = "UNKNOWN_OFFSET"
        else:
            live_window = quote_live_seconds if quote_live_seconds is not None else max(2 * tf_seconds, 300)
            if quote_age > live_window:
                state = "MARKET_CLOSED"
            else:
                state = "LIVE" if advanced else "FRESH"
    return {"freshness": state, "stale": True if state == "STALE" else (None if state in (
        "UNKNOWN_OFFSET", "NO_QUOTE", "NOT_CHECKED") else False), "lag_bars": lag,
        "quote_age_seconds": None if quote_age is None else round(quote_age, 1)}
