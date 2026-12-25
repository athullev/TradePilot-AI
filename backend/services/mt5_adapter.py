
import logging
from datetime import datetime, timezone

import MetaTrader5 as mt5

from schemas.market_data import MarketEvent
from services.instruments import (
    CFD_BROKER_SYMBOLS,
    CfdSpec,
    validate_cfd_symbol_info,
)
from services.market_data_pipeline import market_data_pipeline
from services.mt5_time import (
    OFFSET_ENV_VAR,
    BrokerOffsetMismatchError,
    BrokerOffsetNotConfiguredError,
    format_offset,
    implied_offset_hours,
    offset_from_env,
    parse_offset_hours,
    server_msc_to_utc,
)


_FROM_ENVIRONMENT = object()


def _with_mt5_lock(method):
    """Serialise MT5 calls with the trading platform (one IPC client)."""
    import functools

    @functools.wraps(method)
    def wrapper(*args, **kwargs):
        from services.mt5_gateway import MT5_LOCK

        with MT5_LOCK:
            return method(*args, **kwargs)

    return wrapper


logger = logging.getLogger(__name__)


class MT5MarketDataAdapter:
    """
    Read-only MetaTrader 5 market data adapter.

    Converts MT5 tick times (broker server clock) to UTC using the
    configured server offset, validates tick freshness, and processes
    quotes.

    Only read-only MT5 functions are used (initialize, shutdown,
    terminal_info, symbol_info, symbol_select, symbol_info_tick).
    symbol_select only adds a symbol to the terminal's Market Watch.
    This adapter never places, modifies or checks orders.
    """

    # Broker symbol -> canonical CFD symbol (single source of truth).
    SYMBOL_MAPPING = dict(CFD_BROKER_SYMBOLS)

    MAX_TICK_AGE_SECONDS = 60

    # Ticks may appear slightly in the future when the local clock runs
    # behind the broker's. Within this tolerance they are accepted as
    # fresh; beyond it they are rejected as invalid.
    MAX_FUTURE_SKEW_SECONDS = 5.0

    def __init__(self, server_utc_offset_hours=_FROM_ENVIRONMENT):
        self.connected = False
        self.broker_connected = None

        # Broker server clock offset from UTC, in hours. Set once from
        # TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS (or the argument) and
        # never changed automatically.
        self.server_utc_offset_hours = None
        self.server_offset_error = None

        try:
            if server_utc_offset_hours is _FROM_ENVIRONMENT:
                self.server_utc_offset_hours = offset_from_env()
            elif server_utc_offset_hours is not None:
                self.server_utc_offset_hours = parse_offset_hours(
                    str(server_utc_offset_hours)
                )
        except ValueError as error:
            self.server_offset_error = str(error)

        # symbol -> (last time_msc seen, UTC wall time when seen).
        # Used only to tell whether a tick has just arrived.
        self._last_seen_ticks = {}

    @_with_mt5_lock
    def connect(self):
        if self.connected:
            return {
                "status": "success",
                "message": "Already connected to MetaTrader 5."
            }

        if not mt5.initialize():
            raise ConnectionError(
                f"MT5 initialization failed: {mt5.last_error()}"
            )

        self.connected = True

        return {
            "status": "success",
            "message": "Connected to MetaTrader 5."
        }

    @_with_mt5_lock
    def disconnect(self):
        if self.connected:
            mt5.shutdown()
            self.connected = False

        self.broker_connected = None

        return {
            "status": "success",
            "message": "Disconnected from MetaTrader 5."
        }

    @_with_mt5_lock
    def check_connection(self) -> bool:
        """
        Verify that the MT5 terminal is still reachable and connected
        to the broker. Uses the read-only terminal_info() call.

        - Terminal unreachable: the connection is shut down and
          ``connected`` becomes False, so the caller can reconnect.
        - Terminal reachable but not connected to the broker: returns
          False and keeps the terminal link, so data resumes as soon as
          the terminal reconnects to the broker.
        """
        if not self.connected:
            return False

        try:
            terminal = mt5.terminal_info()
        except Exception:
            logger.exception("MT5 terminal_info() failed.")
            terminal = None

        if terminal is None:
            logger.warning(
                "MT5 terminal is unreachable; closing the connection."
            )

            try:
                mt5.shutdown()
            except Exception:
                logger.exception("MT5 shutdown after connection loss failed.")

            self.connected = False
            self.broker_connected = None
            return False

        self.broker_connected = bool(getattr(terminal, "connected", False))

        if not self.broker_connected:
            logger.warning("MT5 terminal is not connected to the broker.")

        return self.broker_connected

    @_with_mt5_lock
    def read_symbol_spec(self, symbol: str) -> CfdSpec:
        """
        Read and validate the broker's specification for a CFD symbol
        (tick size, point, digits, trade mode) with read-only
        symbol_info(). Invalid or missing values give status "unknown".
        """
        if not self.connected:
            raise ConnectionError("MT5 is not connected.")

        symbol = symbol.upper()

        if symbol not in self.SYMBOL_MAPPING:
            raise ValueError("Unsupported MT5 symbol.")

        return validate_cfd_symbol_info(symbol, mt5.symbol_info(symbol))

    def broker_clock_status(self):
        """Configured broker server offset, for /mt5/status."""
        offset = self.server_utc_offset_hours
        return {
            "setting": OFFSET_ENV_VAR,
            "configured_offset_hours": offset,
            "configured_offset": (
                format_offset(offset) if offset is not None else None
            ),
            "configuration_error": self._offset_problem(),
        }

    def _offset_problem(self):
        if self.server_offset_error is not None:
            return self.server_offset_error
        if self.server_utc_offset_hours is None:
            return f"{OFFSET_ENV_VAR} is not set."
        return None

    def _convert_broker_timestamp_to_utc(self, time_msc: int):
        """
        MT5 time_msc counts milliseconds in the broker SERVER's local
        clock, not UTC. Subtract the configured server offset.
        """
        problem = self._offset_problem()

        if problem is not None:
            raise BrokerOffsetNotConfiguredError(
                f"MT5 server clock offset is not configured: {problem} "
                "Set it and restart the backend."
            )

        return server_msc_to_utc(time_msc, self.server_utc_offset_hours)

    def tick_time_utc(self, tick):
        """UTC time of an MT5 tick."""
        return self._convert_broker_timestamp_to_utc(tick.time_msc)

    def _require_configured_offset(self, time_msc, now):
        problem = self._offset_problem()

        if problem is None:
            return

        hint = ""
        implied, residual = implied_offset_hours(time_msc, now)

        if -self.MAX_TICK_AGE_SECONDS <= residual <= self.MAX_FUTURE_SKEW_SECONDS:
            hint = (
                f" If the market is open, the latest tick suggests the "
                f"server runs on {format_offset(implied)} "
                f"({OFFSET_ENV_VAR}={implied:g}); confirm with your broker."
            )

        raise BrokerOffsetNotConfiguredError(
            f"MT5 server clock offset is not configured: {problem}"
            f"{hint} Quotes are rejected until it is set and the backend "
            "is restarted."
        )

    def _offset_mismatch(self, time_msc, now):
        """
        A whole offset different from the configured one that would make
        this tick fresh, or None. Only meaningful for ticks known to be
        fresh or for ticks in the future.
        """
        implied, residual = implied_offset_hours(time_msc, now)

        if implied == self.server_utc_offset_hours:
            return None

        if -self.MAX_TICK_AGE_SECONDS <= residual <= self.MAX_FUTURE_SKEW_SECONDS:
            return implied

        return None

    def _mismatch_error(self, implied):
        configured = self.server_utc_offset_hours
        return BrokerOffsetMismatchError(
            f"MT5 server clock appears to be {format_offset(implied)} but "
            f"{OFFSET_ENV_VAR} is {configured:g} "
            f"({format_offset(configured)}). The broker may have changed "
            "for daylight saving. Quotes are rejected until the setting "
            "is corrected and the backend is restarted; it is never "
            "changed automatically."
        )

    @_with_mt5_lock
    def get_tick(self, symbol: str):
        if not self.connected:
            raise ConnectionError("MT5 is not connected.")

        symbol = symbol.upper()

        if symbol not in self.SYMBOL_MAPPING:
            raise ValueError("Unsupported MT5 symbol.")

        info = mt5.symbol_info(symbol)

        if info is None:
            raise ValueError(f"Symbol not found: {symbol}")

        if not info.visible:
            if not mt5.symbol_select(symbol, True):
                raise RuntimeError(
                    f"Could not activate symbol: {symbol}"
                )

        tick = mt5.symbol_info_tick(symbol)

        if tick is None:
            return None

        if tick.bid <= 0 or tick.ask <= 0:
            return None

        if tick.bid > tick.ask:
            raise ValueError("Invalid MT5 bid/ask relationship.")

        if not hasattr(tick, "time_msc") or tick.time_msc <= 0:
            return None

        current_time = datetime.now(timezone.utc)

        self._require_configured_offset(tick.time_msc, current_time)

        # Did a new tick arrive since we last looked, recently enough
        # that it must be fresh in reality?
        previous = self._last_seen_ticks.get(symbol)
        self._last_seen_ticks[symbol] = (tick.time_msc, current_time)
        just_arrived = (
            previous is not None
            and tick.time_msc > previous[0]
            and (current_time - previous[1]).total_seconds()
            <= self.MAX_TICK_AGE_SECONDS
        )

        tick_timestamp = self._convert_broker_timestamp_to_utc(
            tick.time_msc
        )

        age_seconds = (
            current_time - tick_timestamp
        ).total_seconds()

        if age_seconds < -self.MAX_FUTURE_SKEW_SECONDS:
            implied = self._offset_mismatch(tick.time_msc, current_time)

            if implied is not None:
                raise self._mismatch_error(implied)

            raise ValueError(
                "MT5 tick timestamp is in the future."
            )

        if age_seconds > self.MAX_TICK_AGE_SECONDS:
            # A tick that has just arrived cannot really be stale: if a
            # different whole offset makes it fresh, the setting is wrong.
            if just_arrived:
                implied = self._offset_mismatch(tick.time_msc, current_time)

                if implied is not None:
                    raise self._mismatch_error(implied)

            return None

        return tick

    def process_tick(self, symbol: str, tick):
        symbol = symbol.upper()

        if symbol not in self.SYMBOL_MAPPING:
            raise ValueError("Unsupported MT5 symbol.")

        if tick is None:
            return {
                "status": "unavailable",
                "symbol": symbol,
                "message": "No tick is available."
            }

        event = MarketEvent(
            timestamp=self._convert_broker_timestamp_to_utc(
                tick.time_msc
            ),
            symbol=self.SYMBOL_MAPPING[symbol],
            market_type="cfd",
            event_type="quote",
            bid=tick.bid,
            ask=tick.ask,
            source=f"mt5:{symbol}",
            data_quality="broker"
        )

        return market_data_pipeline.process(event)

    def process_quote(self, symbol: str):
        symbol = symbol.upper()

        tick = self.get_tick(symbol)

        if tick is None:
            return {
                "status": "unavailable",
                "symbol": symbol,
                "message": (
                    "No fresh market quote is available. "
                    "The market may be closed or the tick may be stale."
                )
            }

        return self.process_tick(symbol, tick)


mt5_market_data_adapter = MT5MarketDataAdapter()
