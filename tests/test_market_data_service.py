
import pytest

from schemas.market_data import MarketEvent

from services.market_data_service import (
    validate_market_event,
    process_market_event,
)

from services.market_data_store import (
    initialize_database,
    get_connection,
)

from services.market_data_pipeline import MarketDataPipeline


def test_valid_nq_futures_event():
    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=21500.25,
        volume=10,
        source="test_feed"
    )

    result = validate_market_event(event)

    assert result.symbol == "NQ"


def test_nq_cannot_use_cfd_market_type():
    event = MarketEvent(
        symbol="NQ",
        market_type="cfd",
        event_type="trade",
        last_price=21500.25,
        source="test_feed"
    )

    with pytest.raises(ValueError):
        validate_market_event(event)


def test_trade_requires_last_price():
    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        source="test_feed"
    )

    with pytest.raises(ValueError, match="last_price"):
        validate_market_event(event)


def test_quote_requires_bid_and_ask():
    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="quote",
        bid=21500.00,
        source="test_feed"
    )

    with pytest.raises(ValueError, match="bid and ask"):
        validate_market_event(event)


def test_bid_cannot_exceed_ask():
    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="quote",
        bid=21501.00,
        ask=21500.00,
        source="test_feed"
    )

    with pytest.raises(ValueError, match="Bid price"):
        validate_market_event(event)


def test_process_market_event_saves_to_database():
    initialize_database()

    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=21500.25,
        volume=10,
        source="test_feed"
    )

    event_id = process_market_event(event)

    assert event_id is not None

    with get_connection() as connection:
        saved_event = connection.execute(
            """
            SELECT symbol, market_type, event_type,
                   last_price, volume, source
            FROM market_events
            WHERE id = ?
            """,
            (event_id,)
        ).fetchone()

    assert saved_event is not None
    assert saved_event == (
        "NQ",
        "futures",
        "trade",
        21500.25,
        10.0,
        "test_feed"
    )


def test_market_data_pipeline_processes_event():
    pipeline = MarketDataPipeline()

    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=21500.25,
        volume=10,
        source="pipeline_test"
    )

    result = pipeline.process(event)

    assert result["status"] == "success"
    assert result["symbol"] == "NQ"
    assert result["market_type"] == "futures"
    assert result["event_id"] is not None
