
import sys
from pathlib import Path

# Add the backend folder to Python's import path
sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "backend")
)

from schemas.market_data import (
    MarketEvent,
    MarketSymbol,
    MarketType,
    EventType,
    AggressorSide,
    DataQuality,
)

from services.market_data_store import (
    initialize_database,
    save_market_event,
)


def test_save_market_event():

    # Create the database table
    initialize_database()

    # Create a sample NQ futures trade
    event = MarketEvent(
        symbol=MarketSymbol.NQ,
        market_type=MarketType.FUTURES,
        event_type=EventType.TRADE,
        last_price=25000.50,
        volume=2,
        aggressor_side=AggressorSide.BUY,
        source="test",
        data_quality=DataQuality.EXCHANGE,
    )

    # Save the event into SQLite
    save_market_event(event)

    # Verify the event has the expected price
    assert event.last_price == 25000.50
