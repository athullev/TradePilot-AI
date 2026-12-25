
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent
from services.footprint_engine import FootprintEngine


def create_trade(price, aggressor, volume=10):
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


def test_initial_footprint_is_empty():
    engine = FootprintEngine()

    result = engine.get_profile()

    assert result["price_levels"] == {}
    assert result["total_bid_volume"] == 0
    assert result["total_ask_volume"] == 0
    assert result["total_delta"] == 0


def test_buy_trade_adds_ask_volume():
    engine = FootprintEngine()

    result = engine.process_trade(create_trade(100, "buy", 20))

    assert result["price_levels"][100.0]["ask_volume"] == 20
    assert result["total_ask_volume"] == 20


def test_sell_trade_adds_bid_volume():
    engine = FootprintEngine()

    result = engine.process_trade(create_trade(100, "sell", 15))

    assert result["price_levels"][100.0]["bid_volume"] == 15
    assert result["total_bid_volume"] == 15


def test_delta_calculation():
    engine = FootprintEngine()

    engine.process_trade(create_trade(100, "buy", 30))
    result = engine.process_trade(create_trade(100, "sell", 10))

    assert result["price_levels"][100.0]["delta"] == 20
    assert result["total_delta"] == 20


def test_price_grouping_by_tick_size():
    engine = FootprintEngine(tick_size=1.0)

    engine.process_trade(create_trade(100.2, "buy", 10))
    result = engine.process_trade(create_trade(100.4, "buy", 5))

    assert result["price_levels"][100.0]["ask_volume"] == 15


def test_unknown_aggressor_is_excluded():
    engine = FootprintEngine()

    result = engine.process_trade(create_trade(100, "unknown", 20))

    assert result["total_delta"] == 0
    assert result["unknown_trades"] == 1
    assert result["processed_trades"] == 0


def test_missing_volume_is_tracked():
    engine = FootprintEngine()

    result = engine.process_trade(create_trade(100, "buy", None))

    assert result["unavailable_volume_trades"] == 1
    assert result["total_ask_volume"] == 0


def test_non_trade_event_is_rejected():
    engine = FootprintEngine()

    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="quote",
        bid=100,
        ask=101,
        source="test",
        data_quality="exchange"
    )

    with pytest.raises(ValueError, match="only accepts trade"):
        engine.process_trade(event)


def test_negative_volume_is_rejected():
    with pytest.raises(ValidationError):
        create_trade(100, "buy", -5)


def test_invalid_tick_size_is_rejected():
    with pytest.raises(ValueError):
        FootprintEngine(tick_size=0)


def test_invalid_imbalance_ratio_is_rejected():
    with pytest.raises(ValueError):
        FootprintEngine(imbalance_ratio=1)


def test_buy_imbalance_detection():
    engine = FootprintEngine(
        tick_size=1,
        imbalance_ratio=3,
        minimum_volume=1
    )

    engine.process_trade(create_trade(100, "sell", 5))
    result = engine.process_trade(create_trade(101, "buy", 20))

    buy_imbalances = [
        item for item in result["imbalances"]
        if item["type"] == "buy" and item["price"] == 101
    ]

    assert len(buy_imbalances) == 1
    assert buy_imbalances[0]["ratio"] == 4


def test_sell_imbalance_detection():
    engine = FootprintEngine(
        tick_size=1,
        imbalance_ratio=3,
        minimum_volume=1
    )

    engine.process_trade(create_trade(101, "buy", 5))
    result = engine.process_trade(create_trade(100, "sell", 20))

    sell_imbalances = [
        item for item in result["imbalances"]
        if item["type"] == "sell" and item["price"] == 100
    ]

    assert len(sell_imbalances) == 1
    assert sell_imbalances[0]["ratio"] == 4


def test_reset_clears_footprint():
    engine = FootprintEngine()

    engine.process_trade(create_trade(100, "buy", 20))
    engine.reset()

    result = engine.get_profile()

    assert result["price_levels"] == {}
    assert result["total_delta"] == 0
    assert result["processed_trades"] == 0
