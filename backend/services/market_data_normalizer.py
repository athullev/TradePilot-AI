
from datetime import datetime, timezone


# --------------------------------
# TIMESTAMP NORMALIZATION
# --------------------------------

def normalize_timestamp(timestamp: datetime) -> datetime:
    """
    Convert timestamps into UTC format.
    """

    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)

    return timestamp.astimezone(timezone.utc)


# --------------------------------
# PRICE NORMALIZATION
# --------------------------------

def normalize_price(price: float) -> float:
    """
    Validate and standardize market prices.
    """

    if price <= 0:
        raise ValueError("Market price must be greater than zero.")

    return round(float(price), 8)


# --------------------------------
# VOLUME NORMALIZATION
# --------------------------------

def normalize_volume(volume: float) -> float:
    """
    Validate and standardize market volume.
    """

    if volume < 0:
        raise ValueError("Market volume cannot be negative.")

    return float(volume)
