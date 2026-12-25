
from schemas.market_data import MarketEvent
from services.market_data_quality import validate_market_data_quality


def create_trade_event(**overrides):
    data = {
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "trade",
        "last_price": 21500.0,
        "volume": 10,
        "aggressor_side": "buy",
        "source": "test_source",
        "data_quality": "exchange"
    }

    data.update(overrides)
    return MarketEvent(**data)


def test_valid_trade_event_passes():
    event = create_trade_event()

    result = validate_market_data_quality(event)

    assert result["status"] == "passed"
    assert result["is_valid"] is True
    assert result["error_count"] == 0


def test_missing_trade_volume_creates_warning():
    event = create_trade_event(volume=None)

    result = validate_market_data_quality(event)

    assert result["is_valid"] is True
    assert result["warning_count"] > 0


def test_unknown_aggressor_side_creates_warning():
    event = create_trade_event(aggressor_side="unknown")

    result = validate_market_data_quality(event)

    assert result["is_valid"] is True
    assert any("Aggressor side" in warning for warning in result["warnings"])


def test_unknown_data_quality_creates_warning():
    event = create_trade_event(data_quality="unknown")

    result = validate_market_data_quality(event)

    assert result["is_valid"] is True
    assert any("Data quality" in warning for warning in result["warnings"])


def test_missing_trade_price_fails():
    event = create_trade_event(last_price=None)

    result = validate_market_data_quality(event)

    assert result["status"] == "failed"
    assert result["is_valid"] is False
    assert result["error_count"] == 1
