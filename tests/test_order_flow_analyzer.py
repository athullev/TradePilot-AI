
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent
from services.order_flow_analyzer import OrderFlowAnalyzer


def create_trade(price=21500, volume=10, aggressor="buy"):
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


@pytest.fixture
def analyzer():
    return OrderFlowAnalyzer()


def test_analyzer_initializes(analyzer):
    assert analyzer.processed_trade_count == 0


def test_process_single_trade(analyzer):
    result = analyzer.process_trade(create_trade())

    assert result["status"] == "analysed"
    assert result["processed_trade_count"] == 1


def test_process_multiple_trades(analyzer):
    for _ in range(5):
        analyzer.process_trade(create_trade())

    assert analyzer.processed_trade_count == 5


def test_volume_profile_is_updated(analyzer):
    analyzer.process_trade(
        create_trade(price=21500, volume=20)
    )

    result = analyzer.get_summary()

    assert result["volume_profile"]["total_volume"] == 20
    assert result["volume_profile"]["poc"] == 21500


def test_cvd_engine_receives_trade(analyzer):
    analyzer.process_trade(
        create_trade(volume=20, aggressor="buy")
    )

    result = analyzer.get_summary()

    assert result["cvd"]["cumulative_delta"] == 20


def test_combined_result_contains_all_engines(analyzer):
    result = analyzer.process_trade(create_trade())

    expected_keys = [
        "volume_profile",
        "cvd",
        "footprint",
        "absorption",
        "tape_speed",
        "big_order",
        "market_regime"
    ]

    for key in expected_keys:
        assert key in result


def test_market_regime_is_unavailable_with_single_price(analyzer):
    result = analyzer.process_trade(create_trade(price=21500))

    assert result["market_regime"] is None


def test_get_summary_returns_analysis(analyzer):
    analyzer.process_trade(create_trade())

    result = analyzer.get_summary()

    assert result["processed_trade_count"] == 1
    assert "volume_profile" in result
    assert "cvd" in result
    assert "big_order" in result


def test_reset_clears_all_engines(analyzer):
    analyzer.process_trade(create_trade())

    analyzer.reset()

    assert analyzer.processed_trade_count == 0
    assert analyzer.volume_profile.get_total_volume() == 0
    assert analyzer.get_summary()["volume_profile"]["poc"] is None


def test_quote_event_is_rejected(analyzer):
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
        analyzer.process_trade(event)


def test_missing_volume_is_rejected(analyzer):
    event = create_trade(volume=None)

    with pytest.raises(ValueError, match="volume is unavailable"):
        analyzer.process_trade(event)


def test_negative_volume_is_rejected():
    with pytest.raises(ValidationError):
        create_trade(volume=-5)


def test_invalid_price_is_rejected(analyzer):
    event = create_trade().model_copy(
        update={"last_price": None}
    )

    with pytest.raises(ValueError, match="Trade price"):
        analyzer.process_trade(event)


def test_reset_allows_new_processing(analyzer):
    analyzer.process_trade(create_trade())
    analyzer.reset()

    result = analyzer.process_trade(
        create_trade(price=21600, volume=15)
    )

    assert result["processed_trade_count"] == 1
    assert result["volume_profile"]["total_volume"] == 15
