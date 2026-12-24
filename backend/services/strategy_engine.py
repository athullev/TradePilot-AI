
from services.value_area import (
    DEFAULT_VALUE_AREA_TOLERANCE,
    value_area_proximity,
)

from math import isfinite
from typing import Optional


class StrategyEngine:
    """
    TradePilot AI Strategy Engine.

    Evaluates three strategy models:

    1. Mean Reversion:
       Balanced market + value area extreme +
       CVD divergence + absorption confirmation.

    2. Trend Following:
       Imbalanced market + directional breakout +
       CVD alignment + footprint confirmation.

    3. Momentum Squeeze:
       High tape speed + large order activity +
       directional footprint confirmation.

    This engine evaluates setup eligibility.
    It does not execute trades or guarantee signals.
    """

    def __init__(
        self,
        value_area_tolerance: float = DEFAULT_VALUE_AREA_TOLERANCE,
        minimum_tape_speed: float = 2.0
    ):
        if value_area_tolerance < 0:
            raise ValueError(
                "Value area tolerance cannot be negative."
            )

        if minimum_tape_speed <= 0:
            raise ValueError(
                "Minimum tape speed must be positive."
            )

        self.value_area_tolerance = value_area_tolerance
        self.minimum_tape_speed = minimum_tape_speed

    @staticmethod
    def _valid_number(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )

    @staticmethod
    def _result(
        strategy,
        eligible,
        direction,
        reasons,
        status
    ):
        return {
            "strategy": strategy,
            "eligible": eligible,
            "direction": direction,
            "status": status,
            "reasons": reasons
        }

    def evaluate_mean_reversion(
        self,
        current_price: float,
        vah: float,
        val: float,
        cvd_divergence: bool = False,
        absorption_confirmed: bool = False
    ):
        reasons = []

        if not all(
            self._valid_number(value)
            for value in (current_price, vah, val)
        ):
            return self._result(
                "mean_reversion",
                False,
                None,
                ["Invalid or unavailable price data."],
                "insufficient_data"
            )

        if current_price <= 0 or val <= 0 or vah <= val:
            return self._result(
                "mean_reversion",
                False,
                None,
                ["Invalid value area boundaries."],
                "insufficient_data"
            )

        if not isinstance(cvd_divergence, bool):
            return self._result(
                "mean_reversion",
                False,
                None,
                ["CVD divergence confirmation must be boolean."],
                "insufficient_data"
            )

        if not isinstance(absorption_confirmed, bool):
            return self._result(
                "mean_reversion",
                False,
                None,
                ["Absorption confirmation must be boolean."],
                "insufficient_data"
            )

        proximity = value_area_proximity(
            current_price,
            vah,
            val,
            self.value_area_tolerance
        )
        near_vah = proximity.near_vah
        near_val = proximity.near_val

        if not near_vah and not near_val:
            return self._result(
                "mean_reversion",
                False,
                None,
                ["Price is not near a value area extreme."],
                "not_eligible"
            )

        direction = "bearish" if near_vah else "bullish"

        if not cvd_divergence:
            reasons.append("CVD divergence is not confirmed.")

        if not absorption_confirmed:
            reasons.append("Absorption is not confirmed.")

        if reasons:
            return self._result(
                "mean_reversion",
                False,
                direction,
                reasons,
                "awaiting_confirmation"
            )

        return self._result(
            "mean_reversion",
            True,
            direction,
            [
                "Price is near a value area extreme.",
                "CVD divergence confirmed.",
                "Absorption confirmed."
            ],
            "eligible"
        )

    def evaluate_trend_following(
        self,
        current_price: float,
        vah: float,
        val: float,
        cvd_direction: str = "unknown",
        footprint_direction: str = "unknown",
        breakout_accepted: bool = False
    ):
        reasons = []

        if not all(
            self._valid_number(value)
            for value in (current_price, vah, val)
        ):
            return self._result(
                "trend_following",
                False,
                None,
                ["Invalid or unavailable price data."],
                "insufficient_data"
            )

        if current_price <= 0 or val <= 0 or vah <= val:
            return self._result(
                "trend_following",
                False,
                None,
                ["Invalid value area boundaries."],
                "insufficient_data"
            )

        if not isinstance(breakout_accepted, bool):
            return self._result(
                "trend_following",
                False,
                None,
                ["Breakout acceptance must be boolean."],
                "insufficient_data"
            )

        if current_price > vah:
            direction = "bullish"
        elif current_price < val:
            direction = "bearish"
        else:
            return self._result(
                "trend_following",
                False,
                None,
                ["Price remains inside the value area."],
                "not_eligible"
            )

        if cvd_direction not in ("bullish", "bearish", "unknown"):
            return self._result(
                "trend_following",
                False,
                direction,
                ["Invalid CVD direction."],
                "insufficient_data"
            )

        if footprint_direction not in (
            "bullish",
            "bearish",
            "unknown"
        ):
            return self._result(
                "trend_following",
                False,
                direction,
                ["Invalid footprint direction."],
                "insufficient_data"
            )

        if not breakout_accepted:
            reasons.append("Breakout acceptance is not confirmed.")

        if cvd_direction != direction:
            reasons.append("CVD is not aligned with the breakout.")

        if footprint_direction != direction:
            reasons.append(
                "Footprint confirmation is not aligned with the breakout."
            )

        if reasons:
            return self._result(
                "trend_following",
                False,
                direction,
                reasons,
                "awaiting_confirmation"
            )

        return self._result(
            "trend_following",
            True,
            direction,
            [
                "Price has moved outside the value area.",
                "Breakout acceptance confirmed.",
                "CVD aligned with breakout direction.",
                "Footprint aligned with breakout direction."
            ],
            "eligible"
        )

    def evaluate_momentum_squeeze(
        self,
        trades_per_second: float,
        large_order_detected: bool = False,
        footprint_direction: str = "unknown"
    ):
        reasons = []

        if not self._valid_number(trades_per_second):
            return self._result(
                "momentum_squeeze",
                False,
                None,
                ["Tape speed data is unavailable or invalid."],
                "insufficient_data"
            )

        if trades_per_second < 0:
            return self._result(
                "momentum_squeeze",
                False,
                None,
                ["Tape speed cannot be negative."],
                "insufficient_data"
            )

        if not isinstance(large_order_detected, bool):
            return self._result(
                "momentum_squeeze",
                False,
                None,
                ["Large-order confirmation must be boolean."],
                "insufficient_data"
            )

        if footprint_direction not in (
            "bullish",
            "bearish",
            "unknown"
        ):
            return self._result(
                "momentum_squeeze",
                False,
                None,
                ["Invalid footprint direction."],
                "insufficient_data"
            )

        if trades_per_second < self.minimum_tape_speed:
            reasons.append("Tape speed is below the required threshold.")

        if not large_order_detected:
            reasons.append("Large-order activity is not confirmed.")

        if footprint_direction == "unknown":
            reasons.append("Directional footprint confirmation is unavailable.")

        if reasons:
            return self._result(
                "momentum_squeeze",
                False,
                footprint_direction
                if footprint_direction != "unknown"
                else None,
                reasons,
                "awaiting_confirmation"
            )

        return self._result(
            "momentum_squeeze",
            True,
            footprint_direction,
            [
                "Tape speed exceeds the configured threshold.",
                "Large-order activity confirmed.",
                "Directional footprint confirmation available."
            ],
            "eligible"
        )

    def evaluate_all(
        self,
        current_price: float,
        vah: float,
        val: float,
        cvd_divergence: bool = False,
        absorption_confirmed: bool = False,
        cvd_direction: str = "unknown",
        footprint_direction: str = "unknown",
        breakout_accepted: bool = False,
        trades_per_second: float = 0.0,
        large_order_detected: bool = False
    ):
        return {
            "mean_reversion": self.evaluate_mean_reversion(
                current_price=current_price,
                vah=vah,
                val=val,
                cvd_divergence=cvd_divergence,
                absorption_confirmed=absorption_confirmed
            ),
            "trend_following": self.evaluate_trend_following(
                current_price=current_price,
                vah=vah,
                val=val,
                cvd_direction=cvd_direction,
                footprint_direction=footprint_direction,
                breakout_accepted=breakout_accepted
            ),
            "momentum_squeeze": self.evaluate_momentum_squeeze(
                trades_per_second=trades_per_second,
                large_order_detected=large_order_detected,
                footprint_direction=footprint_direction
            )
        }


strategy_engine = StrategyEngine()
