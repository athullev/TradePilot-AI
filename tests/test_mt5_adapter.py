
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from services.mt5_adapter import MT5MarketDataAdapter


@pytest.fixture
def adapter():
    # Fake ticks below are made in UTC, i.e. a UTC+0 broker server.
    instance = MT5MarketDataAdapter(server_utc_offset_hours=0)
    instance.connected = True
    return instance


def create_tick(bid=21500.0, ask=21501.0, age_seconds=5):
    timestamp = datetime.now(timezone.utc).timestamp() - age_seconds

    return SimpleNamespace(
        bid=bid,
        ask=ask,
        time_msc=int(timestamp * 1000)
    )


def test_unsupported_symbol_is_rejected(adapter):
    with pytest.raises(ValueError, match="Unsupported MT5 symbol"):
        adapter.get_tick("INVALID")


def test_missing_tick_returns_none(adapter):
    info = SimpleNamespace(visible=True)

    with patch("services.mt5_adapter.mt5.symbol_info", return_value=info):
        with patch("services.mt5_adapter.mt5.symbol_info_tick", return_value=None):
            assert adapter.get_tick("USTEC") is None


def test_stale_tick_is_rejected(adapter):
    tick = create_tick(age_seconds=120)
    info = SimpleNamespace(visible=True)

    with patch("services.mt5_adapter.mt5.symbol_info", return_value=info):
        with patch("services.mt5_adapter.mt5.symbol_info_tick", return_value=tick):
            assert adapter.get_tick("USTEC") is None


def test_fresh_tick_is_accepted(adapter):
    tick = create_tick(age_seconds=5)
    info = SimpleNamespace(visible=True)

    with patch("services.mt5_adapter.mt5.symbol_info", return_value=info):
        with patch("services.mt5_adapter.mt5.symbol_info_tick", return_value=tick):
            result = adapter.get_tick("USTEC")

            assert result is tick


def test_invalid_bid_ask_is_rejected(adapter):
    tick = create_tick(bid=21502.0, ask=21501.0)
    info = SimpleNamespace(visible=True)

    with patch("services.mt5_adapter.mt5.symbol_info", return_value=info):
        with patch("services.mt5_adapter.mt5.symbol_info_tick", return_value=tick):
            with pytest.raises(ValueError, match="Invalid MT5 bid/ask"):
                adapter.get_tick("USTEC")


def test_zero_bid_returns_none(adapter):
    tick = create_tick(bid=0.0, ask=21501.0)
    info = SimpleNamespace(visible=True)

    with patch("services.mt5_adapter.mt5.symbol_info", return_value=info):
        with patch("services.mt5_adapter.mt5.symbol_info_tick", return_value=tick):
            assert adapter.get_tick("USTEC") is None


def test_adapter_requires_connection():
    adapter = MT5MarketDataAdapter()

    with pytest.raises(ConnectionError, match="MT5 is not connected"):
        adapter.get_tick("USTEC")
