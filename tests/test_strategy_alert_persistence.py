
import pytest

from services import market_data_store
from services.strategy_integration import StrategyIntegration


@pytest.fixture
def isolated_alert_database(tmp_path, monkeypatch):
    database_path = tmp_path / "tradepilot_test.db"

    monkeypatch.setattr(
        market_data_store,
        "DATABASE_PATH",
        database_path,
    )

    market_data_store.initialize_database()

    return database_path


def build_eligible_analysis():
    return {
        "symbol": "NQ",
        "market_type": "futures",
        "current_price": 21490.0,
        "timestamp": "2026-12-20T10:00:00+00:00",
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
            "trades_per_second": 5.0,
        },
        "big_order": {
            "is_large_order": True,
            "aggressor_side": "buy",
        },
        "bar_divergence_result": {
            "status": "divergence_detected",
            "divergence": {
                "type": "bullish_divergence",
            },
        },
        "risk_parameters": {
            "side": "long",
            "entry_price": 21490.0,
            "stop_loss": 21480.0,
            "take_profit": 21505.0,
            "risk_percent": 0.5,
            "account_balance": 100000.0,
            "point_value": 1.0,
            "quantity_step": 1.0,
            "min_quantity": 1.0,
        },
    }


def test_strategy_alert_is_persisted_and_deduplicated(
    isolated_alert_database,
):
    integration = StrategyIntegration()
    analysis = build_eligible_analysis()

    first_result = integration.evaluate(analysis)

    risk_validation = first_result["risk_validation"]

    assert risk_validation["approved"] is True
    assert risk_validation["position_sizing"]["status"] == "calculated"
    assert first_result["signal_score"]["eligible"] is True

    first_alerts = first_result.get("alerts", [])

    assert len(first_alerts) == 2
    assert all(alert["status"] == "created" for alert in first_alerts)

    created_strategies = {
        alert["strategy"] for alert in first_alerts
    }

    assert created_strategies == {
        "mean_reversion",
        "momentum_squeeze",
    }

    saved_alerts = market_data_store.get_strategy_alerts()

    assert len(saved_alerts) == 2
    assert all(alert["symbol"] == "NQ" for alert in saved_alerts)
    assert all(alert["direction"] == "bullish" for alert in saved_alerts)

    second_result = integration.evaluate(analysis)

    second_alerts = second_result.get("alerts", [])

    assert len(second_alerts) == 2
    assert all(alert["status"] == "duplicate" for alert in second_alerts)

    saved_alerts_after_duplicate = (
        market_data_store.get_strategy_alerts()
    )

    assert len(saved_alerts_after_duplicate) == 2
