
from datetime import datetime, timezone
from math import floor, isfinite

from schemas.market_data import MarketEvent


class MarketBarBuilder:
    """
    Converts individual trade events into time-based OHLCV bars.

    Cumulative delta:
        Buy volume - Sell volume

    Trades with unknown aggressor side are excluded from delta.
    """

    def __init__(self, timeframe_seconds: int = 60):
        if (
            not isinstance(timeframe_seconds, int)
            or isinstance(timeframe_seconds, bool)
            or timeframe_seconds <= 0
        ):
            raise ValueError("timeframe_seconds must be a positive integer")

        self.timeframe_seconds = timeframe_seconds
        self.current_bar = None

        self.cumulative_delta = 0.0
        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0

    def _get_value(self, value):
        return value.value if hasattr(value, "value") else value

    def _get_bar_start(self, timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None:
            timestamp = timestamp.replace(tzinfo=timezone.utc)
        else:
            timestamp = timestamp.astimezone(timezone.utc)

        epoch = timestamp.timestamp()
        bucket = floor(epoch / self.timeframe_seconds)

        return datetime.fromtimestamp(
            bucket * self.timeframe_seconds,
            tz=timezone.utc
        )

    def validate_trade_order(self, event: MarketEvent) -> None:
        """
        Raise ValueError if the trade would be rejected as out of order.

        Does not change any state, so callers can check a trade before
        updating other engines.
        """
        if self.current_bar is None:
            return

        bar_start = self._get_bar_start(event.timestamp)

        if bar_start < self.current_bar["timestamp"]:
            raise ValueError("Out-of-order trade received")

    def process_trade(self, event: MarketEvent):
        if self._get_value(event.event_type) != "trade":
            raise ValueError("Only trade events can be processed")

        price = event.last_price

        if price is None or not isfinite(price) or price <= 0:
            raise ValueError("Trade must have a valid positive price")

        timestamp = event.timestamp
        bar_start = self._get_bar_start(timestamp)

        completed_bar = None

        if self.current_bar is not None:
            current_start = self.current_bar["timestamp"]

            if bar_start < current_start:
                raise ValueError("Out-of-order trade received")

            if bar_start > current_start:
                completed_bar = self._finalize_current_bar()

        if self.current_bar is None:
            self._start_new_bar(bar_start, price)

        self._update_current_bar(event, price)
        self.processed_trades += 1

        return {
            "status": "success",
            "completed_bar": completed_bar,
            "current_bar": self.get_current_bar()
        }

    def _start_new_bar(self, timestamp: datetime, price: float):
        self.current_bar = {
            "timestamp": timestamp,
            "open": price,
            "high": price,
            "low": price,
            "close": price,
            "volume": 0.0,
            "buy_volume": 0.0,
            "sell_volume": 0.0,
            "unknown_volume": 0.0,
            "cumulative_delta": self.cumulative_delta,
            "trade_count": 0,
            "unknown_trades": 0,
            "unavailable_volume_trades": 0
        }

    def _update_current_bar(self, event: MarketEvent, price: float):
        bar = self.current_bar

        bar["high"] = max(bar["high"], price)
        bar["low"] = min(bar["low"], price)
        bar["close"] = price
        bar["trade_count"] += 1

        if event.volume is None:
            bar["unavailable_volume_trades"] += 1
            self.unavailable_volume_trades += 1
            return

        volume = float(event.volume)

        if not isfinite(volume) or volume < 0:
            raise ValueError("Trade volume must be finite and non-negative")

        bar["volume"] += volume

        aggressor = self._get_value(event.aggressor_side)

        if aggressor == "buy":
            bar["buy_volume"] += volume
            self.cumulative_delta += volume

        elif aggressor == "sell":
            bar["sell_volume"] += volume
            self.cumulative_delta -= volume

        else:
            bar["unknown_volume"] += volume
            bar["unknown_trades"] += 1
            self.unknown_trades += 1

        bar["cumulative_delta"] = self.cumulative_delta

    def _finalize_current_bar(self):
        if self.current_bar is None:
            return None

        completed = self.current_bar.copy()
        completed["delta"] = (
            completed["buy_volume"] - completed["sell_volume"]
        )

        self.current_bar = None

        return completed

    def get_current_bar(self):
        if self.current_bar is None:
            return None

        result = self.current_bar.copy()
        result["delta"] = (
            result["buy_volume"] - result["sell_volume"]
        )
        return result

    def flush(self):
        """Finalize the currently open bar manually."""
        return self._finalize_current_bar()

    def get_summary(self):
        return {
            "timeframe_seconds": self.timeframe_seconds,
            "processed_trades": self.processed_trades,
            "cumulative_delta": self.cumulative_delta,
            "unknown_trades": self.unknown_trades,
            "unavailable_volume_trades": self.unavailable_volume_trades,
            "current_bar": self.get_current_bar()
        }

    def reset(self):
        self.current_bar = None
        self.cumulative_delta = 0.0
        self.processed_trades = 0
        self.unknown_trades = 0
        self.unavailable_volume_trades = 0
