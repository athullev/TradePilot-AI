
from datetime import datetime, timedelta, timezone

import pytest

from schemas.market_data import (
    MarketEvent,
    MarketSymbol,
    MarketType,
    EventType,
    AggressorSide,
    DataQuality,
)
from services.market_bar_builder import MarketBarBuilder


def create_trade(
    price=21500.0,
    volume=10.0,
    aggressor=AggressorSide.BUY,
    timestamp=None
):
    return MarketEvent(
        timestamp=timestamp or datetime.now(timezone.utc),
        symbol=MarketSymbol.NQ,
        market_type=MarketType.FUTURES,
        event_type=EventType.TRADE,
        last_price=price,
        volume=volume,
        aggressor_side=aggressor,
        source="test",
        data_quality=DataQuality.UNKNOWN,
    )


def test_builder_initialization():
    builder = MarketBarBuilder(timeframe_seconds=60)

    assert builder.timeframe_seconds == 60
    assert builder.processed_trades == 0
    assert builder.current_bar is None


def test_invalid_timeframe():
    with pytest.raises(ValueError):
        MarketBarBuilder(timeframe_seconds=0)


def test_builds_ohlcv_bar():
    builder = MarketBarBuilder(60)

    timestamp = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    builder.process_trade(create_trade(21500, 10, timestamp=timestamp))
    builder.process_trade(
        create_trade(21505, 5, AggressorSide.BUY,
                     timestamp + timedelta(seconds=10))
    )
    builder.process_trade(
        create_trade(21502, 8, AggressorSide.SELL,
                     timestamp + timedelta(seconds=20))
    )

    bar = builder.get_current_bar()

    assert bar["open"] == 21500
    assert bar["high"] == 21505
    assert bar["low"] == 21500
    assert bar["close"] == 21502
    assert bar["volume"] == 23
    assert bar["buy_volume"] == 15
    assert bar["sell_volume"] == 8
    assert bar["delta"] == 7
    assert bar["trade_count"] == 3


def test_cumulative_delta_across_bars():
    builder = MarketBarBuilder(60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    builder.process_trade(
        create_trade(21500, 10, AggressorSide.BUY, start)
    )

    result = builder.process_trade(
        create_trade(
            21510,
            5,
            AggressorSide.SELL,
            start + timedelta(seconds=60)
        )
    )

    assert result["completed_bar"]["cumulative_delta"] == 10
    assert result["current_bar"]["cumulative_delta"] == 5


def test_unknown_aggressor_excluded_from_delta():
    builder = MarketBarBuilder(60)

    timestamp = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    builder.process_trade(
        create_trade(21500, 10, AggressorSide.UNKNOWN, timestamp)
    )

    bar = builder.get_current_bar()

    assert bar["volume"] == 10
    assert bar["unknown_volume"] == 10
    assert bar["delta"] == 0
    assert bar["unknown_trades"] == 1


def test_missing_volume_tracking():
    builder = MarketBarBuilder(60)

    builder.process_trade(
        create_trade(volume=None)
    )

    bar = builder.get_current_bar()

    assert bar["volume"] == 0
    assert bar["unavailable_volume_trades"] == 1
    assert builder.unavailable_volume_trades == 1


def test_flush_finalizes_bar():
    builder = MarketBarBuilder(60)

    builder.process_trade(create_trade(price=21500))

    completed = builder.flush()

    assert completed is not None
    assert completed["close"] == 21500
    assert builder.current_bar is None


def test_flush_empty_bar():
    builder = MarketBarBuilder(60)

    assert builder.flush() is None


def test_rejects_non_trade_event():
    builder = MarketBarBuilder(60)

    event = MarketEvent(
        symbol=MarketSymbol.NQ,
        market_type=MarketType.FUTURES,
        event_type=EventType.QUOTE,
        bid=21499,
        ask=21500,
        source="test",
        data_quality=DataQuality.UNKNOWN,
    )

    with pytest.raises(ValueError):
        builder.process_trade(event)


def test_rejects_out_of_order_trade():
    builder = MarketBarBuilder(60)

    start = datetime(2026, 12, 20, 10, 1, 10, tzinfo=timezone.utc)

    builder.process_trade(create_trade(timestamp=start))

    earlier = start - timedelta(seconds=60)

    with pytest.raises(ValueError):
        builder.process_trade(create_trade(timestamp=earlier))


def test_reset_clears_builder():
    builder = MarketBarBuilder(60)

    builder.process_trade(create_trade())

    builder.reset()

    assert builder.current_bar is None
    assert builder.processed_trades == 0
    assert builder.cumulative_delta == 0
    assert builder.unknown_trades == 0


def test_summary():
    builder = MarketBarBuilder(60)

    builder.process_trade(create_trade(volume=10))

    summary = builder.get_summary()

    assert summary["processed_trades"] == 1
    assert summary["timeframe_seconds"] == 60
    assert summary["current_bar"]["volume"] == 10
