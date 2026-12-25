
from collections import defaultdict
from typing import Optional


class VolumeProfile:
    """
    Calculates Volume at Price (VAP), Point of Control (POC),
    Value Area High (VAH), and Value Area Low (VAL).
    """

    def __init__(
        self,
        tick_size: float = 1.0,
        value_area_percentage: float = 70.0
    ):
        if tick_size <= 0:
            raise ValueError("Tick size must be greater than zero.")

        if not 0 < value_area_percentage <= 100:
            raise ValueError(
                "Value area percentage must be between 0 and 100."
            )

        self.tick_size = tick_size
        self.value_area_percentage = value_area_percentage
        self.volume_at_price = defaultdict(float)

    def add_trade(self, price: float, volume: float):
        """Add trade volume to its corresponding price level."""

        if price <= 0:
            raise ValueError("Price must be greater than zero.")

        if volume < 0:
            raise ValueError("Volume cannot be negative.")

        price_level = round(price / self.tick_size) * self.tick_size
        price_level = round(price_level, 8)

        self.volume_at_price[price_level] += volume

    def add_trades(self, trades: list[dict]):
        """Add multiple trades."""

        for trade in trades:
            self.add_trade(
                price=trade["price"],
                volume=trade["volume"]
            )

    def get_total_volume(self) -> float:
        return sum(self.volume_at_price.values())

    def get_poc(self) -> Optional[float]:
        """Return the price level with the highest traded volume."""

        if not self.volume_at_price:
            return None

        return max(
            self.volume_at_price,
            key=self.volume_at_price.get
        )

    def get_value_area(self) -> dict:
        """
        Calculate the value area by expanding from POC.

        At each step, add the adjacent price level with greater
        volume until the target percentage of total volume is reached.
        """

        if not self.volume_at_price:
            return {
                "vah": None,
                "val": None,
                "volume": 0.0,
                "target_volume": 0.0
            }

        prices = sorted(self.volume_at_price.keys())
        poc = self.get_poc()

        poc_index = prices.index(poc)
        total_volume = self.get_total_volume()

        target_volume = (
            total_volume * self.value_area_percentage / 100
        )

        included_volume = self.volume_at_price[poc]
        low_index = poc_index
        high_index = poc_index

        while included_volume < target_volume:
            next_low = low_index - 1
            next_high = high_index + 1

            low_volume = (
                self.volume_at_price[prices[next_low]]
                if next_low >= 0
                else -1
            )

            high_volume = (
                self.volume_at_price[prices[next_high]]
                if next_high < len(prices)
                else -1
            )

            if low_volume == -1 and high_volume == -1:
                break

            if high_volume > low_volume:
                high_index = next_high
                included_volume += high_volume

            elif low_volume > high_volume:
                low_index = next_low
                included_volume += low_volume

            else:
                if low_volume == -1:
                    break

                low_index = next_low
                high_index = next_high
                included_volume += low_volume + high_volume

        return {
            "vah": prices[high_index],
            "val": prices[low_index],
            "volume": included_volume,
            "target_volume": target_volume
        }

    def get_profile(self) -> dict:
        """Return the complete volume profile."""

        if not self.volume_at_price:
            return {
                "total_volume": 0.0,
                "poc": None,
                "vah": None,
                "val": None,
                "volume_at_price": {}
            }

        value_area = self.get_value_area()

        return {
            "total_volume": self.get_total_volume(),
            "poc": self.get_poc(),
            "vah": value_area["vah"],
            "val": value_area["val"],
            "volume_at_price": dict(sorted(
                self.volume_at_price.items()
            ))
        }
