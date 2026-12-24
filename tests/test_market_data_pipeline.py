
from schemas.market_data import MarketEvent
from services.market_data_pipeline import MarketDataPipeline


def create_valid_event(**overrides):
    data = {
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "trade",
        "last_price": 21500.0,
        "volume": 10,
        "aggressor_side": "buy",
        "source": "pipeline_test",
        "data_quality": "exchange"
    }

    data.update(overrides)
    return MarketEvent(**data)


def test_valid_event_is_processed():
    pipeline = MarketDataPipeline()
    event = create_valid_event()

    result = pipeline.process(event)

    assert result["status"] == "success"
    assert result["event_id"] is not None
    assert result["quality"]["is_valid"] is True


def test_invalid_event_is_rejected():
    pipeline = MarketDataPipeline()
    event = create_valid_event(last_price=None)

    result = pipeline.process(event)

    assert result["status"] == "failed"
    assert result["quality"]["is_valid"] is False
    assert result["quality"]["error_count"] > 0


def test_unknown_aggressor_side_does_not_reject_event():
    pipeline = MarketDataPipeline()
    event = create_valid_event(aggressor_side="unknown")

    result = pipeline.process(event)

    assert result["status"] == "success"
    assert result["quality"]["warning_count"] > 0
