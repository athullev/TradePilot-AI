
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


logger = logging.getLogger(__name__)


class MT5MarketDataAdapter:
    """
    Read-only MetaTrader 5 market data adapter.

    Converts MT5 Unix epoch timestamps to UTC,
    validates tick freshness, and processes quotes.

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

    def __init__(self):
        self.connected = False
        self.broker_connected = None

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

    def disconnect(self):
        if self.connected:
            mt5.shutdown()
            self.connected = False

        self.broker_connected = None

        return {
            "status": "success",
            "message": "Disconnected from MetaTrader 5."
        }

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

    def _convert_broker_timestamp_to_utc(self, time_msc: int):
        """
        MT5 time_msc is Unix epoch milliseconds.
        Unix epoch timestamps are already UTC-based.
        Do not apply the broker server's UTC offset.
        """
        return datetime.fromtimestamp(
            time_msc / 1000,
            tz=timezone.utc
        )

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

        tick_timestamp = self._convert_broker_timestamp_to_utc(
            tick.time_msc
        )

        current_time = datetime.now(timezone.utc)

        age_seconds = (
            current_time - tick_timestamp
        ).total_seconds()

        if age_seconds < -self.MAX_FUTURE_SKEW_SECONDS:
            raise ValueError(
                "MT5 tick timestamp is in the future."
            )

        if age_seconds > self.MAX_TICK_AGE_SECONDS:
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
