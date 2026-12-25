
from schemas.market_data import MarketEvent


class CVDEngine:
    """
    Calculates Cumulative Volume Delta from classified trade events.

    Buy volume  = aggressive buyer volume
    Sell volume = aggressive seller volume
    Delta       = buy volume - sell volume

    Events with unknown aggressor side are excluded.
    """

    def __init__(self):
        self.buy_volume = 0.0
        self.sell_volume = 0.0
        self.cumulative_delta = 0.0
        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def process_trade(self, event: MarketEvent) -> dict:
        """Process one market trade event."""

        event_type = self._get_value(event.event_type)
        aggressor = self._get_value(event.aggressor_side)

        if event_type != "trade":
            raise ValueError("CVD only accepts trade events.")

        if event.volume is None:
            self.unavailable_volume_trades += 1
            return self.get_summary()

        if event.volume < 0:
            raise ValueError("Trade volume cannot be negative.")

        if aggressor == "unknown":
            self.unknown_trades += 1
            return self.get_summary()

        if aggressor == "buy":
            self.buy_volume += event.volume

        elif aggressor == "sell":
            self.sell_volume += event.volume

        else:
            raise ValueError("Unsupported aggressor side.")

        self.cumulative_delta = (
            self.buy_volume - self.sell_volume
        )

        self.processed_trades += 1

        return self.get_summary()

    def process_trades(self, events: list[MarketEvent]) -> dict:
        """Process multiple trade events in sequence."""

        for event in events:
            self.process_trade(event)

        return self.get_summary()

    def reset(self):
        """Reset all CVD calculations."""

        self.buy_volume = 0.0
        self.sell_volume = 0.0
        self.cumulative_delta = 0.0
        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def get_summary(self) -> dict:
        """Return the current CVD statistics."""

        return {
            "buy_volume": self.buy_volume,
            "sell_volume": self.sell_volume,
            "cumulative_delta": self.cumulative_delta,
            "processed_trades": self.processed_trades,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            )
        }

    @staticmethod
    def _get_value(value):
        """Support both enum and string values."""

        return value.value if hasattr(value, "value") else value
