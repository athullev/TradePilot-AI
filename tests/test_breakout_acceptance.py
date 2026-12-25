
from datetime import datetime, timedelta, timezone

import pytest

from services.breakout_acceptance import BreakoutAcceptanceEngine


VAH = 100.0
VAL = 90.0


def make_bar(close, minute):
    return {
        "timestamp": datetime(
            2026, 12, 20, 10, minute, tzinfo=timezone.utc
        ),
        "close": close
    }


def test_initial_state():
    engine = BreakoutAcceptanceEngine()

    result = engine.get_summary()

    assert result["breakout_accepted"] is False
    assert result["consecutive_closes"] == 0
    assert result["direction"] is None


def test_bullish_breakout_requires_two_closes():
    engine = BreakoutAcceptanceEngine(required_closes=2)

    first = engine.process_bar(make_bar(101, 0), VAH, VAL)

    assert first["breakout_accepted"] is False
    assert first["direction"] == "bullish"
    assert first["consecutive_closes"] == 1

    second = engine.process_bar(make_bar(102, 1), VAH, VAL)

    assert second["breakout_accepted"] is True
    assert second["direction"] == "bullish"
    assert second["status"] == "accepted"


def test_bearish_breakout_requires_two_closes():
    engine = BreakoutAcceptanceEngine(required_closes=2)

    engine.process_bar(make_bar(89, 0), VAH, VAL)

    result = engine.process_bar(make_bar(88, 1), VAH, VAL)

    assert result["breakout_accepted"] is True
    assert result["direction"] == "bearish"


def test_close_inside_value_area_resets_sequence():
    engine = BreakoutAcceptanceEngine(required_closes=2)

    engine.process_bar(make_bar(101, 0), VAH, VAL)

    result = engine.process_bar(make_bar(95, 1), VAH, VAL)

    assert result["breakout_accepted"] is False
    assert result["direction"] is None
    assert result["consecutive_closes"] == 0


def test_opposite_breakout_starts_new_sequence():
    engine = BreakoutAcceptanceEngine(required_closes=2)

    engine.process_bar(make_bar(101, 0), VAH, VAL)

    result = engine.process_bar(make_bar(89, 1), VAH, VAL)

    assert result["breakout_accepted"] is False
    assert result["direction"] == "bearish"
    assert result["consecutive_closes"] == 1


def test_one_close_is_not_accepted():
    engine = BreakoutAcceptanceEngine(required_closes=3)

    result = engine.process_bar(make_bar(101, 0), VAH, VAL)

    assert result["breakout_accepted"] is False
    assert result["consecutive_closes"] == 1


def test_invalid_value_area_is_rejected():
    engine = BreakoutAcceptanceEngine()

    with pytest.raises(ValueError):
        engine.process_bar(make_bar(101, 0), 90, 100)


def test_invalid_close_is_rejected():
    engine = BreakoutAcceptanceEngine()

    with pytest.raises(ValueError):
        engine.process_bar(make_bar(float("nan"), 0), VAH, VAL)


def test_duplicate_timestamp_is_rejected():
    engine = BreakoutAcceptanceEngine()

    bar = make_bar(101, 0)

    engine.process_bar(bar, VAH, VAL)

    with pytest.raises(ValueError):
        engine.process_bar(bar, VAH, VAL)


def test_naive_timestamp_is_rejected():
    engine = BreakoutAcceptanceEngine()

    bar = {
        "timestamp": datetime(2026, 12, 20, 10, 0),
        "close": 101
    }

    with pytest.raises(ValueError):
        engine.process_bar(bar, VAH, VAL)


def test_invalid_required_closes_is_rejected():
    with pytest.raises(ValueError):
        BreakoutAcceptanceEngine(required_closes=0)


def test_reset_clears_engine_state():
    engine = BreakoutAcceptanceEngine()

    engine.process_bar(make_bar(101, 0), VAH, VAL)
    engine.reset()

    result = engine.get_summary()

    assert result["direction"] is None
    assert result["consecutive_closes"] == 0
    assert result["breakout_accepted"] is False
    assert result["processed_bars"] == 0
