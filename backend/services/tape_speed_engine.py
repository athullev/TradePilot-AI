
from collections import deque
from datetime import datetime, timezone

from schemas.market_data import MarketEvent


class TapeSpeedEngine:
    """
    Measures trade frequency and traded volume over a rolling window.

    Metrics:
    - Trades per second
    - Volume per second
    - Activity acceleration compared with the previous window

    Requires timestamped trade events.
    """

    def __init__(
        self,
        window_seconds: float = 5.0,
        minimum_trades: int = 1
    ):
        if window_seconds <= 0:
            raise ValueError("Window duration must be greater than zero.")

        if minimum_trades < 1:
            raise ValueError("Minimum trades must be at least one.")

        self.window_seconds = float(window_seconds)
        self.minimum_trades = minimum_trades

        self.trades = deque()
        self.previous_window_rate = None

        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def process_trade(self, event: MarketEvent) -> dict:
        """Process one trade event."""

        event_type = self._get_value(event.event_type)
        aggressor = self._get_value(event.aggressor_side)

        if event_type != "trade":
            raise ValueError("Tape speed only accepts trade events.")

        if event.last_price is None or event.last_price <= 0:
            raise ValueError("Trade price must be greater than zero.")

        if event.timestamp.tzinfo is None:
            raise ValueError("Trade timestamp must include a timezone.")

        if event.volume is None:
            self.unavailable_volume_trades += 1
            return self.get_metrics()

        if event.volume < 0:
            raise ValueError("Trade volume cannot be negative.")

        if aggressor == "unknown":
            self.unknown_trades += 1

        elif aggressor not in ("buy", "sell"):
            raise ValueError("Unsupported aggressor side.")

        timestamp = event.timestamp.astimezone(timezone.utc)

        self.trades.append({
            "timestamp": timestamp,
            "volume": float(event.volume),
            "aggressor": aggressor
        })

        self._remove_expired_trades(timestamp)

        return self.get_metrics()

    def _remove_expired_trades(self, current_time: datetime):
        """Remove trades outside the rolling time window."""

        while self.trades:
            age = (
                current_time - self.trades[0]["timestamp"]
            ).total_seconds()

            if age > self.window_seconds:
                self.trades.popleft()
            else:
                break

    def get_metrics(self) -> dict:
        """Calculate current tape speed metrics."""

        if not self.trades:
            return self._empty_result()

        total_trades = len(self.trades)

        total_volume = sum(
            trade["volume"] for trade in self.trades
        )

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

        trade_rate = total_trades / self.window_seconds

        volume_rate = total_volume / self.window_seconds

        acceleration = None

        if self.previous_window_rate is not None:
            acceleration = (
                trade_rate - self.previous_window_rate
            )

        return {
            "status": (
                "analysed"
                if total_trades >= self.minimum_trades
                else "insufficient_data"
            ),
            "trade_count": total_trades,
            "total_volume": total_volume,
            "buy_volume": buy_volume,
            "sell_volume": sell_volume,
            "unknown_volume": total_volume - buy_volume - sell_volume,
            "trades_per_second": trade_rate,
            "volume_per_second": volume_rate,
            "trade_rate_change": acceleration,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            )
        }

    def update_previous_window_rate(self, rate: float):
        """
        Store a comparison rate from an earlier window.

        The caller must provide a rate calculated over an equivalent
        observation interval.
        """

        if rate < 0:
            raise ValueError("Trade rate cannot be negative.")

        self.previous_window_rate = float(rate)

    def reset(self):
        """Clear the rolling trade window and comparison rate."""

        self.trades.clear()
        self.previous_window_rate = None
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def _empty_result(self) -> dict:
        return {
            "status": "insufficient_data",
            "trade_count": 0,
            "total_volume": 0.0,
            "buy_volume": 0.0,
            "sell_volume": 0.0,
            "unknown_volume": 0.0,
            "trades_per_second": 0.0,
            "volume_per_second": 0.0,
            "trade_rate_change": None,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": (
                self.unavailable_volume_trades
            )
        }

    @staticmethod
    def _get_value(value):
        return value.value if hasattr(value, "value") else value
