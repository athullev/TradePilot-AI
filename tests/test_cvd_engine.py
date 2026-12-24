
from datetime import datetime, timezone

import pytest

from schemas.market_data import MarketEvent
from services.cvd_engine import CVDEngine


def create_trade(aggressor, volume=10):
    return MarketEvent(
        timestamp=datetime.now(timezone.utc),
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=21500.0,
        volume=volume,
        aggressor_side=aggressor,
        source="test",
        data_quality="exchange"
    )


def test_initial_cvd_is_zero():
    engine = CVDEngine()

    result = engine.get_summary()

    assert result["buy_volume"] == 0
    assert result["sell_volume"] == 0
    assert result["cumulative_delta"] == 0


def test_buy_trade_increases_cvd():
    engine = CVDEngine()

    result = engine.process_trade(create_trade("buy", 10))

    assert result["buy_volume"] == 10
    assert result["cumulative_delta"] == 10


def test_sell_trade_decreases_cvd():
    engine = CVDEngine()

    result = engine.process_trade(create_trade("sell", 10))

    assert result["sell_volume"] == 10
    assert result["cumulative_delta"] == -10


def test_mixed_trades_calculate_cvd():
    engine = CVDEngine()

    engine.process_trade(create_trade("buy", 10))
    engine.process_trade(create_trade("sell", 5))
    result = engine.process_trade(create_trade("buy", 15))

    assert result["buy_volume"] == 25
    assert result["sell_volume"] == 5
    assert result["cumulative_delta"] == 20


def test_unknown_aggressor_is_excluded():
    engine = CVDEngine()

    result = engine.process_trade(create_trade("unknown", 20))

    assert result["cumulative_delta"] == 0
    assert result["unknown_trades"] == 1
    assert result["processed_trades"] == 0


def test_missing_volume_is_tracked():
    engine = CVDEngine()

    result = engine.process_trade(create_trade("buy", None))

    assert result["unavailable_volume_trades"] == 1
    assert result["buy_volume"] == 0


def test_non_trade_event_is_rejected():
    engine = CVDEngine()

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


def test_multiple_trades():
    engine = CVDEngine()

    events = [
        create_trade("buy", 10),
        create_trade("sell", 5),
        create_trade("sell", 3),
        create_trade("buy", 8)
    ]

    result = engine.process_trades(events)

    assert result["buy_volume"] == 18
    assert result["sell_volume"] == 8
    assert result["cumulative_delta"] == 10
    assert result["processed_trades"] == 4


def test_reset_clears_cvd():
    engine = CVDEngine()

    engine.process_trade(create_trade("buy", 100))
    engine.reset()

    result = engine.get_summary()

    assert result["buy_volume"] == 0
    assert result["sell_volume"] == 0
    assert result["cumulative_delta"] == 0
    assert result["processed_trades"] == 0


def test_zero_volume_trade():
    engine = CVDEngine()

    result = engine.process_trade(create_trade("buy", 0))

    assert result["buy_volume"] == 0
    assert result["processed_trades"] == 1
