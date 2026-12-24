
import pytest
from pydantic import ValidationError

from schemas.market_data import MarketEvent


def test_valid_nq_futures_trade():
    event = MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=21500.25,
        volume=10,
        aggressor_side="buy",
        source="test_feed",
        data_quality="exchange"
    )

    assert event.symbol == "NQ"
    assert event.market_type == "futures"
    assert event.last_price == 21500.25


def test_invalid_symbol_is_rejected():
    with pytest.raises(ValidationError):
        MarketEvent(
            symbol="INVALID",
            market_type="futures",
            event_type="trade",
            last_price=21500.25,
            volume=10,
            source="test_feed"
        )
