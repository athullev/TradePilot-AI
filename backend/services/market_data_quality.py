
from schemas.market_data import MarketEvent


def get_value(value):
    """Safely read enum values or strings."""
    return value.value if hasattr(value, "value") else value


def validate_market_data_quality(event: MarketEvent) -> dict:
    """
    Check the quality and completeness of a market event.

    Errors indicate invalid data.
    Warnings indicate incomplete or uncertain data.
    """

    errors = []
    warnings = []

    event_type = get_value(event.event_type)
    aggressor_side = get_value(event.aggressor_side)
    data_quality = get_value(event.data_quality)

    # 1. Validate source
    if not event.source or not event.source.strip():
        errors.append("Market data source is missing.")

    # 2. Validate trade events
    if event_type == "trade":

        if event.last_price is None:
            errors.append("Trade event is missing last_price.")

        if event.volume is None:
            warnings.append("Trade volume is unavailable.")

        if aggressor_side == "unknown":
            warnings.append(
                "Aggressor side is unknown. CVD classification may be unavailable."
            )

    # 3. Validate quote events
    elif event_type == "quote":

        if event.bid is None or event.ask is None:
            errors.append("Quote event requires both bid and ask prices.")

        elif event.bid > event.ask:
            errors.append("Bid price cannot be greater than ask price.")

    # 4. Check data quality metadata
    if data_quality == "unknown":
        warnings.append("Data quality classification is unknown.")

    # 5. Build validation result
    return {
        "status": "failed" if errors else "passed",
        "is_valid": len(errors) == 0,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "errors": errors,
        "warnings": warnings
    }
