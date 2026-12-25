
import asyncio
import logging

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from services.instruments import cfd_spec_registry
from services.mt5_adapter import mt5_market_data_adapter
from services.mt5_time import BrokerClockError


logger = logging.getLogger(__name__)


class MT5MarketDataPoller:
    """
    Continuously polls selected MT5 symbols.

    All adapter operations run on one dedicated worker thread.
    Only changed ticks are passed to the market-data pipeline.
    The poller owns the adapter connection lifecycle.
    """

    SYMBOLS = [
        "USTEC",
        "US30",
    ]

    POLL_INTERVAL_SECONDS = 1.0
    RECONNECT_INTERVAL_SECONDS = 5.0

    def __init__(
        self,
        adapter=mt5_market_data_adapter,
        spec_registry=cfd_spec_registry,
    ):
        self.adapter = adapter
        self.spec_registry = spec_registry
        self._specs_need_refresh = True

        self._task = None
        self._stop_event = None
        self._executor = None

        self._last_processed_ticks = {}

        self._running = False
        self._connected = False
        self._last_error = None
        self._last_connection_attempt = None

        self._symbol_status = {
            symbol: {
                "status": "waiting",
                # Local time the tick was processed (existing field).
                "last_tick_at": None,
                # Broker tick time (MT5 time_msc, server clock, converted
                # to UTC with the configured server offset).
                "last_tick_time": None,
                "last_bid": None,
                "last_ask": None,
                "last_event_id": None,
                "error": None,
            }
            for symbol in self.SYMBOLS
        }

    @property
    def is_running(self):
        return self._running

    @property
    def status(self):
        """
        Return a monitoring snapshot for the API.
        """
        return {
            "running": self._running,
            "connected": self._connected,
            "last_error": self._last_error,
            "last_connection_attempt": self._last_connection_attempt,
            "symbols": {
                symbol: details.copy()
                for symbol, details in self._symbol_status.items()
            },
        }

    async def start(self):
        if self._task is not None and not self._task.done():
            logger.warning("MT5 poller is already running.")
            return

        self._stop_event = asyncio.Event()

        # A single worker thread keeps all MT5 calls on one thread.
        self._executor = ThreadPoolExecutor(
            max_workers=1,
            thread_name_prefix="mt5-worker",
        )

        self._task = asyncio.create_task(self._run())

        logger.info("MT5 market-data poller started.")

    async def stop(self):
        if self._task is None:
            return

        logger.info("Stopping MT5 market-data poller.")

        self._stop_event.set()

        try:
            await self._task
        except asyncio.CancelledError:
            logger.warning("MT5 poller task was cancelled.")
        finally:
            self._task = None
            self._running = False

            if self._executor is not None:
                self._executor.shutdown(wait=True)
                self._executor = None

        logger.info("MT5 market-data poller stopped.")

    async def _run(self):
        self._running = True
        loop = asyncio.get_running_loop()

        try:
            while not self._stop_event.is_set():

                try:
                    result = await loop.run_in_executor(
                        self._executor,
                        self._poll_cycle,
                    )

                    self._connected = result["connected"]

                    if not self._connected:
                        await self._wait(
                            self.RECONNECT_INTERVAL_SECONDS
                        )
                        continue

                    self._last_error = None

                except Exception as exc:
                    self._connected = False
                    self._last_error = str(exc)

                    logger.exception(
                        "MT5 polling cycle failed. Retrying..."
                    )

                    await self._wait(
                        self.RECONNECT_INTERVAL_SECONDS
                    )
                    continue

                await self._wait(self.POLL_INTERVAL_SECONDS)

        finally:
            try:
                if self._executor is not None:
                    await loop.run_in_executor(
                        self._executor,
                        self.adapter.disconnect,
                    )
            except Exception:
                logger.exception("Error disconnecting from MT5.")
            finally:
                self._connected = False
                self._running = False

    def _poll_cycle(self):
        """
        Runs entirely on the dedicated MT5 worker thread.

        Connects when necessary and processes one polling
        cycle for every configured broker symbol.
        """

        if not self.adapter.connected:
            self._last_connection_attempt = (
                datetime.now(timezone.utc).isoformat()
            )

            try:
                result = self.adapter.connect()
                logger.info("MT5 connection: %s", result)
                self._specs_need_refresh = True

            except Exception:
                logger.exception("MT5 connection attempt failed.")
                raise

        if not self.adapter.connected:
            self._last_error = "MT5 connection is not established."

            return {
                "connected": False,
            }

        # Detect a terminal that has closed or lost the broker since the
        # last cycle. If the terminal is unreachable the adapter clears
        # its connected flag, so the next cycle reconnects.
        if not self.adapter.check_connection():
            self._last_error = (
                "MT5 terminal is unreachable or not connected "
                "to the broker."
            )

            for details in self._symbol_status.values():
                details["status"] = "disconnected"

            return {
                "connected": False,
            }

        self._refresh_symbol_specs()

        for symbol in self.SYMBOLS:
            try:
                tick = self.adapter.get_tick(symbol)

                if tick is None:
                    self._symbol_status[symbol]["status"] = (
                        "waiting_for_tick"
                    )
                    continue

                tick_key = (
                    tick.time_msc,
                    tick.bid,
                    tick.ask,
                )

                if self._last_processed_ticks.get(symbol) == tick_key:
                    continue

                result = self.adapter.process_tick(
                    symbol,
                    tick,
                )

                if result.get("status") == "success":
                    self._last_processed_ticks[symbol] = tick_key

                    self._symbol_status[symbol].update({
                        "status": "receiving",
                        "last_tick_at": (
                            datetime.now(timezone.utc).isoformat()
                        ),
                        "last_tick_time": (
                            self.adapter.tick_time_utc(tick).isoformat()
                        ),
                        "last_bid": tick.bid,
                        "last_ask": tick.ask,
                        "last_event_id": result.get("event_id"),
                        "error": None,
                    })

                    logger.info(
                        "MT5 quote processed: %s | "
                        "Bid: %s | Ask: %s | Event ID: %s",
                        symbol,
                        tick.bid,
                        tick.ask,
                        result.get("event_id"),
                    )

                else:
                    message = str(result)

                    self._symbol_status[symbol].update({
                        "status": "processing_error",
                        "error": message,
                    })

                    logger.warning(
                        "MT5 quote processing failed for %s: %s",
                        symbol,
                        result,
                    )

            except BrokerClockError as exc:
                # Configuration problem, not a crash: log once per new
                # message instead of a traceback every poll.
                if self._symbol_status[symbol].get("error") != str(exc):
                    logger.warning("MT5 %s: %s", symbol, exc)

                self._symbol_status[symbol].update({
                    "status": "error",
                    "error": str(exc),
                })

            except Exception as exc:
                self._symbol_status[symbol].update({
                    "status": "error",
                    "error": str(exc),
                })

                logger.exception(
                    "Error polling MT5 symbol %s.",
                    symbol,
                )

        return {
            "connected": True,
        }

    def _refresh_symbol_specs(self):
        """
        Read broker symbol specifications (read-only) after a (re)connect,
        and retry any that are still unknown. Failures never stop quote
        polling; the spec simply stays unknown.
        """
        for symbol in self.SYMBOLS:
            current = self.spec_registry.get(symbol)

            if current.is_known and not self._specs_need_refresh:
                continue

            try:
                spec = self.adapter.read_symbol_spec(symbol)
            except Exception:
                logger.warning(
                    "Could not read MT5 specification for %s.",
                    symbol,
                    exc_info=True,
                )
                continue

            self.spec_registry.update(spec)

            if not spec.is_known and current.reason != spec.reason:
                logger.warning(
                    "MT5 specification for %s is unknown: %s",
                    symbol,
                    spec.reason,
                )

        self._specs_need_refresh = False

    async def _wait(self, seconds: float):
        try:
            await asyncio.wait_for(
                self._stop_event.wait(),
                timeout=seconds,
            )
        except asyncio.TimeoutError:
            pass


mt5_market_data_poller = MT5MarketDataPoller()
