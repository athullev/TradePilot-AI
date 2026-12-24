
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent
from services.tape_speed_engine import TapeSpeedEngine


def create_trade(
    seconds_ago=0,
    volume=10,
    aggressor="buy",
    price=21500
):
    return MarketEvent(
        timestamp=datetime.now(timezone.utc)
        - timedelta(seconds=seconds_ago),
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=price,
        volume=volume,
        aggressor_side=aggressor,
        source="test",
        data_quality="exchange"
    )


def test_initial_metrics_are_empty():
    engine = TapeSpeedEngine()

    result = engine.get_metrics()

    assert result["status"] == "insufficient_data"
    assert result["trade_count"] == 0
    assert result["trades_per_second"] == 0


def test_process_trade():
    engine = TapeSpeedEngine(window_seconds=5)

    result = engine.process_trade(create_trade(volume=10))

    assert result["trade_count"] == 1
    assert result["total_volume"] == 10


def test_trade_rate_calculation():
    engine = TapeSpeedEngine(window_seconds=5)

    engine.process_trade(create_trade(seconds_ago=2))
    engine.process_trade(create_trade(seconds_ago=1))
    result = engine.process_trade(create_trade(seconds_ago=0))

    assert result["trades_per_second"] == 0.6


def test_volume_rate_calculation():
    engine = TapeSpeedEngine(window_seconds=5)

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=20))

    result = engine.get_metrics()

    assert result["volume_per_second"] == 6


def test_buy_and_sell_volume():
    engine = TapeSpeedEngine()

    engine.process_trade(
        create_trade(aggressor="buy", volume=20)
    )
    result = engine.process_trade(
        create_trade(aggressor="sell", volume=10)
    )

    assert result["buy_volume"] == 20
    assert result["sell_volume"] == 10


def test_unknown_aggressor_is_tracked():
    engine = TapeSpeedEngine()

    result = engine.process_trade(
        create_trade(aggressor="unknown", volume=15)
    )

    assert result["unknown_trades"] == 1
    assert result["unknown_volume"] == 15


def test_missing_volume_is_tracked():
    engine = TapeSpeedEngine()

    result = engine.process_trade(
        create_trade(volume=None)
    )

    assert result["unavailable_volume_trades"] == 1
    assert result["trade_count"] == 0


def test_expired_trades_are_removed():
    engine = TapeSpeedEngine(window_seconds=5)

    engine.process_trade(create_trade(seconds_ago=10))
    engine.process_trade(create_trade(seconds_ago=0))

    result = engine.get_metrics()

    assert result["trade_count"] == 1


def test_previous_window_rate_comparison():
    engine = TapeSpeedEngine(window_seconds=5)

    engine.update_previous_window_rate(0.2)

    engine.process_trade(create_trade())
    result = engine.get_metrics()

    assert result["trade_rate_change"] == pytest.approx(0.0)


def test_negative_previous_rate_is_rejected():
    engine = TapeSpeedEngine()

    with pytest.raises(ValueError):
        engine.update_previous_window_rate(-1)


def test_invalid_window_duration():
    with pytest.raises(ValueError):
        TapeSpeedEngine(window_seconds=0)


def test_invalid_minimum_trades():
    with pytest.raises(ValueError):
        TapeSpeedEngine(minimum_trades=0)


def test_non_trade_event_is_rejected():
    engine = TapeSpeedEngine()

    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="quote",
        bid=21500,
        ask=21501,
        source="test",
        data_quality="exchange"
    )

    with pytest.raises(ValueError, match="only accepts trade"):
        engine.process_trade(event)


def test_reset_clears_metrics():
    engine = TapeSpeedEngine()

    engine.process_trade(create_trade())
    engine.update_previous_window_rate(0.5)
    engine.reset()

    result = engine.get_metrics()

    assert result["trade_count"] == 0
    assert result["trade_rate_change"] is None
    assert result["total_volume"] == 0


def test_negative_volume_is_rejected():
    with pytest.raises(ValidationError):
        create_trade(volume=-5)
