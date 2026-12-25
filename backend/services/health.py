"""
Health reporting for the TradePilot AI API.

Separates three things that used to be reported as one "healthy" flag:

- api:          the API process is running and answering requests.
- mt5:          the MT5 poller is running and connected to the terminal.
- market_data:  each monitored symbol has a recent broker tick.

Overall status is "healthy" only when all three are fine; otherwise it is
"degraded" and ``issues`` explains why.
"""

from datetime import datetime, timezone


def _parse_time(value):
    if not value:
        return None

    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)

    return parsed.astimezone(timezone.utc)


def build_health_report(
    poller_status: dict,
    max_tick_age_seconds: float,
    now: datetime | None = None,
) -> dict:
    """
    Build the /health response from an MT5 poller status snapshot.

    ``poller_status`` is the dict returned by MT5MarketDataPoller.status.
    """

    now = now or datetime.now(timezone.utc)

    running = bool(poller_status.get("running"))
    connected = bool(poller_status.get("connected"))

    issues = []

    if not running:
        issues.append("MT5 poller is not running.")
    elif not connected:
        issues.append("MT5 terminal is not connected.")

    symbol_reports = {}
    newest_tick = None

    for symbol, details in (poller_status.get("symbols") or {}).items():
        tick_time = _parse_time(details.get("last_tick_time"))

        if tick_time is None:
            symbol_state = "no_data"
            age_seconds = None
        else:
            age_seconds = round((now - tick_time).total_seconds(), 3)
            symbol_state = (
                "fresh" if age_seconds <= max_tick_age_seconds else "stale"
            )

            if newest_tick is None or tick_time > newest_tick:
                newest_tick = tick_time

        symbol_reports[symbol] = {
            "status": symbol_state,
            "last_tick_time": (
                tick_time.isoformat() if tick_time else None
            ),
            "age_seconds": age_seconds,
            "poller_status": details.get("status"),
        }

    states = {report["status"] for report in symbol_reports.values()}

    if not symbol_reports or states == {"no_data"}:
        market_data_status = "no_data"
    elif states == {"fresh"}:
        market_data_status = "fresh"
    else:
        market_data_status = "stale"

    for symbol, report in symbol_reports.items():
        if report["status"] == "stale":
            issues.append(
                f"{symbol} market data is stale "
                f"({report['age_seconds']:.0f}s old; the market may be "
                "closed)."
            )
        elif report["status"] == "no_data":
            issues.append(f"No market data has been received for {symbol}.")

    healthy = running and connected and market_data_status == "fresh"

    return {
        # Backward-compatible fields
        "status": "healthy" if healthy else "degraded",
        "mt5_poller": "running" if running else "stopped",
        "mt5_connected": connected,

        # Detailed health
        "api": "ok",
        "mt5": {
            "poller_running": running,
            "connected": connected,
            "last_error": poller_status.get("last_error"),
            "last_connection_attempt": poller_status.get(
                "last_connection_attempt"
            ),
        },
        "market_data": {
            "status": market_data_status,
            "max_tick_age_seconds": max_tick_age_seconds,
            "last_valid_tick_time": (
                newest_tick.isoformat() if newest_tick else None
            ),
            "symbols": symbol_reports,
        },
        "issues": issues,
        "checked_at": now.isoformat(),
    }
