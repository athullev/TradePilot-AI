"""
Background runtime for the trading platform (one daemon thread).

Cadence (gentle on the terminal; never downloads full histories):
- 1 s  : watchlist quotes
- 2 s  : account snapshot + connection/identity transitions
- 3 s  : position reconciliation (restart recovery on the first run)
- 60 s : AMT analysis + signal pipeline for watchlist symbols
- stale-data and disconnect notifications are de-duplicated.

Disabled with TRADEPILOT_PLATFORM_RUNTIME=0. Not started in tests.
"""

import logging
import os
import threading
import time
from datetime import datetime, timezone

from services import notification_service


logger = logging.getLogger(__name__)

RUNTIME_ENV_VAR = "TRADEPILOT_PLATFORM_RUNTIME"
STALE_NOTIFY_AFTER_SECONDS = 120


class PlatformRuntime:
    def __init__(self, *, accounts, instruments, execution, pipeline):
        self.accounts = accounts
        self.instruments = instruments
        self.execution = execution
        self.pipeline = pipeline
        self._stop = threading.Event()
        self._thread = None
        self._connected = None
        self._stale_since = {}
        self.state = {"running": False, "last_cycle_at": None, "last_error": None, "last_analysis_at": None,
                      "started_at": None}

    @staticmethod
    def enabled() -> bool:
        return os.environ.get(RUNTIME_ENV_VAR, "1").strip() not in ("0", "false", "no")

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="tradepilot-platform", daemon=True)
        self._thread.start()
        self.state.update(running=True, started_at=datetime.now(timezone.utc).isoformat())

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        self.state["running"] = False

    def _run(self) -> None:
        last = {"quotes": 0.0, "account": 0.0, "reconcile": 0.0, "analysis": 0.0}
        while not self._stop.is_set():
            now = time.monotonic()
            try:
                if now - last["account"] >= 2:
                    last["account"] = now
                    self._account_cycle()
                if now - last["quotes"] >= 1:
                    last["quotes"] = now
                    self.instruments.refresh_quotes()
                    self._stale_checks()
                if now - last["reconcile"] >= 3 and self._connected:
                    last["reconcile"] = now
                    self.execution.reconcile()
                if now - last["analysis"] >= 60 and self._connected:
                    last["analysis"] = now
                    for row in self.instruments.watchlist():
                        try:
                            self.pipeline.process_symbol(row["symbol"])
                        except Exception as error:
                            logger.warning("Analysis failed for %s: %s", row["symbol"], error)
                    self.state["last_analysis_at"] = datetime.now(timezone.utc).isoformat()
                self.state.update(last_cycle_at=datetime.now(timezone.utc).isoformat(), last_error=None)
            except Exception as error:
                self.state["last_error"] = str(error)
                logger.exception("Platform runtime cycle failed.")
            self._stop.wait(0.25)

    def _account_cycle(self) -> None:
        snapshot = self.accounts.read()
        connected = snapshot.get("status") == "connected"
        if self._connected is not None and connected != self._connected:
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
            if connected:
                notification_service.publish("mt5_reconnected", "MT5 reconnected", "Account and market data resumed.",
                                             severity="success", dedupe_key=f"reconnected:{stamp}")
            else:
                notification_service.publish("mt5_disconnected", "MT5 disconnected", snapshot.get("message") or "Connection lost.",
                                             severity="critical", dedupe_key=f"disconnected:{stamp}")
        self._connected = connected
        verification = snapshot.get("verification") or {}
        if verification.get("identity") == "changed":
            notification_service.publish("account_warning", "MT5 account changed",
                                         "; ".join(verification.get("reasons", [])), severity="critical",
                                         dedupe_key="identity_changed")

    def _stale_checks(self) -> None:
        now = time.monotonic()
        for quote in self.instruments.quotes():
            symbol, status = quote.get("symbol"), quote.get("status")
            if status == "stale" and self._connected:
                since = self._stale_since.setdefault(symbol, now)
                if now - since >= STALE_NOTIFY_AFTER_SECONDS:
                    hour = datetime.now(timezone.utc).strftime("%Y%m%d%H")
                    notification_service.publish(
                        "market_data_stale", f"{symbol} data stale",
                        f"No new quote for {quote.get('age_seconds')} s (market may be closed).",
                        severity="warning", dedupe_key=f"stale:{symbol}:{hour}")
            else:
                self._stale_since.pop(symbol, None)


def build_runtime():
    from services.account_service import account_service
    from services.execution_service import execution_service
    from services.instrument_service import instrument_service
    from services.trading_pipeline import trading_pipeline

    return PlatformRuntime(accounts=account_service, instruments=instrument_service,
                           execution=execution_service, pipeline=trading_pipeline)
