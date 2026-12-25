"""
B5 tests: MT5 dropped-connection detection, reconnection, stale ticks and
clock-skew tolerance. Everything is mocked; no MT5 terminal is used.
"""

import asyncio
import re
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services import mt5_adapter as adapter_module
from services.mt5_adapter import MT5MarketDataAdapter
from services.mt5_poller import MT5MarketDataPoller


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def tick_at(offset_seconds, bid=21500.0, ask=21501.0):
    """A tick whose broker time is now + offset_seconds."""
    epoch = datetime.now(timezone.utc).timestamp() + offset_seconds
    return SimpleNamespace(bid=bid, ask=ask, time_msc=int(epoch * 1000))


@pytest.fixture
def adapter():
    # Fake ticks below are made in UTC, i.e. a UTC+0 broker server.
    instance = MT5MarketDataAdapter(server_utc_offset_hours=0)
    instance.connected = True
    return instance


def get_tick_with(adapter, tick):
    info = SimpleNamespace(visible=True)
    with patch.object(adapter_module.mt5, "symbol_info", return_value=info):
        with patch.object(
            adapter_module.mt5, "symbol_info_tick", return_value=tick
        ):
            return adapter.get_tick("USTEC")


# --------------------------------------------------
# ADAPTER: CONNECTION CHECKS
# --------------------------------------------------

def test_terminal_unreachable_clears_connected_flag(adapter):
    with patch.object(adapter_module.mt5, "terminal_info", return_value=None):
        with patch.object(adapter_module.mt5, "shutdown") as shutdown:
            assert adapter.check_connection() is False

    assert adapter.connected is False
    shutdown.assert_called_once()


def test_terminal_info_error_is_treated_as_unreachable(adapter):
    with patch.object(
        adapter_module.mt5, "terminal_info", side_effect=RuntimeError("IPC")
    ):
        with patch.object(adapter_module.mt5, "shutdown"):
            assert adapter.check_connection() is False

    assert adapter.connected is False


def test_broker_disconnect_keeps_terminal_link(adapter):
    terminal = SimpleNamespace(connected=False)

    with patch.object(
        adapter_module.mt5, "terminal_info", return_value=terminal
    ):
        with patch.object(adapter_module.mt5, "shutdown") as shutdown:
            assert adapter.check_connection() is False

    assert adapter.connected is True
    assert adapter.broker_connected is False
    shutdown.assert_not_called()


def test_healthy_terminal_reports_connected(adapter):
    terminal = SimpleNamespace(connected=True)

    with patch.object(
        adapter_module.mt5, "terminal_info", return_value=terminal
    ):
        assert adapter.check_connection() is True

    assert adapter.broker_connected is True


def test_check_connection_when_never_connected_does_not_call_mt5():
    adapter = MT5MarketDataAdapter()

    with patch.object(adapter_module.mt5, "terminal_info") as terminal_info:
        assert adapter.check_connection() is False

    terminal_info.assert_not_called()


# --------------------------------------------------
# ADAPTER: TIMESTAMPS, STALENESS AND CLOCK SKEW
# --------------------------------------------------

def test_epoch_milliseconds_convert_directly_to_utc(adapter):
    moment = datetime(2026, 12, 21, 15, 0, 0, 250000, tzinfo=timezone.utc)
    time_msc = int(moment.timestamp() * 1000)

    assert adapter._convert_broker_timestamp_to_utc(time_msc) == moment


@pytest.mark.parametrize("offset", [-0.5, -59.0])
def test_fresh_ticks_are_accepted(adapter, offset):
    tick = tick_at(offset)
    assert get_tick_with(adapter, tick) is tick


@pytest.mark.parametrize("offset", [-61.0, -3600.0])
def test_stale_ticks_return_none(adapter, offset):
    assert get_tick_with(adapter, tick_at(offset)) is None


@pytest.mark.parametrize("offset", [0.5, 2.0, 4.5])
def test_slightly_future_ticks_within_skew_are_accepted(adapter, offset):
    tick = tick_at(offset)
    assert get_tick_with(adapter, tick) is tick


@pytest.mark.parametrize(
    "offset, message",
    [
        (6.0, "in the future"),
        (30.0, "in the future"),
        # Exactly one hour ahead is still rejected, and now reported as a
        # likely server-offset mismatch (UTC+1 vs configured UTC+0).
        (3600.0, "server clock appears to be UTC\\+1"),
    ],
)
def test_ticks_beyond_skew_tolerance_are_rejected(adapter, offset, message):
    with pytest.raises(ValueError, match=message):
        get_tick_with(adapter, tick_at(offset))


def test_skew_tolerance_is_small_compared_with_stale_limit():
    assert 0 < MT5MarketDataAdapter.MAX_FUTURE_SKEW_SECONDS <= 10
    assert (
        MT5MarketDataAdapter.MAX_FUTURE_SKEW_SECONDS
        < MT5MarketDataAdapter.MAX_TICK_AGE_SECONDS
    )


# --------------------------------------------------
# POLLER: CONNECTION LOSS AND RECONNECTION
# --------------------------------------------------

class FakeAdapter:
    """In-memory stand-in for MT5MarketDataAdapter."""

    def __init__(self):
        self.connected = False
        self.connect_calls = 0
        self.disconnect_calls = 0
        self.terminal_up = True
        self.broker_up = True
        self.tick = tick_at(-1)
        self.event_id = 0

    def connect(self):
        self.connect_calls += 1
        self.connected = True
        return {"status": "success"}

    def disconnect(self):
        self.disconnect_calls += 1
        self.connected = False

    def check_connection(self):
        if not self.connected:
            return False
        if not self.terminal_up:
            self.connected = False
            return False
        return self.broker_up

    def get_tick(self, symbol):
        return self.tick

    def tick_time_utc(self, tick):
        # UTC+0 broker server.
        return datetime.fromtimestamp(tick.time_msc / 1000, tz=timezone.utc)

    def read_symbol_spec(self, symbol):
        from services.instruments import unknown_cfd_spec
        return unknown_cfd_spec(symbol, "not provided by fake adapter")

    def process_tick(self, symbol, tick):
        self.event_id += 1
        return {"status": "success", "event_id": self.event_id}


def test_poller_records_broker_tick_time():
    fake = FakeAdapter()
    poller = MT5MarketDataPoller(adapter=fake)

    assert poller._poll_cycle() == {"connected": True}

    expected = datetime.fromtimestamp(
        fake.tick.time_msc / 1000, tz=timezone.utc
    ).isoformat()

    for details in poller.status["symbols"].values():
        assert details["status"] == "receiving"
        assert details["last_tick_time"] == expected


def test_poller_detects_lost_terminal_and_reconnects():
    fake = FakeAdapter()
    poller = MT5MarketDataPoller(adapter=fake)

    assert poller._poll_cycle() == {"connected": True}
    assert fake.connect_calls == 1

    # Terminal closes.
    fake.terminal_up = False
    assert poller._poll_cycle() == {"connected": False}
    assert fake.connected is False
    assert "unreachable" in poller.status["last_error"]
    assert all(
        details["status"] == "disconnected"
        for details in poller.status["symbols"].values()
    )

    # Terminal comes back: next cycle reconnects.
    fake.terminal_up = True
    fake.tick = tick_at(-0.5, bid=21510.0, ask=21511.0)
    assert poller._poll_cycle() == {"connected": True}
    assert fake.connect_calls == 2
    assert all(
        details["status"] == "receiving"
        for details in poller.status["symbols"].values()
    )


def test_poller_waits_for_broker_without_reconnecting_terminal():
    fake = FakeAdapter()
    poller = MT5MarketDataPoller(adapter=fake)
    poller._poll_cycle()

    fake.broker_up = False
    assert poller._poll_cycle() == {"connected": False}
    assert fake.connected is True

    fake.broker_up = True
    fake.tick = tick_at(-0.5, bid=21520.0, ask=21521.0)
    assert poller._poll_cycle() == {"connected": True}
    assert fake.connect_calls == 1


def test_poller_marks_stale_symbol_as_waiting():
    fake = FakeAdapter()
    fake.get_tick = lambda symbol: None  # adapter returns None when stale
    poller = MT5MarketDataPoller(adapter=fake)

    assert poller._poll_cycle() == {"connected": True}
    assert all(
        details["status"] == "waiting_for_tick"
        for details in poller.status["symbols"].values()
    )


def test_poller_skips_unchanged_ticks():
    fake = FakeAdapter()
    poller = MT5MarketDataPoller(adapter=fake)

    poller._poll_cycle()
    poller._poll_cycle()

    assert fake.event_id == len(MT5MarketDataPoller.SYMBOLS)


def test_poller_loop_recovers_after_connection_loss():
    fake = FakeAdapter()
    poller = MT5MarketDataPoller(adapter=fake)
    poller.POLL_INTERVAL_SECONDS = 0.01
    poller.RECONNECT_INTERVAL_SECONDS = 0.01

    async def scenario():
        await poller.start()
        await asyncio.sleep(0.1)
        fake.terminal_up = False
        await asyncio.sleep(0.1)
        fake.terminal_up = True
        await asyncio.sleep(0.2)
        status = poller.status
        await poller.stop()
        return status

    status = asyncio.run(scenario())

    assert fake.connect_calls >= 2
    assert status["connected"] is True
    assert fake.disconnect_calls == 1
    assert poller.is_running is False


# --------------------------------------------------
# MT5 SAFETY: NO ORDER OR LOGIN FUNCTIONS
# --------------------------------------------------

FORBIDDEN_MT5_CALLS = re.compile(
    r"\bmt5\.(order_send|order_check|order_calc_margin|order_calc_profit|"
    r"orders_get|positions_get|history_orders_get|history_deals_get|login)\b"
)


@pytest.mark.parametrize("module_name", ["mt5_adapter.py", "mt5_poller.py"])
def test_mt5_modules_use_no_order_or_login_functions(module_name):
    source = (
        Path(adapter_module.__file__).parent / module_name
    ).read_text(encoding="utf-8")

    assert FORBIDDEN_MT5_CALLS.search(source) is None


def test_mt5_initialize_is_blocked_during_tests():
    with pytest.raises(RuntimeError, match="blocked"):
        MT5MarketDataAdapter().connect()
