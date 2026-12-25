
from collections import deque
from math import isfinite


class CVDivergenceEngine:
    """
    Detects bullish and bearish CVD divergence using
    confirmed price swing highs and lows.

    Bullish:
        Price makes a lower low.
        CVD makes a higher low.

    Bearish:
        Price makes a higher high.
        CVD makes a lower high.

    Divergence is confirmed only after the right-side
    swing confirmation bars have arrived.
    """

    def __init__(
        self,
        left_bars: int = 3,
        right_bars: int = 3,
        minimum_swing_difference: float = 0.0
    ):
        if (
            not isinstance(left_bars, int)
            or isinstance(left_bars, bool)
            or left_bars < 1
        ):
            raise ValueError("left_bars must be an integer >= 1.")

        if (
            not isinstance(right_bars, int)
            or isinstance(right_bars, bool)
            or right_bars < 1
        ):
            raise ValueError("right_bars must be an integer >= 1.")

        if (
            not isinstance(minimum_swing_difference, (int, float))
            or isinstance(minimum_swing_difference, bool)
            or not isfinite(minimum_swing_difference)
            or minimum_swing_difference < 0
        ):
            raise ValueError(
                "minimum_swing_difference must be a finite non-negative number."
            )

        self.left_bars = left_bars
        self.right_bars = right_bars
        self.minimum_swing_difference = float(
            minimum_swing_difference
        )

        self.window = deque(
            maxlen=left_bars + right_bars + 1
        )

        self.price_lows = []
        self.price_highs = []

        self.processed_bars = 0
        self.last_signal = None

    @staticmethod
    def _valid_number(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )

    def process(self, price, cumulative_delta):
        """
        Process one price observation and its corresponding
        cumulative delta.

        Returns newly confirmed divergence information.
        """

        if not self._valid_number(price) or price <= 0:
            raise ValueError("Price must be a finite positive number.")

        if not self._valid_number(cumulative_delta):
            raise ValueError(
                "Cumulative delta must be a finite number."
            )

        self.window.append({
            "price": float(price),
            "cumulative_delta": float(cumulative_delta),
            "bar_index": self.processed_bars
        })

        self.processed_bars += 1

        result = {
            "status": "waiting_for_swing",
            "divergence": None,
            "price": float(price),
            "cumulative_delta": float(cumulative_delta),
            "processed_bars": self.processed_bars
        }

        if len(self.window) < self.window.maxlen:
            return result

        values = list(self.window)

        center = values[self.left_bars]

        left = values[:self.left_bars]
        right = values[self.left_bars + 1:]

        is_swing_low = all(
            center["price"] < item["price"]
            for item in left + right
        )

        is_swing_high = all(
            center["price"] > item["price"]
            for item in left + right
        )

        if is_swing_low:
            self.price_lows.append(center)

            if len(self.price_lows) >= 2:
                previous = self.price_lows[-2]
                current = self.price_lows[-1]

                price_difference = (
                    previous["price"] - current["price"]
                )

                delta_difference = (
                    current["cumulative_delta"]
                    - previous["cumulative_delta"]
                )

                if (
                    price_difference > self.minimum_swing_difference
                    and delta_difference > 0
                ):
                    signal = {
                        "type": "bullish_divergence",
                        "previous_price": previous["price"],
                        "current_price": current["price"],
                        "previous_cvd": previous["cumulative_delta"],
                        "current_cvd": current["cumulative_delta"],
                        "previous_bar": previous["bar_index"],
                        "current_bar": current["bar_index"]
                    }

                    self.last_signal = signal

                    result.update({
                        "status": "divergence_detected",
                        "divergence": signal
                    })

        if is_swing_high:
            self.price_highs.append(center)

            if len(self.price_highs) >= 2:
                previous = self.price_highs[-2]
                current = self.price_highs[-1]

                price_difference = (
                    current["price"] - previous["price"]
                )

                delta_difference = (
                    previous["cumulative_delta"]
                    - current["cumulative_delta"]
                )

                if (
                    price_difference > self.minimum_swing_difference
                    and delta_difference > 0
                ):
                    signal = {
                        "type": "bearish_divergence",
                        "previous_price": previous["price"],
                        "current_price": current["price"],
                        "previous_cvd": previous["cumulative_delta"],
                        "current_cvd": current["cumulative_delta"],
                        "previous_bar": previous["bar_index"],
                        "current_bar": current["bar_index"]
                    }

                    self.last_signal = signal

                    result.update({
                        "status": "divergence_detected",
                        "divergence": signal
                    })

        return result

    def get_summary(self):
        return {
            "processed_bars": self.processed_bars,
            "confirmed_price_lows": len(self.price_lows),
            "confirmed_price_highs": len(self.price_highs),
            "last_signal": self.last_signal
        }

    def reset(self):
        self.window.clear()
        self.price_lows.clear()
        self.price_highs.clear()

        self.processed_bars = 0
        self.last_signal = None


cvd_divergence_engine = CVDivergenceEngine()
