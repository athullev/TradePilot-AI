
import pytest

from services.strategy_engine import StrategyEngine


@pytest.fixture
def engine():
    return StrategyEngine()


# MEAN REVERSION TESTS

def test_mean_reversion_bullish_setup(engine):
    result = engine.evaluate_mean_reversion(
        current_price=100,
        vah=110,
        val=100,
        cvd_divergence=True,
        absorption_confirmed=True
    )

    assert result["eligible"] is True
    assert result["direction"] == "bullish"


def test_mean_reversion_bearish_setup(engine):
    result = engine.evaluate_mean_reversion(
        current_price=110,
        vah=110,
        val=100,
        cvd_divergence=True,
        absorption_confirmed=True
    )

    assert result["eligible"] is True
    assert result["direction"] == "bearish"


def test_mean_reversion_rejects_missing_confirmation(engine):
    result = engine.evaluate_mean_reversion(
        current_price=100,
        vah=110,
        val=100,
        cvd_divergence=False,
        absorption_confirmed=True
    )

    assert result["eligible"] is False
    assert result["status"] == "awaiting_confirmation"


def test_mean_reversion_rejects_price_inside_range(engine):
    result = engine.evaluate_mean_reversion(
        current_price=105,
        vah=110,
        val=100,
        cvd_divergence=True,
        absorption_confirmed=True
    )

    assert result["eligible"] is False


# TREND FOLLOWING TESTS

def test_trend_following_bullish_setup(engine):
    result = engine.evaluate_trend_following(
        current_price=112,
        vah=110,
        val=100,
        cvd_direction="bullish",
        footprint_direction="bullish",
        breakout_accepted=True
    )

    assert result["eligible"] is True
    assert result["direction"] == "bullish"


def test_trend_following_bearish_setup(engine):
    result = engine.evaluate_trend_following(
        current_price=98,
        vah=110,
        val=100,
        cvd_direction="bearish",
        footprint_direction="bearish",
        breakout_accepted=True
    )

    assert result["eligible"] is True
    assert result["direction"] == "bearish"


def test_trend_following_rejects_unconfirmed_breakout(engine):
    result = engine.evaluate_trend_following(
        current_price=112,
        vah=110,
        val=100,
        cvd_direction="bullish",
        footprint_direction="bullish",
        breakout_accepted=False
    )

    assert result["eligible"] is False


def test_trend_following_rejects_price_inside_value_area(engine):
    result = engine.evaluate_trend_following(
        current_price=105,
        vah=110,
        val=100,
        cvd_direction="bullish",
        footprint_direction="bullish",
        breakout_accepted=True
    )

    assert result["eligible"] is False


# MOMENTUM SQUEEZE TESTS

def test_momentum_squeeze_bullish_setup(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=5,
        large_order_detected=True,
        footprint_direction="bullish"
    )

    assert result["eligible"] is True
    assert result["direction"] == "bullish"


def test_momentum_squeeze_bearish_setup(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=5,
        large_order_detected=True,
        footprint_direction="bearish"
    )

    assert result["eligible"] is True
    assert result["direction"] == "bearish"


def test_momentum_squeeze_rejects_low_tape_speed(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=1,
        large_order_detected=True,
        footprint_direction="bullish"
    )

    assert result["eligible"] is False


def test_momentum_squeeze_rejects_missing_large_order(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=5,
        large_order_detected=False,
        footprint_direction="bullish"
    )

    assert result["eligible"] is False


def test_momentum_squeeze_rejects_unknown_direction(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=5,
        large_order_detected=True,
        footprint_direction="unknown"
    )

    assert result["eligible"] is False


# VALIDATION TESTS

def test_invalid_value_area_is_rejected(engine):
    result = engine.evaluate_mean_reversion(
        current_price=100,
        vah=90,
        val=100,
        cvd_divergence=True,
        absorption_confirmed=True
    )

    assert result["eligible"] is False
    assert result["status"] == "insufficient_data"


def test_negative_tape_speed_is_rejected(engine):
    result = engine.evaluate_momentum_squeeze(
        trades_per_second=-1,
        large_order_detected=True,
        footprint_direction="bullish"
    )

    assert result["eligible"] is False
    assert result["status"] == "insufficient_data"
