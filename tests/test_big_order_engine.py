
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent
from services.big_order_engine import BigOrderEngine


def create_trade(volume=10, aggressor="buy", price=21500):
    return MarketEvent(
        timestamp=datetime.now(timezone.utc),
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=price,
        volume=volume,
        aggressor_side=aggressor,
        source="test",
        data_quality="exchange"
    )


def test_initial_summary():
    engine = BigOrderEngine()

    result = engine.get_summary()

    assert result["history_count"] == 0
    assert result["average_volume"] == 0
    assert result["total_large_order_count"] == 0


def test_first_trades_build_baseline():
    engine = BigOrderEngine(lookback=5)

    engine.process_trade(create_trade(volume=10))
    result = engine.process_trade(create_trade(volume=20))

    assert result["is_large_order"] is False
    assert result["average_volume"] == 10


def test_detects_large_buy_trade():
    engine = BigOrderEngine(
        lookback=5,
        volume_multiplier=3
    )

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))

    result = engine.process_trade(
        create_trade(volume=40, aggressor="buy")
    )

    assert result["is_large_order"] is True
    assert result["aggressor_side"] == "buy"


def test_detects_large_sell_trade():
    engine = BigOrderEngine(
        lookback=5,
        volume_multiplier=3
    )

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))

    result = engine.process_trade(
        create_trade(volume=40, aggressor="sell")
    )

    assert result["is_large_order"] is True
    assert result["aggressor_side"] == "sell"


def test_detects_large_trade_with_unknown_aggressor():
    engine = BigOrderEngine()

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))

    result = engine.process_trade(
        create_trade(volume=40, aggressor="unknown")
    )

    assert result["is_large_order"] is True
    assert result["aggressor_side"] == "unknown"


def test_normal_trade_is_not_flagged():
    engine = BigOrderEngine()

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))

    result = engine.process_trade(create_trade(volume=20))

    assert result["is_large_order"] is False


def test_large_order_summary():
    engine = BigOrderEngine()

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=40, aggressor="buy"))

    result = engine.get_summary()

    assert result["large_buy_count"] == 1
    assert result["large_order_volume"] == 40
    assert result["total_large_order_count"] == 1


def test_rolling_history_respects_lookback():
    engine = BigOrderEngine(lookback=3)

    for volume in [10, 20, 30, 40, 50]:
        engine.process_trade(create_trade(volume=volume))

    result = engine.get_summary()

    assert result["history_count"] == 3
    assert result["average_volume"] == 40


def test_missing_volume_is_unavailable():
    engine = BigOrderEngine()

    result = engine.process_trade(create_trade(volume=None))

    assert result["status"] == "unavailable"
    assert result["is_large_order"] is False
    assert engine.get_summary()["history_count"] == 0


def test_reset_clears_engine():
    engine = BigOrderEngine()

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=40))

    engine.reset()

    result = engine.get_summary()

    assert result["history_count"] == 0
    assert result["large_order_volume"] == 0
    assert result["total_large_order_count"] == 0


def test_invalid_lookback():
    with pytest.raises(ValueError):
        BigOrderEngine(lookback=1)


def test_invalid_volume_multiplier():
    with pytest.raises(ValueError):
        BigOrderEngine(volume_multiplier=0)


def test_invalid_minimum_average_volume():
    with pytest.raises(ValueError):
        BigOrderEngine(minimum_average_volume=-1)


def test_non_trade_event_rejected():
    engine = BigOrderEngine()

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


def test_negative_trade_volume_rejected():
    with pytest.raises(ValidationError):
        create_trade(volume=-5)


def test_zero_volume_is_accepted():
    engine = BigOrderEngine()

    result = engine.process_trade(create_trade(volume=0))

    assert result["status"] == "analysed"
    assert result["volume"] == 0


def test_invalid_price_rejected():
    engine = BigOrderEngine()

    event = create_trade(volume=10)

    invalid_event = event.model_copy(update={"last_price": None})

    with pytest.raises(ValueError, match="Trade price"):
        engine.process_trade(invalid_event)


def test_large_order_threshold():
    engine = BigOrderEngine(
        volume_multiplier=3,
        minimum_average_volume=5
    )

    engine.process_trade(create_trade(volume=10))
    engine.process_trade(create_trade(volume=10))

    result = engine.process_trade(create_trade(volume=20))

    assert result["large_order_threshold"] == 30
    assert result["is_large_order"] is False
