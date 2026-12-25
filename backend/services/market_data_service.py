
from schemas.market_data import (
    MarketEvent,
    MarketSymbol,
    MarketType,
    EventType,
)

from services.market_data_store import save_market_event

from services.market_data_normalizer import (
    normalize_timestamp,
    normalize_price,
    normalize_volume,
)


def validate_market_event(event: MarketEvent) -> MarketEvent:
    """Validate market-specific rules."""

    cfd_symbols = {
        MarketSymbol.NASDAQ_CFD,
        MarketSymbol.US30_CFD,
    }

    futures_symbols = {
        MarketSymbol.NQ,
        MarketSymbol.YM,
    }

    if event.symbol in cfd_symbols and event.market_type != MarketType.CFD:
        raise ValueError("CFD symbols must use CFD market type.")

    if event.symbol in futures_symbols and event.market_type != MarketType.FUTURES:
        raise ValueError("Futures symbols must use futures market type.")

    if event.event_type == EventType.TRADE:
        if event.last_price is None:
            raise ValueError("Trade events require a last_price.")

    if event.event_type == EventType.QUOTE:
        if event.bid is None or event.ask is None:
            raise ValueError("Quote events require both bid and ask prices.")

        if event.bid > event.ask:
            raise ValueError("Bid price cannot be greater than ask price.")

    return event


def process_market_event(event: MarketEvent) -> int:
    """
    Validate, normalize and save market events.
    """

    validated_event = prepare_market_event(event)

    event_id = save_market_event(validated_event)

    return event_id


def prepare_market_event(event: MarketEvent) -> MarketEvent:
    """
    Validate and normalize a market event without saving it.

    Normalization updates the event in place (UTC timestamp, rounded
    prices) and the same event is returned.
    """

    validated_event = validate_market_event(event)

    validated_event.timestamp = normalize_timestamp(
        validated_event.timestamp
    )

    if validated_event.last_price is not None:
        validated_event.last_price = normalize_price(
            validated_event.last_price
        )

    if validated_event.bid is not None:
        validated_event.bid = normalize_price(validated_event.bid)

    if validated_event.ask is not None:
        validated_event.ask = normalize_price(validated_event.ask)

    if validated_event.volume is not None:
        validated_event.volume = normalize_volume(
            validated_event.volume
        )

    return validated_event
