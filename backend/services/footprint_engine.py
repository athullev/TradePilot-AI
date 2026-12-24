
from collections import defaultdict

from schemas.market_data import MarketEvent


class FootprintEngine:
    """
    Builds a price-level footprint from classified trade events.

    Ask volume: aggressive buyer volume.
    Bid volume: aggressive seller volume.
    Delta: Ask volume - Bid volume.

    Unknown aggressor events are excluded.
    """

    def __init__(
        self,
        tick_size: float = 1.0,
        imbalance_ratio: float = 3.0,
        minimum_volume: float = 1.0
    ):
        if tick_size <= 0:
            raise ValueError("Tick size must be greater than zero.")

        if imbalance_ratio <= 1:
            raise ValueError("Imbalance ratio must be greater than one.")

        if minimum_volume < 0:
            raise ValueError("Minimum volume cannot be negative.")

        self.tick_size = tick_size
        self.imbalance_ratio = imbalance_ratio
        self.minimum_volume = minimum_volume

        self.price_levels = defaultdict(
            lambda: {"bid_volume": 0.0, "ask_volume": 0.0}
        )

        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def _normalize_price(self, price: float) -> float:
        price_level = round(price / self.tick_size) * self.tick_size
        return round(price_level, 8)

    def process_trade(self, event: MarketEvent) -> dict:
        """Add one classified trade to the footprint."""

        event_type = self._get_value(event.event_type)
        aggressor = self._get_value(event.aggressor_side)

        if event_type != "trade":
            raise ValueError("Footprint only accepts trade events.")

        if event.last_price is None or event.last_price <= 0:
            raise ValueError("Trade price must be greater than zero.")

        if event.volume is None:
            self.unavailable_volume_trades += 1
            return self.get_profile()

        if event.volume < 0:
            raise ValueError("Trade volume cannot be negative.")

        if aggressor == "unknown":
            self.unknown_trades += 1
            return self.get_profile()

        price = self._normalize_price(event.last_price)

        if aggressor == "buy":
            self.price_levels[price]["ask_volume"] += event.volume

        elif aggressor == "sell":
            self.price_levels[price]["bid_volume"] += event.volume

        else:
            raise ValueError("Unsupported aggressor side.")

        self.processed_trades += 1

        return self.get_profile()

    def process_trades(self, events: list[MarketEvent]) -> dict:
        """Process multiple trade events."""

        for event in events:
            self.process_trade(event)

        return self.get_profile()

    def get_delta(self, price: float) -> float:
        """Return delta at a specific normalized price level."""

        price_level = self._normalize_price(price)
        level = self.price_levels.get(price_level)

        if level is None:
            return 0.0

        return level["ask_volume"] - level["bid_volume"]

    def get_imbalances(self) -> list[dict]:
        """
        Detect diagonal imbalances.

        Buy imbalance:
        Ask volume at a price compared with bid volume
        one tick below.

        Sell imbalance:
        Bid volume at a price compared with ask volume
        one tick above.
        """

        imbalances = []

        for price in sorted(self.price_levels):
            current = self.price_levels[price]

            lower_price = round(price - self.tick_size, 8)
            upper_price = round(price + self.tick_size, 8)

            lower = self.price_levels.get(
                lower_price,
                {"bid_volume": 0.0, "ask_volume": 0.0}
            )

            upper = self.price_levels.get(
                upper_price,
                {"bid_volume": 0.0, "ask_volume": 0.0}
            )

            ask_volume = current["ask_volume"]
            lower_bid_volume = lower["bid_volume"]

            if (
                ask_volume >= self.minimum_volume
                and ask_volume >= self.imbalance_ratio * max(
                    lower_bid_volume, 1e-9
                )
            ):
                imbalances.append({
                    "price": price,
                    "type": "buy",
                    "volume": ask_volume,
                    "opposing_volume": lower_bid_volume,
                    "ratio": ask_volume / max(lower_bid_volume, 1e-9)
                })

            bid_volume = current["bid_volume"]
            upper_ask_volume = upper["ask_volume"]

            if (
                bid_volume >= self.minimum_volume
                and bid_volume >= self.imbalance_ratio * max(
                    upper_ask_volume, 1e-9
                )
            ):
                imbalances.append({
                    "price": price,
                    "type": "sell",
                    "volume": bid_volume,
                    "opposing_volume": upper_ask_volume,
                    "ratio": bid_volume / max(upper_ask_volume, 1e-9)
                })

        return imbalances

    def get_profile(self) -> dict:
        """Return the complete footprint profile."""

        profile = {}

        for price in sorted(self.price_levels):
            bid = self.price_levels[price]["bid_volume"]
            ask = self.price_levels[price]["ask_volume"]

            profile[price] = {
                "bid_volume": bid,
                "ask_volume": ask,
                "delta": ask - bid,
                "total_volume": ask + bid
            }

        total_bid = sum(
            level["bid_volume"] for level in self.price_levels.values()
        )

        total_ask = sum(
            level["ask_volume"] for level in self.price_levels.values()
        )

        return {
            "price_levels": profile,
            "total_bid_volume": total_bid,
            "total_ask_volume": total_ask,
            "total_delta": total_ask - total_bid,
            "processed_trades": self.processed_trades,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            ),
            "imbalances": self.get_imbalances()
        }

    def reset(self):
        """Clear all footprint data."""

        self.price_levels.clear()
        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    @staticmethod
    def _get_value(value):
        return value.value if hasattr(value, "value") else value
