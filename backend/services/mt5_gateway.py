"""
Single, locked access point to the MetaTrader 5 terminal.

The MetaTrader5 package talks to one terminal over IPC and is not safe to
call from several threads at once. Every MT5 call in the trading platform
goes through ``MT5Gateway`` and the process-wide ``MT5_LOCK`` (the legacy
quote adapter takes the same lock).

The gateway exposes read functions freely. ``order_send`` is exposed only
through ``send_order``, which the execution service calls after all of its
safety checks; nothing else in the code base may send orders.

Tests inject a fake client; the real MetaTrader5 module is never used in
tests (conftest blocks it).
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Any, Optional

import MetaTrader5 as _mt5

from services.mt5_time import BrokerOffsetNotConfiguredError, server_msc_to_utc


logger = logging.getLogger(__name__)

MT5_LOCK = threading.RLock()

# MetaTrader5 enumerations used by the platform (values from the MT5 API).
ACCOUNT_TRADE_MODE = {0: "demo", 1: "contest", 2: "real"}
ACCOUNT_MARGIN_MODE = {0: "retail_netting", 1: "exchange", 2: "retail_hedging"}
SYMBOL_TRADE_MODE = {
    0: "disabled",
    1: "long_only",
    2: "short_only",
    3: "close_only",
    4: "full",
}
SYMBOL_CALC_MODE = {
    0: "forex", 1: "futures", 2: "cfd", 3: "cfd_index", 4: "cfd_leverage",
    5: "forex_no_leverage", 32: "exchange_stocks", 33: "exchange_futures",
    34: "exchange_futures_forts", 35: "exchange_options",
    36: "exchange_margin_options", 37: "exchange_bonds",
    38: "exchange_stocks_moex", 39: "exchange_bonds_moex",
    64: "serv_collateral",
}

TIMEFRAMES = {
    "M1": (1, 60),
    "M5": (5, 300),
    "M15": (15, 900),
    "M30": (30, 1800),
    "H1": (16385, 3600),
    "H4": (16388, 14400),
    "D1": (16408, 86400),
}

COPY_TICKS_ALL = -1
COPY_TICKS_TRADE = 2

TICK_FLAG_BUY = 32
TICK_FLAG_SELL = 64

ORDER_TYPE_BUY = 0
ORDER_TYPE_SELL = 1
TRADE_ACTION_DEAL = 1
TRADE_ACTION_SLTP = 6
ORDER_TIME_GTC = 0
ORDER_FILLING_FOK = 0
ORDER_FILLING_IOC = 1
ORDER_FILLING_RETURN = 2
SYMBOL_FILLING_FOK = 1
SYMBOL_FILLING_IOC = 2

TRADE_RETCODE_PLACED = 10008
TRADE_RETCODE_DONE = 10009
TRADE_RETCODE_DONE_PARTIAL = 10010

DEAL_ENTRY_IN = 0
DEAL_ENTRY_OUT = 1
DEAL_ENTRY_INOUT = 2
DEAL_ENTRY_OUT_BY = 3
DEAL_TYPE_BUY = 0
DEAL_TYPE_SELL = 1
DEAL_REASON = {
    0: "client", 1: "mobile", 2: "web", 3: "expert", 4: "stop_loss",
    5: "take_profit", 6: "stop_out", 7: "rollover", 8: "variation_margin",
    9: "split",
}


class MT5UnavailableError(RuntimeError):
    """The terminal is not connected or a call returned no data."""


def as_dict(record) -> dict:
    """MT5 named tuples -> plain dict."""
    if record is None:
        return {}
    if hasattr(record, "_asdict"):
        return dict(record._asdict())
    return dict(record)


class MT5Gateway:
    def __init__(self, client: Any = _mt5, offset_provider=None):
        self.client = client
        # Callable returning the configured broker server UTC offset.
        self._offset_provider = offset_provider or _default_offset
        self.last_error: Optional[str] = None
        self.last_success_at: Optional[datetime] = None

    # ---------------- connection ----------------

    def ensure_connected(self) -> bool:
        with MT5_LOCK:
            try:
                info = self.client.terminal_info()
                if info is not None:
                    return True
                if not self.client.initialize():
                    self.last_error = f"MT5 initialize failed: {self.client.last_error()}"
                    return False
                return self.client.terminal_info() is not None
            except Exception as error:  # pragma: no cover - defensive
                self.last_error = f"MT5 error: {error}"
                return False

    def call(self, name: str, *args, **kwargs):
        """Run a read-only MT5 function under the lock."""
        if name in ("order_send",):
            raise PermissionError("Use send_order(); order_send is gated.")
        with MT5_LOCK:
            result = getattr(self.client, name)(*args, **kwargs)
            if result is None:
                try:
                    self.last_error = f"{name}: {self.client.last_error()}"
                except Exception:
                    self.last_error = f"{name} returned no data"
            else:
                self.last_success_at = datetime.now(timezone.utc)
            return result

    def send_order(self, request: dict, *, authorised_by: str):
        """
        The only path to ``order_send``. ``authorised_by`` must be the
        execution service token; it documents intent and is checked.
        """
        if authorised_by != "execution_service":
            raise PermissionError("Orders may only be sent by the execution service.")
        with MT5_LOCK:
            return self.client.order_send(request)

    # ---------------- time ----------------

    @property
    def offset_hours(self) -> Optional[float]:
        return self._offset_provider()

    def server_seconds_to_utc(self, server_seconds: int) -> datetime:
        return self.server_msc_to_utc(int(server_seconds) * 1000)

    def server_msc_to_utc(self, server_msc: int) -> datetime:
        offset = self.offset_hours
        if offset is None:
            raise BrokerOffsetNotConfiguredError(
                "MT5 server clock offset is not configured "
                "(TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS)."
            )
        return server_msc_to_utc(int(server_msc), offset)


def _default_offset():
    from services.mt5_adapter import mt5_market_data_adapter

    if mt5_market_data_adapter.server_offset_error is not None:
        return None
    return mt5_market_data_adapter.server_utc_offset_hours


gateway = MT5Gateway()
