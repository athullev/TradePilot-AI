
import pytest

from services.risk_manager import RiskManager


@pytest.fixture
def manager():
    return RiskManager(
        max_risk_percent=1.0,
        minimum_reward_risk=1.5,
    )


def test_calculate_risk_amount(manager):
    result = manager.calculate_risk_amount(
        account_balance=10000,
        risk_percent=0.5,
    )

    assert result["risk_amount"] == 50.0
    assert result["risk_percent"] == 0.5


def test_reject_risk_above_maximum(manager):
    with pytest.raises(ValueError):
        manager.calculate_risk_amount(
            account_balance=10000,
            risk_percent=1.5,
        )


def test_calculate_long_position_size(manager):
    result = manager.calculate_position_size(
        account_balance=10000,
        entry_price=100,
        stop_loss=98,
        point_value=1,
        risk_percent=0.5,
        quantity_step=1,
    )

    assert result["status"] == "calculated"
    assert result["quantity"] == 25
    assert result["estimated_risk"] == 50


def test_calculate_short_position_size(manager):
    result = manager.calculate_position_size(
        account_balance=10000,
        entry_price=100,
        stop_loss=102,
        point_value=1,
        risk_percent=0.5,
        quantity_step=1,
    )

    assert result["quantity"] == 25
    assert result["estimated_risk"] == 50


def test_position_size_rounds_down_to_quantity_step(manager):
    result = manager.calculate_position_size(
        account_balance=10000,
        entry_price=100,
        stop_loss=97,
        point_value=1,
        risk_percent=0.5,
        quantity_step=0.1,
    )

    assert result["quantity"] == 16.6
    assert result["estimated_risk"] <= 50


def test_position_size_respects_maximum_quantity(manager):
    result = manager.calculate_position_size(
        account_balance=10000,
        entry_price=100,
        stop_loss=98,
        point_value=1,
        risk_percent=0.5,
        quantity_step=1,
        max_quantity=10,
    )

    assert result["quantity"] == 10
    assert result["estimated_risk"] == 20


def test_position_too_small(manager):
    result = manager.calculate_position_size(
        account_balance=10,
        entry_price=100,
        stop_loss=99,
        point_value=10,
        risk_percent=0.5,
        quantity_step=1,
        min_quantity=1,
    )

    assert result["status"] == "position_too_small"
    assert result["quantity"] == 0


def test_invalid_position_size_inputs(manager):
    with pytest.raises(ValueError):
        manager.calculate_position_size(
            account_balance=10000,
            entry_price=100,
            stop_loss=100,
        )

    with pytest.raises(ValueError):
        manager.calculate_position_size(
            account_balance=10000,
            entry_price=100,
            stop_loss=98,
            point_value=0,
        )


def test_calculate_long_reward_risk(manager):
    result = manager.calculate_reward_risk(
        side="long",
        entry_price=100,
        stop_loss=98,
        take_profit=106,
    )

    assert result["reward_risk_ratio"] == 3.0
    assert result["meets_minimum"] is True


def test_calculate_short_reward_risk(manager):
    result = manager.calculate_reward_risk(
        side="short",
        entry_price=100,
        stop_loss=102,
        take_profit=94,
    )

    assert result["reward_risk_ratio"] == 3.0
    assert result["meets_minimum"] is True


def test_reject_low_reward_risk(manager):
    result = manager.validate_trade(
        side="long",
        entry_price=100,
        stop_loss=98,
        take_profit=102,
        risk_percent=0.5,
    )

    assert result["status"] == "rejected"
    assert result["valid"] is False


def test_approve_valid_trade(manager):
    result = manager.validate_trade(
        side="long",
        entry_price=100,
        stop_loss=98,
        take_profit=106,
        risk_percent=0.5,
    )

    assert result["status"] == "approved"
    assert result["valid"] is True


def test_reject_trade_above_maximum_risk(manager):
    result = manager.validate_trade(
        side="long",
        entry_price=100,
        stop_loss=98,
        take_profit=106,
        risk_percent=1.5,
    )

    assert result["status"] == "rejected"
    assert result["valid"] is False


def test_calculate_long_r_multiple(manager):
    result = manager.calculate_r_multiple(
        side="long",
        entry_price=100,
        stop_loss=98,
        current_price=106,
    )

    assert result["r_multiple"] == 3.0


def test_calculate_short_r_multiple(manager):
    result = manager.calculate_r_multiple(
        side="short",
        entry_price=100,
        stop_loss=102,
        current_price=94,
    )

    assert result["r_multiple"] == 3.0


def test_calculate_long_half_r_trailing_stop(manager):
    result = manager.calculate_trailing_stop(
        side="long",
        entry_price=100,
        initial_stop_loss=98,
        target_r=0.5,
    )

    assert result["new_stop_loss"] == 101.0


def test_calculate_short_half_r_trailing_stop(manager):
    result = manager.calculate_trailing_stop(
        side="short",
        entry_price=100,
        initial_stop_loss=102,
        target_r=0.5,
    )

    assert result["new_stop_loss"] == 99.0


def test_calculate_break_even_stop(manager):
    result = manager.calculate_trailing_stop(
        side="long",
        entry_price=100,
        initial_stop_loss=98,
        target_r=0,
    )

    assert result["new_stop_loss"] == 100.0


def test_invalid_trade_direction(manager):
    with pytest.raises(ValueError):
        manager.validate_trade(
            side="long",
            entry_price=100,
            stop_loss=102,
            take_profit=106,
        )


def test_invalid_side(manager):
    with pytest.raises(ValueError):
        manager.calculate_r_multiple(
            side="buy",
            entry_price=100,
            stop_loss=98,
            current_price=105,
        )
