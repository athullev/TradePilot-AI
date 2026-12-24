
import pytest
from datetime import datetime, timezone, timedelta

from services.market_data_normalizer import (
    normalize_timestamp,
    normalize_price,
    normalize_volume,
)


def test_normalize_timestamp_to_utc():
    timestamp = datetime(
        2026, 12, 19, 10, 0,
        tzinfo=timezone(timedelta(hours=5, minutes=30))
    )

    result = normalize_timestamp(timestamp)

    assert result.hour == 4
    assert result.minute == 30
    assert result.tzinfo == timezone.utc


def test_normalize_naive_timestamp():
    timestamp = datetime(2026, 12, 19, 10, 0)

    result = normalize_timestamp(timestamp)

    assert result.tzinfo == timezone.utc


def test_normalize_price():
    assert normalize_price(21500.256789123) == 21500.25678912


def test_invalid_price():
    with pytest.raises(ValueError):
        normalize_price(-100)


def test_normalize_volume():
    assert normalize_volume(10) == 10.0


def test_zero_volume():
    assert normalize_volume(0) == 0.0


def test_negative_volume():
    with pytest.raises(ValueError):
        normalize_volume(-5)
