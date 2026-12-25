
from datetime import datetime
from math import isfinite


class BreakoutAcceptanceEngine:
    """
    Evaluates breakout acceptance using completed market bars.

    Bullish acceptance:
        Required consecutive closes above VAH.

    Bearish acceptance:
        Required consecutive closes below VAL.

    This is a rule-based acceptance heuristic, not a
    guarantee that the breakout will continue.
    """

    def __init__(self, required_closes: int = 2):
        if (
            not isinstance(required_closes, int)
            or isinstance(required_closes, bool)
            or required_closes <= 0
        ):
            raise ValueError(
                "required_closes must be a positive integer."
            )

        self.required_closes = required_closes
        self.direction = None
        self.consecutive_closes = 0
        self.processed_bars = 0
        self.accepted = False
        self.last_bar_timestamp = None

    @staticmethod
    def _valid_number(value):
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )

    def process_bar(self, bar: dict, vah: float, val: float):
        if not isinstance(bar, dict):
            raise ValueError("Bar must be a dictionary.")

        close = bar.get("close")
        timestamp = bar.get("timestamp")

        if not self._valid_number(close) or close <= 0:
            raise ValueError("Bar close must be a valid positive number.")

        if (
            not self._valid_number(vah)
            or not self._valid_number(val)
            or val <= 0
            or vah <= val
        ):
            raise ValueError("Invalid value area boundaries.")

        if not isinstance(timestamp, datetime):
            raise ValueError("Bar timestamp must be a datetime.")

        if timestamp.tzinfo is None:
            raise ValueError("Bar timestamp must be timezone-aware.")

        timestamp = timestamp.timestamp()

        if (
            self.last_bar_timestamp is not None
            and timestamp <= self.last_bar_timestamp
        ):
            raise ValueError(
                "Bar timestamp must be later than the previous bar."
            )

        self.last_bar_timestamp = timestamp
        self.processed_bars += 1

        if close > vah:
            new_direction = "bullish"

        elif close < val:
            new_direction = "bearish"

        else:
            self._reset_sequence()

            return self._result(
                status="inside_value_area",
                breakout_accepted=False,
                direction=None,
                message="Price closed inside the value area."
            )

        if new_direction != self.direction:
            self.direction = new_direction
            self.consecutive_closes = 1
        else:
            self.consecutive_closes += 1

        self.accepted = (
            self.consecutive_closes >= self.required_closes
        )

        if self.accepted:
            return self._result(
                status="accepted",
                breakout_accepted=True,
                direction=self.direction,
                message="Breakout acceptance confirmed."
            )

        return self._result(
            status="awaiting_confirmation",
            breakout_accepted=False,
            direction=self.direction,
            message="Waiting for additional consecutive closes."
        )

    def _reset_sequence(self):
        self.direction = None
        self.consecutive_closes = 0
        self.accepted = False

    def _result(
        self,
        status,
        breakout_accepted,
        direction,
        message
    ):
        return {
            "status": status,
            "breakout_accepted": breakout_accepted,
            "direction": direction,
            "consecutive_closes": self.consecutive_closes,
            "required_closes": self.required_closes,
            "message": message
        }

    def get_summary(self):
        return {
            "required_closes": self.required_closes,
            "direction": self.direction,
            "consecutive_closes": self.consecutive_closes,
            "breakout_accepted": self.accepted,
            "processed_bars": self.processed_bars
        }

    def reset(self):
        self.direction = None
        self.consecutive_closes = 0
        self.processed_bars = 0
        self.accepted = False
        self.last_bar_timestamp = None
