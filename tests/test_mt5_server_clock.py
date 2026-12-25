"""
MT5 broker server clock -> UTC.

MT5 tick times are in the broker server's clock. These tests cover the
explicit offset setting, UTC+2 / UTC+3 servers, missing or invalid
configuration, preserved future/stale protections and daylight-saving
mismatch detection. Everything is mocked; no MT5 terminal is used.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from services import mt5_adapter as adapter_module
from services.instruments import unknown_cfd_spec
from services.mt5_adapter import MT5MarketDataAdapter
from services.mt5_poller import MT5MarketDataPoller
from services.mt5_time import (
    OFFSET_ENV_VAR,
    BrokerClockError,
    BrokerOffsetMismatchError,
    BrokerOffsetNotConfiguredError,
    format_offset,
    implied_offset_hours,
    offset_from_env,
    parse_offset_hours,
    server_msc_to_utc,
)


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def server_tick(server_offset_hours, age_seconds=1.0, bid=21500.0, ask=21501.0):
    """
    A tick made `age_seconds` ago by a broker server whose clock runs at
    UTC + server_offset_hours (as MT5 reports it).
    """
    real_utc = datetime.now(timezone.utc).timestamp() - age_seconds
    server_epoch = real_utc + server_offset_hours * 3600
    return SimpleNamespace(bid=bid, ask=ask, time_msc=int(server_epoch * 1000))


def make_adapter(offset):
    adapter = MT5MarketDataAdapter(server_utc_offset_hours=offset)
    adapter.connected = True
    return adapter


def get_tick_with(adapter, tick, symbol="USTEC"):
    info = SimpleNamespace(visible=True)
    with patch.object(adapter_module.mt5, "symbol_info", return_value=info):
        with patch.object(
            adapter_module.mt5, "symbol_info_tick", return_value=tick
        ):
            return adapter.get_tick(symbol)


@pytest.fixture(autouse=True)
def no_offset_from_shell(monkeypatch):
    """Tests decide the offset; the developer's shell must not."""
    monkeypatch.delenv(OFFSET_ENV_VAR, raising=False)


# --------------------------------------------------
# PARSING AND FORMATTING
# --------------------------------------------------

@pytest.mark.parametrize("raw", [None, "", "   "])
def test_unset_offset_is_none(raw):
    assert parse_offset_hours(raw) is None


@pytest.mark.parametrize(
    "raw, expected",
    [("2", 2.0), ("+3", 3.0), (" 3 ", 3.0), ("0", 0.0), ("-5", -5.0),
     ("5.5", 5.5), ("5.75", 5.75), ("-12", -12.0), ("14", 14.0)],
)
def test_valid_offsets_parse(raw, expected):
    assert parse_offset_hours(raw) == expected


@pytest.mark.parametrize(
    "raw", ["abc", "2h", "UTC+2", "2.1", "2.33", "15", "-13", "nan", "inf"]
)
def test_invalid_offsets_are_refused(raw):
    with pytest.raises(ValueError, match=OFFSET_ENV_VAR):
        parse_offset_hours(raw)


def test_offset_read_from_environment():
    assert offset_from_env({OFFSET_ENV_VAR: "2"}) == 2.0
    assert offset_from_env({}) is None


@pytest.mark.parametrize(
    "hours, label",
    [(2, "UTC+2"), (3, "UTC+3"), (0, "UTC+0"), (-3.5, "UTC-3:30"),
     (5.75, "UTC+5:45")],
)
def test_format_offset(hours, label):
    assert format_offset(hours) == label


# --------------------------------------------------
# CONVERSION
# --------------------------------------------------

def test_observed_ustec_tick_converts_to_real_utc():
    # Real tick read on 2026-12-24: server clock 16:57:17.622 on a UTC+2
    # server, read while the PC clock showed 14:57:17 UTC.
    utc = server_msc_to_utc(1798131437622, 2)
    assert utc == datetime(2026, 12, 24, 14, 57, 17, 622000, tzinfo=timezone.utc)


def test_utc_plus_3_server_converts():
    server_clock = datetime(2026, 7, 1, 16, 30, 0, 1000, tzinfo=timezone.utc)
    time_msc = int(server_clock.timestamp() * 1000)
    assert server_msc_to_utc(time_msc, 3) == server_clock - timedelta(hours=3)


def test_conversion_keeps_exact_milliseconds():
    utc = server_msc_to_utc(1798131437999, 0)
    assert utc.microsecond == 999000


def test_implied_offset_of_fresh_tick():
    now = datetime(2026, 12, 24, 14, 57, 17, tzinfo=timezone.utc)
    time_msc = int((now.timestamp() + 7200 - 0.4) * 1000)
    implied, residual = implied_offset_hours(time_msc, now)
    assert implied == 2.0
    assert residual == pytest.approx(-0.4, abs=0.01)


# --------------------------------------------------
# UTC+2 AND UTC+3 SERVERS
# --------------------------------------------------

@pytest.mark.parametrize("offset", [2, 3])
def test_fresh_tick_accepted_with_matching_offset(offset):
    adapter = make_adapter(offset)
    tick = server_tick(offset, age_seconds=1.0)

    assert get_tick_with(adapter, tick) is tick

    age = (datetime.now(timezone.utc) - adapter.tick_time_utc(tick)).total_seconds()
    assert 0.5 < age < 5


@pytest.mark.parametrize("offset", [2, 3])
def test_stored_event_timestamp_is_real_utc(offset):
    adapter = make_adapter(offset)
    tick = server_tick(offset, age_seconds=2.0)

    with patch.object(adapter_module.market_data_pipeline, "process") as process:
        process.return_value = {"status": "success", "event_id": 1}
        adapter.process_tick("USTEC", tick)

    event = process.call_args.args[0]
    age = (datetime.now(timezone.utc) - event.timestamp).total_seconds()
    assert 1 < age < 6
    assert event.symbol == "NASDAQ_CFD"


def test_us30_uses_the_same_server_offset():
    adapter = make_adapter(2)
    tick = server_tick(2, age_seconds=1.0)
    assert get_tick_with(adapter, tick, symbol="US30") is tick


# --------------------------------------------------
# MISSING OR INVALID CONFIGURATION
# --------------------------------------------------

def test_missing_offset_rejects_ticks_with_a_hint():
    adapter = MT5MarketDataAdapter()  # environment variable unset
    adapter.connected = True

    with pytest.raises(BrokerOffsetNotConfiguredError) as error:
        get_tick_with(adapter, server_tick(2, age_seconds=1.0))

    message = str(error.value)
    assert OFFSET_ENV_VAR in message
    assert "suggests the server runs on UTC+2" in message
    assert adapter.server_utc_offset_hours is None  # hint never applied


def test_missing_offset_hint_omitted_for_old_tick():
    adapter = make_adapter(None)

    with pytest.raises(BrokerOffsetNotConfiguredError) as error:
        get_tick_with(adapter, server_tick(2, age_seconds=3 * 3600 + 1200))

    assert "suggests" not in str(error.value)


def test_missing_offset_blocks_storage():
    adapter = make_adapter(None)

    with patch.object(adapter_module.market_data_pipeline, "process") as process:
        with pytest.raises(BrokerOffsetNotConfiguredError):
            adapter.process_tick("USTEC", server_tick(2))

    process.assert_not_called()


def test_offset_read_from_environment_by_adapter(monkeypatch):
    monkeypatch.setenv(OFFSET_ENV_VAR, "3")
    adapter = MT5MarketDataAdapter()
    adapter.connected = True

    assert adapter.server_utc_offset_hours == 3.0
    tick = server_tick(3)
    assert get_tick_with(adapter, tick) is tick


def test_invalid_environment_value_rejects_ticks(monkeypatch):
    monkeypatch.setenv(OFFSET_ENV_VAR, "UTC+2")
    adapter = MT5MarketDataAdapter()
    adapter.connected = True

    assert adapter.server_utc_offset_hours is None
    assert "must be a number" in adapter.broker_clock_status()["configuration_error"]

    with pytest.raises(BrokerOffsetNotConfiguredError, match="must be a number"):
        get_tick_with(adapter, server_tick(2))


def test_broker_clock_status():
    assert make_adapter(2).broker_clock_status() == {
        "setting": OFFSET_ENV_VAR,
        "configured_offset_hours": 2.0,
        "configured_offset": "UTC+2",
        "configuration_error": None,
    }
    missing = make_adapter(None).broker_clock_status()
    assert missing["configured_offset_hours"] is None
    assert missing["configuration_error"] == f"{OFFSET_ENV_VAR} is not set."


# --------------------------------------------------
# FUTURE AND STALE PROTECTIONS (UNCHANGED LIMITS)
# --------------------------------------------------

def test_limits_are_unchanged():
    assert MT5MarketDataAdapter.MAX_FUTURE_SKEW_SECONDS == 5.0
    assert MT5MarketDataAdapter.MAX_TICK_AGE_SECONDS == 60


@pytest.mark.parametrize("offset", [2, 3])
@pytest.mark.parametrize("future_seconds", [6.0, 30.0, 600.0])
def test_future_ticks_rejected(offset, future_seconds):
    adapter = make_adapter(offset)

    with pytest.raises(ValueError, match="in the future"):
        get_tick_with(adapter, server_tick(offset, age_seconds=-future_seconds))


@pytest.mark.parametrize("offset", [2, 3])
def test_small_clock_skew_still_tolerated(offset):
    adapter = make_adapter(offset)
    tick = server_tick(offset, age_seconds=-4.0)
    assert get_tick_with(adapter, tick) is tick


@pytest.mark.parametrize("offset", [2, 3])
@pytest.mark.parametrize("age", [61.0, 600.0, 3 * 3600.0])
def test_stale_ticks_return_none(offset, age):
    adapter = make_adapter(offset)
    assert get_tick_with(adapter, server_tick(offset, age_seconds=age)) is None


def test_unchanged_old_tick_is_stale_not_mismatch():
    # Market closed: the same old tick is seen again and again.
    adapter = make_adapter(2)
    tick = server_tick(2, age_seconds=3600.0)

    assert get_tick_with(adapter, tick) is None
    assert get_tick_with(adapter, tick) is None


# --------------------------------------------------
# DAYLIGHT-SAVING MISMATCH DETECTION
# --------------------------------------------------

def test_server_moved_to_utc_plus_3_while_configured_2():
    # Broker switched to summer time; setting still says +2. Fresh ticks
    # look one hour in the future.
    adapter = make_adapter(2)

    with pytest.raises(BrokerOffsetMismatchError) as error:
        get_tick_with(adapter, server_tick(3, age_seconds=1.0))

    message = str(error.value)
    assert "appears to be UTC+3" in message
    assert f"{OFFSET_ENV_VAR} is 2 (UTC+2)" in message
    assert adapter.server_utc_offset_hours == 2.0  # never changed


def test_server_moved_to_utc_plus_2_while_configured_3():
    # Broker switched back to winter time; setting still says +3. Fresh
    # ticks look one hour old. The first look cannot tell a stale market
    # from a wrong offset, so it is treated as stale...
    adapter = make_adapter(3)

    first = server_tick(2, age_seconds=1.0)
    assert get_tick_with(adapter, first) is None

    # ...but a new tick arriving seconds later cannot really be stale.
    second = SimpleNamespace(bid=21500.5, ask=21501.5, time_msc=first.time_msc + 800)

    with pytest.raises(BrokerOffsetMismatchError, match="appears to be UTC\\+2"):
        get_tick_with(adapter, second)

    assert adapter.server_utc_offset_hours == 3.0  # never changed


def test_new_tick_after_long_gap_is_not_called_a_mismatch():
    adapter = make_adapter(3)
    first = server_tick(2, age_seconds=1.0)
    get_tick_with(adapter, first)

    # Pretend the previous look was 2 minutes ago: the new tick could
    # genuinely be old, so no mismatch is claimed.
    time_msc, _ = adapter._last_seen_ticks["USTEC"]
    adapter._last_seen_ticks["USTEC"] = (
        time_msc, datetime.now(timezone.utc) - timedelta(seconds=120)
    )

    second = SimpleNamespace(bid=1.0, ask=2.0, time_msc=first.time_msc + 800)
    assert get_tick_with(adapter, second) is None


def test_mismatch_is_a_value_error_and_broker_clock_error():
    assert issubclass(BrokerOffsetMismatchError, BrokerClockError)
    assert issubclass(BrokerClockError, ValueError)


def test_mismatch_blocks_storage_and_is_reported_by_poller():
    adapter = make_adapter(2)
    poller = MT5MarketDataPoller(adapter=adapter)
    adapter.check_connection = lambda: True
    adapter.read_symbol_spec = lambda symbol: unknown_cfd_spec(symbol, "test")

    info = SimpleNamespace(visible=True)
    with patch.object(adapter_module.mt5, "symbol_info", return_value=info), \
            patch.object(adapter_module.mt5, "symbol_info_tick",
                         return_value=server_tick(3, age_seconds=1.0)), \
            patch.object(adapter_module.market_data_pipeline, "process") as process:
        poller._poll_cycle()

    process.assert_not_called()
    for details in poller.status["symbols"].values():
        assert details["status"] == "error"
        assert "appears to be UTC+3" in details["error"]


def test_poller_reports_broker_tick_time_in_utc():
    adapter = make_adapter(2)
    poller = MT5MarketDataPoller(adapter=adapter)
    adapter.check_connection = lambda: True
    adapter.read_symbol_spec = lambda symbol: unknown_cfd_spec(symbol, "test")
    tick = server_tick(2, age_seconds=1.0)

    info = SimpleNamespace(visible=True)
    with patch.object(adapter_module.mt5, "symbol_info", return_value=info), \
            patch.object(adapter_module.mt5, "symbol_info_tick", return_value=tick), \
            patch.object(adapter_module.market_data_pipeline, "process",
                         return_value={"status": "success", "event_id": 7}):
        poller._poll_cycle()

    expected = server_msc_to_utc(tick.time_msc, 2).isoformat()
    for details in poller.status["symbols"].values():
        assert details["status"] == "receiving"
        assert details["last_tick_time"] == expected


# --------------------------------------------------
# API AND DIAGNOSTIC SCRIPT
# --------------------------------------------------

def test_mt5_status_reports_broker_clock():
    import main

    body = TestClient(main.app).get("/mt5/status").json()
    assert body["broker_clock"]["setting"] == OFFSET_ENV_VAR
    assert set(body["broker_clock"]) == {
        "setting", "configured_offset_hours", "configured_offset",
        "configuration_error",
    }


def test_diagnostic_script_uses_configured_offset(monkeypatch, capsys):
    import diagnose_mt5_ticks as diagnose

    monkeypatch.setenv(OFFSET_ENV_VAR, "2")
    tick = server_tick(2, age_seconds=1.0)
    mt5 = diagnose.mt5

    with patch.object(mt5, "initialize", return_value=True), \
            patch.object(mt5, "shutdown", return_value=None), \
            patch.object(mt5, "symbol_info", return_value=SimpleNamespace(visible=True)), \
            patch.object(mt5, "symbol_info_tick", return_value=tick):
        diagnose.main()

    output = capsys.readouterr().out
    assert "Configured server offset: UTC+2" in output
    assert "FRESH TICK" in output
    assert "INVALID FUTURE TIMESTAMP" not in output


def test_diagnostic_script_without_offset(monkeypatch, capsys):
    import diagnose_mt5_ticks as diagnose

    tick = server_tick(2, age_seconds=1.0)
    mt5 = diagnose.mt5

    with patch.object(mt5, "initialize", return_value=True), \
            patch.object(mt5, "shutdown", return_value=None), \
            patch.object(mt5, "symbol_info", return_value=SimpleNamespace(visible=True)), \
            patch.object(mt5, "symbol_info_tick", return_value=tick):
        diagnose.main()

    output = capsys.readouterr().out
    assert f"{OFFSET_ENV_VAR} is not set" in output
    assert "Implied server offset if this tick is fresh: UTC+2" in output
    assert "OFFSET NOT CONFIGURED" in output
