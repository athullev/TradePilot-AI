"""
Regression tests for B2: one definition of near-VAH / near-VAL shared by
the strategy engine, the strategy integration and the signal scorer.

Value area used below: VAL 21490, VAH 21510, width 20, band 10% = 2.0.
"""

import pytest

from services.strategy_engine import StrategyEngine
from services.strategy_integration import StrategyIntegration
from services.value_area import value_area_proximity
from test_strategy_integration import sample_analysis

VAH, VAL = 21510.0, 21490.0


@pytest.mark.parametrize(
    "price, near_vah, near_val",
    [
        (21508.0, True, False),     # inside, exactly at band edge
        (21507.99, False, False),   # inside, just beyond band
        (21510.0, True, False),     # at VAH
        (21511.5, True, False),     # probe just ABOVE VAH (was the mismatch)
        (21512.0, True, False),     # outside, exactly at band edge
        (21512.01, False, False),   # outside, beyond band
        (21492.0, False, True),
        (21490.0, False, True),
        (21488.0, False, True),     # probe just BELOW VAL
        (21487.99, False, False),
        (21500.0, False, False),    # middle of value area
    ],
)
def test_proximity_boundaries(price, near_vah, near_val):
    result = value_area_proximity(price, VAH, VAL)

    assert (result.near_vah, result.near_val) == (near_vah, near_val)
    assert result.band == pytest.approx(2.0)


def test_flags_are_exclusive_closer_level_wins():
    # Tolerance 0.6 gives a band of 12, so the middle region overlaps.
    result = value_area_proximity(21501.0, VAH, VAL, tolerance=0.6)

    assert result.near_vah is True
    assert result.near_val is False
    assert result.side == "vah"


def test_exact_tie_is_neither():
    result = value_area_proximity(21500.0, VAH, VAL, tolerance=0.6)

    assert result.near_vah is False
    assert result.near_val is False
    assert result.side is None


def test_zero_tolerance_only_touches_count():
    assert value_area_proximity(VAH, VAH, VAL, tolerance=0).near_vah is True
    assert value_area_proximity(VAH + 0.01, VAH, VAL, tolerance=0).near_vah is False


@pytest.mark.parametrize(
    "args",
    [
        (float("nan"), VAH, VAL),
        (21500.0, float("inf"), VAL),
        (21500.0, VAH, None),
        (True, VAH, VAL),
        (21500.0, VAL, VAH),   # VAH below VAL
    ],
)
def test_invalid_inputs_rejected(args):
    with pytest.raises(ValueError):
        value_area_proximity(*args)


def test_negative_tolerance_rejected():
    with pytest.raises(ValueError):
        value_area_proximity(21500.0, VAH, VAL, tolerance=-0.1)


# --------------------------------------------------
# ENGINE AND INTEGRATION AGREE
# --------------------------------------------------

ALL_PRICES = [
    21480.0, 21487.99, 21488.0, 21489.0, 21490.0, 21491.0, 21492.0,
    21492.01, 21500.0, 21507.99, 21508.0, 21509.0, 21510.0, 21511.5,
    21512.0, 21512.01, 21520.0,
]


@pytest.mark.parametrize("price", ALL_PRICES)
def test_engine_and_integration_agree(price):
    expected = value_area_proximity(price, VAH, VAL)

    engine_result = StrategyEngine().evaluate_mean_reversion(
        current_price=price, vah=VAH, val=VAL
    )
    engine_near = engine_result["status"] != "not_eligible"

    analysis = sample_analysis()
    analysis["current_price"] = price
    confirmations = StrategyIntegration().evaluate(
        analysis, persist_alerts=False
    )["confirmations"]

    assert engine_near == (expected.near_vah or expected.near_val)
    assert confirmations["near_vah"] == expected.near_vah
    assert confirmations["near_val"] == expected.near_val

    if engine_near:
        assert engine_result["direction"] == (
            "bearish" if expected.near_vah else "bullish"
        )


def test_probe_above_vah_is_now_eligible_for_engine():
    # Before B2 was fixed the engine said "not near" here while the
    # integration and scorer said "near VAH".
    result = StrategyEngine().evaluate_mean_reversion(
        current_price=21511.5, vah=VAH, val=VAL,
        cvd_divergence=True, absorption_confirmed=True,
    )

    assert result["status"] == "eligible"
    assert result["direction"] == "bearish"


def test_engine_custom_tolerance_still_respected():
    engine = StrategyEngine(value_area_tolerance=0.25)  # band 5

    assert engine.evaluate_mean_reversion(21514.0, VAH, VAL)["status"] != "not_eligible"
    assert engine.evaluate_mean_reversion(21516.0, VAH, VAL)["status"] == "not_eligible"
