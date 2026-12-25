
from datetime import datetime, timedelta, timezone

from schemas.market_data import (
    MarketEvent,
    MarketSymbol,
    MarketType,
    EventType,
    AggressorSide,
    DataQuality,
)
from services.order_flow_analyzer import OrderFlowAnalyzer


def create_trade(price, volume, aggressor, timestamp):
    return MarketEvent(
        timestamp=timestamp,
        symbol=MarketSymbol.NQ,
        market_type=MarketType.FUTURES,
        event_type=EventType.TRADE,
        last_price=price,
        volume=volume,
        aggressor_side=aggressor,
        source="integration_test",
        data_quality=DataQuality.UNKNOWN,
    )


def test_analyzer_builds_market_bars():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    first = create_trade(
        21500, 10, AggressorSide.BUY, start
    )

    analyzer.process_trade(first)

    assert analyzer.processed_trade_count == 1
    assert analyzer.processed_bar_count == 0

    current_bar = analyzer.market_bar_builder.get_current_bar()

    assert current_bar["open"] == 21500
    assert current_bar["volume"] == 10


def test_completed_bar_reaches_divergence_engine():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    analyzer.process_trade(
        create_trade(21500, 10, AggressorSide.BUY, start)
    )

    result = analyzer.process_trade(
        create_trade(
            21505,
            5,
            AggressorSide.BUY,
            start + timedelta(seconds=60)
        )
    )

    assert result["market_bar"]["completed_bar"] is not None
    assert analyzer.processed_bar_count == 1

    summary = analyzer.cvd_divergence_engine.get_summary()

    assert summary["processed_bars"] == 1


def test_bar_divergence_result_is_returned():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    analyzer.process_trade(
        create_trade(21500, 10, AggressorSide.BUY, start)
    )

    result = analyzer.process_trade(
        create_trade(
            21505,
            5,
            AggressorSide.BUY,
            start + timedelta(seconds=60)
        )
    )

    assert "bar_divergence_result" in result
    assert result["bar_divergence_result"]["bar_count"] == 1


def test_analyzer_summary_contains_bar_builder():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    summary = analyzer.get_summary()

    assert "market_bar_builder" in summary
    assert summary["market_bar_builder"]["timeframe_seconds"] == 60
    assert summary["processed_bar_count"] == 0


def test_reset_clears_bar_and_divergence_engines():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    analyzer.process_trade(
        create_trade(21500, 10, AggressorSide.BUY, start)
    )

    analyzer.process_trade(
        create_trade(
            21505,
            5,
            AggressorSide.BUY,
            start + timedelta(seconds=60)
        )
    )

    analyzer.reset()

    assert analyzer.processed_trade_count == 0
    assert analyzer.processed_bar_count == 0
    assert analyzer.market_bar_builder.current_bar is None
    assert analyzer.market_bar_builder.processed_trades == 0
    assert analyzer.cvd_divergence_engine.get_summary()["processed_bars"] == 0


def test_multiple_completed_bars_are_processed():
    analyzer = OrderFlowAnalyzer(timeframe_seconds=60)

    start = datetime(2026, 12, 20, 10, 0, 10, tzinfo=timezone.utc)

    for minute in range(4):
        analyzer.process_trade(
            create_trade(
                21500 + minute,
                10,
                AggressorSide.BUY,
                start + timedelta(minutes=minute)
            )
        )

    assert analyzer.processed_trade_count == 4
    assert analyzer.processed_bar_count == 3

    summary = analyzer.get_summary()

    assert summary["cvd_divergence"]["processed_bars"] == 3
