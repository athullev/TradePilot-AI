
import pytest

from services.strategy_integration import StrategyIntegration


@pytest.fixture
def integration():
    return StrategyIntegration()


def sample_analysis():
    return {
        "symbol": "NQ",
        "market_type": "futures",
        "current_price": 21500.0,
        "volume_profile": {
            "poc": 21500.0,
            "vah": 21510.0,
            "val": 21490.0,
            "total_volume": 100,
        },
        "session_reference": {
            "reference_levels": {
                "poc": 21500.0,
                "vah": 21510.0,
                "val": 21490.0,
                "total_volume": 500,
            }
        },
        "cvd": {
            "cumulative_delta": 50.0,
            "processed_trades": 10,
        },
        "footprint": {
            "total_delta": 30.0,
            "processed_trades": 10,
        },
        "absorption": {
            "signals": [
                {"type": "buying_absorption"}
            ]
        },
        "tape_speed": {
            "trades_per_second": 5.0
        },
        "big_order": {
            "is_large_order": True,
            "aggressor_side": "buy"
        }
    }


def add_divergence(analysis, direction):
    analysis["bar_divergence_result"] = {
        "status": "divergence_detected",
        "divergence": {
            "type": direction
        }
    }


def add_session_reference(analysis, vah=21510.0, val=21490.0):
    analysis["session_reference"] = {
        "reference_levels": {
            "poc": (vah + val) / 2,
            "vah": vah,
            "val": val,
            "total_volume": 500,
        }
    }


# --------------------------------------------------
# Basic validation tests
# --------------------------------------------------

def test_valid_analysis_is_evaluated(integration):
    result = integration.evaluate(sample_analysis())

    assert result["status"] == "evaluated"
    assert result["symbol"] == "NQ"
    assert "strategies" in result


def test_missing_current_price_returns_insufficient_data(integration):
    analysis = sample_analysis()
    analysis.pop("current_price")

    result = integration.evaluate(analysis)

    assert result["status"] == "insufficient_data"


def test_invalid_value_area_returns_insufficient_data(integration):
    analysis = sample_analysis()
    analysis["volume_profile"]["vah"] = 21480.0

    result = integration.evaluate(analysis)

    assert result["status"] == "insufficient_data"


def test_footprint_uses_total_delta(integration):
    analysis = sample_analysis()

    result = integration.evaluate(analysis)

    assert result["status"] == "evaluated"
    assert result["strategies"]["trend_following"]["status"] in (
        "awaiting_confirmation",
        "eligible",
        "not_eligible",
    )


def test_absorption_is_read_from_signals(integration):
    analysis = sample_analysis()
    analysis["absorption"]["signals"] = [
        {"type": "selling_absorption"}
    ]

    result = integration.evaluate(analysis)

    assert result["status"] == "evaluated"


def test_unknown_aggressor_large_order_is_not_confirmed(integration):
    analysis = sample_analysis()
    analysis["big_order"]["aggressor_side"] = "unknown"

    result = integration.evaluate(analysis)

    assert result["status"] == "evaluated"
    assert result["confirmations"]["large_order_detected"] is False


def test_cvd_divergence_is_not_invented(integration):
    result = integration.evaluate(sample_analysis())

    assert (
        "Only newly completed-bar divergence results are used."
        in result["data_notes"]
    )


def test_breakout_acceptance_is_not_invented(integration):
    analysis = sample_analysis()

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is False

    assert (
        "Breakout acceptance requires engine confirmation "
        "and alignment with the frozen session reference."
        in result["data_notes"]
    )


def test_non_dictionary_input_is_rejected(integration):
    with pytest.raises(ValueError):
        integration.evaluate("invalid input")


def test_nan_price_is_rejected(integration):
    analysis = sample_analysis()
    analysis["current_price"] = float("nan")

    result = integration.evaluate(analysis)

    assert result["status"] == "insufficient_data"


# --------------------------------------------------
# Directional mean-reversion confirmation tests
# --------------------------------------------------

def test_bearish_reversal_confirmed_at_vah(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21510.0

    add_divergence(analysis, "bearish_divergence")

    analysis["absorption"]["signals"] = [
        {"type": "selling_absorption"}
    ]

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["near_vah"] is True
    assert confirmations["bearish_reversal_confirmed"] is True
    assert confirmations["mean_reversion_confirmed"] is True


def test_bullish_reversal_rejected_at_vah(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21510.0

    add_divergence(analysis, "bullish_divergence")

    analysis["absorption"]["signals"] = [
        {"type": "buying_absorption"}
    ]

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["near_vah"] is True
    assert confirmations["bullish_reversal_confirmed"] is False
    assert confirmations["mean_reversion_confirmed"] is False


def test_bullish_reversal_confirmed_at_val(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21490.0

    add_divergence(analysis, "bullish_divergence")

    analysis["absorption"]["signals"] = [
        {"type": "buying_absorption"}
    ]

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["near_val"] is True
    assert confirmations["bullish_reversal_confirmed"] is True
    assert confirmations["mean_reversion_confirmed"] is True


def test_bearish_reversal_rejected_at_val(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21490.0

    add_divergence(analysis, "bearish_divergence")

    analysis["absorption"]["signals"] = [
        {"type": "selling_absorption"}
    ]

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["near_val"] is True
    assert confirmations["bearish_reversal_confirmed"] is False
    assert confirmations["mean_reversion_confirmed"] is False


# --------------------------------------------------
# Breakout acceptance tests
# --------------------------------------------------

def test_bullish_breakout_acceptance_is_confirmed(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21515.0

    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["breakout_accepted"] is True
    assert confirmations["breakout_direction"] == "bullish"
    assert confirmations["price_breakout_direction"] == "bullish"


def test_bearish_breakout_acceptance_is_confirmed(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21485.0

    analysis["cvd"]["cumulative_delta"] = -50.0
    analysis["footprint"]["total_delta"] = -30.0

    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bearish",
    }

    result = integration.evaluate(analysis)
    confirmations = result["confirmations"]

    assert confirmations["breakout_accepted"] is True
    assert confirmations["breakout_direction"] == "bearish"
    assert confirmations["price_breakout_direction"] == "bearish"


def test_wrong_breakout_direction_is_rejected(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21515.0

    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bearish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is False


def test_breakout_inside_frozen_value_area_is_rejected(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21500.0

    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is False
    assert result["confirmations"]["price_breakout_direction"] is None


def test_unaccepted_breakout_is_rejected(integration):
    analysis = sample_analysis()
    analysis["current_price"] = 21515.0

    analysis["breakout_acceptance"] = {
        "breakout_accepted": False,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is False


def test_missing_session_reference_rejects_breakout(integration):
    analysis = sample_analysis()
    analysis.pop("session_reference")

    analysis["current_price"] = 21515.0
    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["session_reference_available"] is False
    assert result["confirmations"]["breakout_accepted"] is False


def test_breakout_uses_session_reference_not_lifetime_profile(integration):
    analysis = sample_analysis()

    analysis["volume_profile"]["vah"] = 21500.0
    analysis["volume_profile"]["val"] = 21480.0

    add_session_reference(analysis, vah=21520.0, val=21490.0)

    analysis["current_price"] = 21515.0
    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is False
    assert result["confirmations"]["price_breakout_direction"] is None


def test_breakout_uses_frozen_session_value_area(integration):
    analysis = sample_analysis()

    analysis["volume_profile"]["vah"] = 21520.0
    analysis["volume_profile"]["val"] = 21490.0

    add_session_reference(analysis, vah=21510.0, val=21490.0)

    analysis["current_price"] = 21515.0
    analysis["breakout_acceptance"] = {
        "breakout_accepted": True,
        "direction": "bullish",
    }

    result = integration.evaluate(analysis)

    assert result["confirmations"]["breakout_accepted"] is True
    assert result["confirmations"]["price_breakout_direction"] == "bullish"
