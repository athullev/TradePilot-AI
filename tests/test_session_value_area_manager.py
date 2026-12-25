
from datetime import datetime, timezone, timedelta

import pytest

from services.session_value_area_manager import (
    SessionValueAreaManager
)


def make_timestamp(day, hour=10, minute=0):
    return datetime(
        2026, 12, day, hour, minute,
        tzinfo=timezone.utc
    )


@pytest.fixture
def manager():
    return SessionValueAreaManager()


def test_manager_initializes(manager):
    result = manager.get_summary()

    assert result["current_session_date"] is None
    assert result["reference_levels"] is None
    assert result["completed_sessions"] == 0


def test_first_trade_starts_session(manager):
    manager.process_trade(
        make_timestamp(20),
        price=21500,
        volume=10
    )

    result = manager.get_summary()

    assert result["current_session_date"] == "2026-12-20"
    assert result["reference_levels"] is None


def test_trades_accumulate_in_current_session(manager):
    manager.process_trade(
        make_timestamp(20),
        21500,
        10
    )

    manager.process_trade(
        make_timestamp(20, 10, 1),
        21501,
        20
    )

    profile = manager.get_current_profile()

    assert profile["total_volume"] == 30


def test_previous_session_levels_are_frozen(manager):
    manager.process_trade(
        make_timestamp(20),
        21500,
        10
    )

    manager.process_trade(
        make_timestamp(20, 10, 1),
        21501,
        20
    )

    manager.process_trade(
        make_timestamp(21),
        21600,
        15
    )

    reference = manager.get_reference_levels()

    assert reference is not None
    assert reference["vah"] is not None
    assert reference["val"] is not None
    assert manager.get_summary()["reference_session_date"] == (
        "2026-12-20"
    )


def test_reference_levels_do_not_change_during_new_session(manager):
    manager.process_trade(make_timestamp(20), 21500, 10)
    manager.process_trade(make_timestamp(20, 10, 1), 21501, 20)

    manager.process_trade(make_timestamp(21), 21600, 15)

    original_reference = manager.get_reference_levels()

    manager.process_trade(make_timestamp(21, 10, 1), 21700, 1000)

    new_reference = manager.get_reference_levels()

    assert new_reference == original_reference


def test_current_profile_is_separate_from_reference_profile(manager):
    manager.process_trade(make_timestamp(20), 21500, 10)
    manager.process_trade(make_timestamp(20, 10, 1), 21501, 20)

    manager.process_trade(make_timestamp(21), 21600, 15)

    current_profile = manager.get_current_profile()
    reference = manager.get_reference_levels()

    assert current_profile["total_volume"] == 15
    assert reference["total_volume"] == 30


def test_new_session_updates_reference(manager):
    manager.process_trade(make_timestamp(20), 21500, 10)
    manager.process_trade(make_timestamp(21), 21600, 15)

    first_reference = manager.get_reference_levels()

    manager.process_trade(make_timestamp(22), 21700, 25)

    second_reference = manager.get_reference_levels()

    assert second_reference["total_volume"] == 15
    assert second_reference != first_reference


def test_out_of_order_session_trade_is_rejected(manager):
    manager.process_trade(make_timestamp(21), 21600, 10)

    with pytest.raises(ValueError, match="Out-of-order"):
        manager.process_trade(make_timestamp(20), 21500, 10)


def test_naive_timestamp_is_rejected(manager):
    timestamp = datetime(2026, 12, 20, 10, 0)

    with pytest.raises(ValueError, match="timezone-aware"):
        manager.process_trade(timestamp, 21500, 10)


def test_non_finite_price_is_rejected(manager):
    with pytest.raises(ValueError, match="finite"):
        manager.process_trade(
            make_timestamp(20),
            float("nan"),
            10
        )


def test_negative_volume_is_rejected(manager):
    with pytest.raises(ValueError, match="negative"):
        manager.process_trade(
            make_timestamp(20),
            21500,
            -10
        )


def test_reset_clears_session_state(manager):
    manager.process_trade(make_timestamp(20), 21500, 10)
    manager.process_trade(make_timestamp(21), 21600, 15)

    manager.reset()

    result = manager.get_summary()

    assert result["current_session_date"] is None
    assert result["reference_session_date"] is None
    assert result["reference_levels"] is None
    assert result["completed_sessions"] == 0
