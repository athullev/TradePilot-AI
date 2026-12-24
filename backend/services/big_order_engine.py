
from collections import deque
from statistics import mean
from math import isfinite

from schemas.market_data import MarketEvent


class BigOrderEngine:
    """
    Detects unusually large trade prints using a rolling average volume.

    A large trade print does not establish the identity or intent
    of the participant behind the trade.
    """

    def __init__(
        self,
        lookback: int = 50,
        volume_multiplier: float = 3.0,
        minimum_average_volume: float = 0.0
    ):
        if not isinstance(lookback, int) or isinstance(lookback, bool):
            raise ValueError("Lookback must be an integer.")

        if lookback < 2:
            raise ValueError("Lookback must be at least 2.")

        if not self._valid_number(volume_multiplier):
            raise ValueError("Volume multiplier must be a valid number.")

        if volume_multiplier <= 0:
            raise ValueError("Volume multiplier must be greater than zero.")

        if not self._valid_number(minimum_average_volume):
            raise ValueError("Minimum average volume must be valid.")

        if minimum_average_volume < 0:
            raise ValueError("Minimum average volume cannot be negative.")

        self.lookback = lookback
        self.volume_multiplier = float(volume_multiplier)
        self.minimum_average_volume = float(minimum_average_volume)

        self.volume_history = deque(maxlen=lookback)

        self.large_buy_count = 0
        self.large_sell_count = 0
        self.large_unknown_count = 0
        self.large_order_volume = 0.0

    def process_trade(self, event: MarketEvent) -> dict:
        """Evaluate a trade against the preceding volume history."""

        event_type = self._get_value(event.event_type)
        aggressor = self._get_value(event.aggressor_side)

        if event_type != "trade":
            raise ValueError("Big Order Engine only accepts trade events.")

        if event.last_price is None or event.last_price <= 0:
            raise ValueError("Trade price must be greater than zero.")

        if event.volume is None:
            return {
                "status": "unavailable",
                "reason": "Trade volume is unavailable.",
                "is_large_order": False,
                "average_volume": self._get_average_volume(),
                "large_order_threshold": None
            }

        if not self._valid_number(event.volume) or event.volume < 0:
            raise ValueError("Trade volume must be a valid non-negative number.")

        if aggressor not in ("buy", "sell", "unknown"):
            raise ValueError("Unsupported aggressor side.")

        average_volume = self._get_average_volume()

        threshold = max(
            average_volume * self.volume_multiplier,
            self.minimum_average_volume * self.volume_multiplier
        )

        is_large_order = (
            len(self.volume_history) >= 2
            and average_volume > 0
            and event.volume >= threshold
        )

        result = {
            "status": "analysed",
            "is_large_order": is_large_order,
            "price": float(event.last_price),
            "volume": float(event.volume),
            "aggressor_side": aggressor,
            "average_volume": average_volume,
            "large_order_threshold": threshold,
            "volume_multiplier": self.volume_multiplier
        }

        if is_large_order:
            self._record_large_order(event.volume, aggressor)

        # Add the current trade only after evaluating it.
        # This prevents the current trade from inflating its own baseline.
        self.volume_history.append(float(event.volume))

        return result

    def _record_large_order(self, volume: float, aggressor: str):
        self.large_order_volume += float(volume)

        if aggressor == "buy":
            self.large_buy_count += 1
        elif aggressor == "sell":
            self.large_sell_count += 1
        else:
            self.large_unknown_count += 1

    def _get_average_volume(self) -> float:
        if not self.volume_history:
            return 0.0

        return mean(self.volume_history)

    def get_summary(self) -> dict:
        return {
            "history_count": len(self.volume_history),
            "average_volume": self._get_average_volume(),
            "large_buy_count": self.large_buy_count,
            "large_sell_count": self.large_sell_count,
            "large_unknown_count": self.large_unknown_count,
            "total_large_order_count": (
                self.large_buy_count
                + self.large_sell_count
                + self.large_unknown_count
            ),
            "large_order_volume": self.large_order_volume
        }

    def reset(self):
        self.volume_history.clear()
        self.large_buy_count = 0
        self.large_sell_count = 0
        self.large_unknown_count = 0
        self.large_order_volume = 0.0

    @staticmethod
    def _valid_number(value) -> bool:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )

    @staticmethod
    def _get_value(value):
        return value.value if hasattr(value, "value") else value
