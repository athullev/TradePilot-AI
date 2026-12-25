
import math
from typing import Optional


class RiskManager:
    """
    Risk calculation and trade validation engine.

    This module does not execute trades.
    All position sizing depends on the supplied instrument point value.
    """

    def __init__(
        self,
        max_risk_percent: float = 1.0,
        minimum_reward_risk: float = 1.5,
    ):
        self._validate_positive(
            max_risk_percent, "max_risk_percent"
        )
        self._validate_positive(
            minimum_reward_risk, "minimum_reward_risk"
        )

        if max_risk_percent > 100:
            raise ValueError("max_risk_percent cannot exceed 100.")

        self.max_risk_percent = float(max_risk_percent)
        self.minimum_reward_risk = float(minimum_reward_risk)

    @staticmethod
    def _validate_positive(value: float, name: str) -> float:
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a finite positive number.")

        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"{name} must be a finite positive number."
            )

        if not math.isfinite(number) or number <= 0:
            raise ValueError(
                f"{name} must be a finite positive number."
            )

        return number

    @staticmethod
    def _validate_non_negative(value: float, name: str) -> float:
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a finite non-negative number.")

        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError(
                f"{name} must be a finite non-negative number."
            )

        if not math.isfinite(number) or number < 0:
            raise ValueError(
                f"{name} must be a finite non-negative number."
            )

        return number

    @staticmethod
    def _validate_side(side: str) -> str:
        if not isinstance(side, str):
            raise ValueError("side must be 'long' or 'short'.")

        normalized = side.strip().lower()

        if normalized not in ("long", "short"):
            raise ValueError("side must be 'long' or 'short'.")

        return normalized

    @staticmethod
    def _validate_trade_prices(
        side: str,
        entry_price: float,
        stop_loss: float,
        take_profit: Optional[float] = None,
    ) -> tuple:
        side = RiskManager._validate_side(side)
        entry = RiskManager._validate_positive(
            entry_price, "entry_price"
        )
        stop = RiskManager._validate_positive(
            stop_loss, "stop_loss"
        )

        if side == "long" and stop >= entry:
            raise ValueError(
                "For a long trade, stop_loss must be below entry_price."
            )

        if side == "short" and stop <= entry:
            raise ValueError(
                "For a short trade, stop_loss must be above entry_price."
            )

        target = None

        if take_profit is not None:
            target = RiskManager._validate_positive(
                take_profit, "take_profit"
            )

            if side == "long" and target <= entry:
                raise ValueError(
                    "For a long trade, take_profit must be above entry_price."
                )

            if side == "short" and target >= entry:
                raise ValueError(
                    "For a short trade, take_profit must be below entry_price."
                )

        return side, entry, stop, target

    def calculate_risk_amount(
        self,
        account_balance: float,
        risk_percent: float = 0.5,
    ) -> dict:
        balance = self._validate_positive(
            account_balance, "account_balance"
        )
        risk = self._validate_positive(
            risk_percent, "risk_percent"
        )

        if risk > self.max_risk_percent:
            raise ValueError(
                f"Risk percentage exceeds the configured maximum "
                f"of {self.max_risk_percent}%."
            )

        risk_amount = balance * (risk / 100.0)

        return {
            "account_balance": balance,
            "risk_percent": risk,
            "risk_amount": round(risk_amount, 8),
            "currency": "account_currency",
        }

    def calculate_position_size(
        self,
        account_balance: float,
        entry_price: float,
        stop_loss: float,
        point_value: float = 1.0,
        risk_percent: float = 0.5,
        quantity_step: float = 1.0,
        min_quantity: float = 0.0,
        max_quantity: Optional[float] = None,
    ) -> dict:
        """
        Calculate position size from monetary risk.

        point_value means account-currency value per one price point
        for one unit of quantity.

        quantity_step controls the broker's permitted quantity increment.
        """

        entry = self._validate_positive(entry_price, "entry_price")
        stop = self._validate_positive(stop_loss, "stop_loss")
        point_value = self._validate_positive(
            point_value, "point_value"
        )
        step = self._validate_positive(
            quantity_step, "quantity_step"
        )
        minimum = self._validate_non_negative(
            min_quantity, "min_quantity"
        )

        maximum = None

        if max_quantity is not None:
            maximum = self._validate_positive(
                max_quantity, "max_quantity"
            )

            if maximum < minimum:
                raise ValueError(
                    "max_quantity cannot be below min_quantity."
                )

        if entry == stop:
            raise ValueError("Entry price and stop-loss cannot be equal.")

        risk_data = self.calculate_risk_amount(
            account_balance, risk_percent
        )

        stop_distance = abs(entry - stop)
        risk_per_unit = stop_distance * point_value

        if risk_per_unit <= 0 or not math.isfinite(risk_per_unit):
            raise ValueError("Calculated risk per unit is invalid.")

        raw_quantity = risk_data["risk_amount"] / risk_per_unit

        if maximum is not None:
            raw_quantity = min(raw_quantity, maximum)

        # Round down to the permitted quantity increment.
        quantity = math.floor(
            (raw_quantity / step) + 1e-12
        ) * step

        quantity = round(quantity, 10)

        if quantity < minimum or quantity <= 0:
            return {
                "status": "position_too_small",
                "message": (
                    "Calculated quantity is below the minimum "
                    "permitted quantity."
                ),
                "quantity": 0.0,
                "risk_amount": risk_data["risk_amount"],
                "stop_distance": stop_distance,
                "risk_per_unit": risk_per_unit,
            }

        estimated_risk = quantity * risk_per_unit
        actual_risk_percent = (
            estimated_risk / risk_data["account_balance"]
        ) * 100.0

        return {
            "status": "calculated",
            "quantity": quantity,
            "raw_quantity": raw_quantity,
            "account_balance": risk_data["account_balance"],
            "requested_risk_percent": risk_data["risk_percent"],
            "risk_amount": risk_data["risk_amount"],
            "estimated_risk": round(estimated_risk, 8),
            "actual_risk_percent": round(
                actual_risk_percent, 8
            ),
            "entry_price": entry,
            "stop_loss": stop,
            "stop_distance": stop_distance,
            "point_value": point_value,
            "risk_per_unit": risk_per_unit,
            "quantity_step": step,
        }

    def calculate_reward_risk(
        self,
        side: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
    ) -> dict:
        side, entry, stop, target = self._validate_trade_prices(
            side, entry_price, stop_loss, take_profit
        )

        risk_distance = abs(entry - stop)
        reward_distance = abs(target - entry)

        ratio = reward_distance / risk_distance

        return {
            "status": "calculated",
            "side": side,
            "risk_distance": round(risk_distance, 8),
            "reward_distance": round(reward_distance, 8),
            "reward_risk_ratio": round(ratio, 8),
            "meets_minimum": ratio >= self.minimum_reward_risk,
            "minimum_reward_risk": self.minimum_reward_risk,
        }

    def validate_trade(
        self,
        side: str,
        entry_price: float,
        stop_loss: float,
        take_profit: float,
        risk_percent: float = 0.5,
    ) -> dict:
        side, entry, stop, target = self._validate_trade_prices(
            side, entry_price, stop_loss, take_profit
        )

        risk = self._validate_positive(
            risk_percent, "risk_percent"
        )

        if risk > self.max_risk_percent:
            return {
                "status": "rejected",
                "valid": False,
                "reason": "Risk percentage exceeds configured maximum.",
            }

        reward_risk = self.calculate_reward_risk(
            side, entry, stop, target
        )

        if not reward_risk["meets_minimum"]:
            return {
                "status": "rejected",
                "valid": False,
                "reason": "Reward-to-risk ratio is below the minimum.",
                "reward_risk": reward_risk,
            }

        return {
            "status": "approved",
            "valid": True,
            "side": side,
            "entry_price": entry,
            "stop_loss": stop,
            "take_profit": target,
            "risk_percent": risk,
            "reward_risk": reward_risk,
        }

    def calculate_r_multiple(
        self,
        side: str,
        entry_price: float,
        stop_loss: float,
        current_price: float,
    ) -> dict:
        side, entry, stop, _ = self._validate_trade_prices(
            side, entry_price, stop_loss
        )

        current = self._validate_positive(
            current_price, "current_price"
        )

        initial_risk = abs(entry - stop)

        if side == "long":
            profit_distance = current - entry
        else:
            profit_distance = entry - current

        r_multiple = profit_distance / initial_risk

        return {
            "status": "calculated",
            "side": side,
            "initial_risk_distance": initial_risk,
            "current_price": current,
            "profit_distance": round(profit_distance, 8),
            "r_multiple": round(r_multiple, 8),
        }

    def calculate_trailing_stop(
        self,
        side: str,
        entry_price: float,
        initial_stop_loss: float,
        target_r: float = 0.5,
    ) -> dict:
        """
        Calculate a stop level that locks the specified R multiple.

        This calculates the price level only. It does not modify
        a broker order or verify that the market has reached that level.
        """

        side, entry, stop, _ = self._validate_trade_prices(
            side, entry_price, initial_stop_loss
        )

        target = self._validate_non_negative(
            target_r, "target_r"
        )

        initial_risk = abs(entry - stop)
        locked_distance = initial_risk * target

        if side == "long":
            new_stop = entry + locked_distance
        else:
            new_stop = entry - locked_distance

        return {
            "status": "calculated",
            "side": side,
            "entry_price": entry,
            "initial_stop_loss": stop,
            "initial_risk_distance": initial_risk,
            "target_r": target,
            "new_stop_loss": round(new_stop, 8),
            "message": (
                f"Calculated stop level locks {target}R "
                "relative to the entry price."
            ),
        }


risk_manager = RiskManager()
