
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent
from services.absorption_engine import AbsorptionEngine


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


def test_initial_analysis_has_insufficient_data():
    engine = AbsorptionEngine()

    result = engine.get_analysis()

    assert result["status"] == "insufficient_data"
    assert result["trade_count"] == 0
    assert result["signals"] == []


def test_buying_absorption_detection():
    engine = AbsorptionEngine(
        window_size=5,
        minimum_volume=1,
        absorption_ratio=2,
        price_tolerance=0
    )

    engine.process_trade(create_trade(100, "sell", 10))
    engine.process_trade(create_trade(100, "sell", 10))
    result = engine.process_trade(create_trade(100, "sell", 10))

    signal_types = [signal["type"] for signal in result["signals"]]

    assert "buying_absorption" in signal_types


def test_selling_absorption_detection():
    engine = AbsorptionEngine(
        window_size=5,
        minimum_volume=1,
        absorption_ratio=2,
        price_tolerance=0
    )

    engine.process_trade(create_trade(100, "buy", 10))
    engine.process_trade(create_trade(100, "buy", 10))
    result = engine.process_trade(create_trade(100, "buy", 10))

    signal_types = [signal["type"] for signal in result["signals"]]

    assert "selling_absorption" in signal_types


def test_buying_exhaustion_detection():
    engine = AbsorptionEngine(
        window_size=6,
        minimum_volume=1,
        exhaustion_ratio=0.5,
        price_tolerance=0
    )

    engine.process_trade(create_trade(100, "buy", 20))
    engine.process_trade(create_trade(101, "buy", 20))
    engine.process_trade(create_trade(102, "buy", 20))
    engine.process_trade(create_trade(103, "buy", 1))
    engine.process_trade(create_trade(104, "buy", 1))
    result = engine.process_trade(create_trade(105, "buy", 1))

    signal_types = [signal["type"] for signal in result["signals"]]

    assert "buying_exhaustion" in signal_types


def test_selling_exhaustion_detection():
    engine = AbsorptionEngine(
        window_size=6,
        minimum_volume=1,
        exhaustion_ratio=0.5,
        price_tolerance=0
    )

    engine.process_trade(create_trade(105, "sell", 20))
    engine.process_trade(create_trade(104, "sell", 20))
    engine.process_trade(create_trade(103, "sell", 20))
    engine.process_trade(create_trade(102, "sell", 1))
    engine.process_trade(create_trade(101, "sell", 1))
    result = engine.process_trade(create_trade(100, "sell", 1))

    signal_types = [signal["type"] for signal in result["signals"]]

    assert "selling_exhaustion" in signal_types


def test_unknown_aggressor_is_excluded():
    engine = AbsorptionEngine()

    result = engine.process_trade(
        create_trade(100, "unknown", 20)
    )

    assert result["trade_count"] == 0
    assert result["unknown_trades"] == 1
    assert result["signals"] == []


def test_missing_volume_is_tracked():
    engine = AbsorptionEngine()

    result = engine.process_trade(
        create_trade(100, "buy", None)
    )

    assert result["unavailable_volume_trades"] == 1
    assert result["trade_count"] == 0


def test_non_trade_event_is_rejected():
    engine = AbsorptionEngine()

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


def test_invalid_window_size_is_rejected():
    with pytest.raises(ValueError, match="at least 3"):
        AbsorptionEngine(window_size=2)


def test_invalid_absorption_ratio_is_rejected():
    with pytest.raises(ValueError, match="greater than one"):
        AbsorptionEngine(absorption_ratio=1)


def test_reset_clears_analysis():
    engine = AbsorptionEngine()

    engine.process_trade(create_trade(100, "buy", 20))
    engine.reset()

    result = engine.get_analysis()

    assert result["trade_count"] == 0
    assert result["signals"] == []
    assert result["unknown_trades"] == 0


def test_rolling_window_discards_old_trades():
    engine = AbsorptionEngine(window_size=3)

    engine.process_trade(create_trade(100, "buy", 10))
    engine.process_trade(create_trade(101, "buy", 10))
    engine.process_trade(create_trade(102, "sell", 5))
    result = engine.process_trade(create_trade(103, "sell", 5))

    assert result["trade_count"] == 3
    assert result["buy_volume"] == 10
    assert result["sell_volume"] == 10
