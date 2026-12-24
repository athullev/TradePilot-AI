
from collections import deque

from schemas.market_data import MarketEvent


class AbsorptionEngine:
    """
    Detects potential buying/selling absorption and exhaustion.

    These are rule-based signals derived from observed trades.
    They do not prove hidden liquidity or institutional activity.
    """

    def __init__(
        self,
        window_size: int = 10,
        minimum_volume: float = 1.0,
        absorption_ratio: float = 2.0,
        exhaustion_ratio: float = 0.5,
        price_tolerance: float = 0.0
    ):
        if window_size < 3:
            raise ValueError("Window size must be at least 3.")

        if minimum_volume <= 0:
            raise ValueError("Minimum volume must be greater than zero.")

        if absorption_ratio <= 1:
            raise ValueError("Absorption ratio must be greater than one.")

        if not 0 < exhaustion_ratio < 1:
            raise ValueError("Exhaustion ratio must be between 0 and 1.")

        if price_tolerance < 0:
            raise ValueError("Price tolerance cannot be negative.")

        self.window_size = window_size
        self.minimum_volume = minimum_volume
        self.absorption_ratio = absorption_ratio
        self.exhaustion_ratio = exhaustion_ratio
        self.price_tolerance = price_tolerance

        self.trades = deque(maxlen=window_size)

        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def process_trade(self, event: MarketEvent) -> dict:
        """Process one trade and evaluate order-flow behaviour."""

        event_type = self._get_value(event.event_type)
        aggressor = self._get_value(event.aggressor_side)

        if event_type != "trade":
            raise ValueError("Absorption engine only accepts trade events.")

        if event.last_price is None or event.last_price <= 0:
            raise ValueError("Trade price must be greater than zero.")

        if event.volume is None:
            self.unavailable_volume_trades += 1
            return self.get_analysis()

        if event.volume < 0:
            raise ValueError("Trade volume cannot be negative.")

        if aggressor == "unknown":
            self.unknown_trades += 1
            return self.get_analysis()

        if aggressor not in ("buy", "sell"):
            raise ValueError("Unsupported aggressor side.")

        self.trades.append({
            "price": float(event.last_price),
            "volume": float(event.volume),
            "aggressor": aggressor
        })

        return self.get_analysis()

    def get_analysis(self) -> dict:
        """Evaluate the current rolling trade window."""

        if len(self.trades) < 3:
            return self._empty_result()

        buy_volume = sum(
            trade["volume"]
            for trade in self.trades
            if trade["aggressor"] == "buy"
        )

        sell_volume = sum(
            trade["volume"]
            for trade in self.trades
            if trade["aggressor"] == "sell"
        )

        first_price = self.trades[0]["price"]
        last_price = self.trades[-1]["price"]

        price_change = last_price - first_price

        total_volume = buy_volume + sell_volume

        if total_volume < self.minimum_volume:
            return self._empty_result()

        signals = []

        # Buying absorption:
        # Aggressive sellers dominate, but price does not fall
        # beyond the configured tolerance.
        if (
            sell_volume >= self.minimum_volume
            and sell_volume >= self.absorption_ratio * max(
                buy_volume, 1e-9
            )
            and price_change >= -self.price_tolerance
        ):
            signals.append({
                "type": "buying_absorption",
                "description": (
                    "Aggressive selling is dominant, "
                    "but price has not moved materially lower."
                )
            })

        # Selling absorption:
        # Aggressive buyers dominate, but price does not rise
        # beyond the configured tolerance.
        if (
            buy_volume >= self.minimum_volume
            and buy_volume >= self.absorption_ratio * max(
                sell_volume, 1e-9
            )
            and price_change <= self.price_tolerance
        ):
            signals.append({
                "type": "selling_absorption",
                "description": (
                    "Aggressive buying is dominant, "
                    "but price has not moved materially higher."
                )
            })

        # Exhaustion:
        # Compare the volume in the latest portion of the window
        # with the volume in the earlier portion.
        midpoint = len(self.trades) // 2

        earlier_volume = sum(
            trade["volume"] for trade in list(self.trades)[:midpoint]
        )

        recent_volume = sum(
            trade["volume"] for trade in list(self.trades)[midpoint:]
        )

        if earlier_volume > 0:
            volume_ratio = recent_volume / earlier_volume

            recent_buy = sum(
                trade["volume"]
                for trade in list(self.trades)[midpoint:]
                if trade["aggressor"] == "buy"
            )

            recent_sell = sum(
                trade["volume"]
                for trade in list(self.trades)[midpoint:]
                if trade["aggressor"] == "sell"
            )

            if (
                volume_ratio <= self.exhaustion_ratio
                and recent_buy > recent_sell
            ):
                signals.append({
                    "type": "buying_exhaustion",
                    "description": (
                        "Recent buying activity has weakened "
                        "relative to earlier activity."
                    )
                })

            if (
                volume_ratio <= self.exhaustion_ratio
                and recent_sell > recent_buy
            ):
                signals.append({
                    "type": "selling_exhaustion",
                    "description": (
                        "Recent selling activity has weakened "
                        "relative to earlier activity."
                    )
                })

        return {
            "status": "analysed",
            "trade_count": len(self.trades),
            "buy_volume": buy_volume,
            "sell_volume": sell_volume,
            "total_volume": total_volume,
            "price_change": price_change,
            "signals": signals,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            )
        }

    def _empty_result(self) -> dict:
        return {
            "status": "insufficient_data",
            "trade_count": len(self.trades),
            "buy_volume": 0.0,
            "sell_volume": 0.0,
            "total_volume": 0.0,
            "price_change": 0.0,
            "signals": [],
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            )
        }

    def reset(self):
        """Reset the rolling analysis window."""

        self.trades.clear()
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    @staticmethod
    def _get_value(value):
        return value.value if hasattr(value, "value") else value
