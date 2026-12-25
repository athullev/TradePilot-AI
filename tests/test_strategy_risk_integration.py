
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
        "cvd": {
            "cumulative_delta": 50.0,
            "processed_trades": 10,
        },
        "footprint": {
            "total_delta": 30.0,
            "processed_trades": 10,
        },
        "absorption": {"signals": []},
        "tape_speed": {"trades_per_second": 1.0},
        "big_order": {"is_large_order": False},
    }


def test_risk_validation_not_configured_by_default(integration):
    result = integration.evaluate(sample_analysis())

    assert result["risk_validation"]["status"] == "not_configured"
    assert result["risk_validation"]["approved"] is False


def test_valid_risk_parameters_are_approved(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 0.5,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "approved"
    assert result["risk_validation"]["approved"] is True


def test_low_reward_risk_is_rejected(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21505,
        "risk_percent": 0.5,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "rejected"
    assert result["risk_validation"]["approved"] is False


def test_risk_above_maximum_is_rejected(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 2.0,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "rejected"
    assert result["risk_validation"]["approved"] is False


def test_missing_risk_parameters_are_not_configured(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "not_configured"
    assert "stop_loss" in result["risk_validation"]["missing_fields"]
    assert "take_profit" in result["risk_validation"]["missing_fields"]


def test_invalid_stop_loss_is_rejected(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21510,
        "take_profit": 21530,
        "risk_percent": 0.5,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "rejected"
    assert result["risk_validation"]["approved"] is False


def test_risk_validation_does_not_change_strategy_results(integration):
    analysis = sample_analysis()

    without_risk = integration.evaluate(analysis)

    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 0.5,
    }

    with_risk = integration.evaluate(analysis)

    assert without_risk["strategies"] == with_risk["strategies"]


def test_invalid_risk_parameters_type_is_rejected(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = "invalid"

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "rejected"
    assert result["risk_validation"]["approved"] is False


def test_position_size_is_calculated(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 0.5,
        "account_balance": 10000,
        "point_value": 1,
        "quantity_step": 1,
    }

    result = integration.evaluate(analysis)

    sizing = result["risk_validation"]["position_sizing"]

    assert sizing["status"] == "calculated"
    assert sizing["quantity"] == 5
    assert sizing["estimated_risk"] == 50


def test_position_size_requires_instrument_point_value(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 0.5,
        "account_balance": 10000,
    }

    result = integration.evaluate(analysis)

    sizing = result["risk_validation"]["position_sizing"]

    assert sizing["status"] == "not_configured"
    assert "point_value" in sizing["missing_fields"]


def test_position_size_rejects_invalid_point_value(integration):
    analysis = sample_analysis()
    analysis["risk_parameters"] = {
        "side": "long",
        "entry_price": 21500,
        "stop_loss": 21490,
        "take_profit": 21530,
        "risk_percent": 0.5,
        "account_balance": 10000,
        "point_value": 0,
    }

    result = integration.evaluate(analysis)

    assert result["risk_validation"]["status"] == "rejected"
    assert result["risk_validation"]["approved"] is False
