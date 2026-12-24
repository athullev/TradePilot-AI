
from datetime import datetime, timezone
from math import isfinite

from services.volume_profile import VolumeProfile


class SessionValueAreaManager:
    """
    Maintains UTC daily Volume Profiles and freezes the most
    recently completed session's VAH and VAL.

    The previous observed trading session becomes the reference
    session when a trade arrives in a newer UTC calendar day.
    """

    def __init__(
        self,
        tick_size: float = 1.0,
        value_area_percentage: float = 70.0
    ):
        self.tick_size = tick_size
        self.value_area_percentage = value_area_percentage

        self.current_session_date = None
        self.reference_session_date = None

        self.current_profile = self._create_profile()
        self.reference_levels = None

        self.completed_sessions = 0

    def _create_profile(self):
        return VolumeProfile(
            tick_size=self.tick_size,
            value_area_percentage=self.value_area_percentage
        )

    @staticmethod
    def _validate_number(value, name, allow_zero=False):
        if (
            not isinstance(value, (int, float))
            or isinstance(value, bool)
            or not isfinite(value)
        ):
            raise ValueError(f"{name} must be a finite number.")

        if allow_zero:
            if value < 0:
                raise ValueError(f"{name} cannot be negative.")
        elif value <= 0:
            raise ValueError(f"{name} must be greater than zero.")

    @staticmethod
    def _normalize_timestamp(timestamp):
        if not isinstance(timestamp, datetime):
            raise ValueError("Timestamp must be a datetime.")

        if timestamp.tzinfo is None:
            raise ValueError("Timestamp must be timezone-aware.")

        return timestamp.astimezone(timezone.utc)

    def validate_trade(
        self,
        timestamp: datetime,
        price: float,
        volume: float
    ) -> None:
        """
        Raise ValueError if process_trade would reject this trade.

        Does not change any state, so callers can check a trade before
        updating other engines.
        """

        timestamp = self._normalize_timestamp(timestamp)

        self._validate_number(price, "Price")
        self._validate_number(volume, "Volume", allow_zero=True)

        if (
            self.current_session_date is not None
            and timestamp.date() < self.current_session_date
        ):
            raise ValueError("Out-of-order session trade received.")

    def process_trade(
        self,
        timestamp: datetime,
        price: float,
        volume: float
    ) -> dict:
        """Add a trade to the appropriate UTC session profile."""

        timestamp = self._normalize_timestamp(timestamp)

        self._validate_number(price, "Price")
        self._validate_number(volume, "Volume", allow_zero=True)

        session_date = timestamp.date()

        if self.current_session_date is None:
            self.current_session_date = session_date

        elif session_date < self.current_session_date:
            raise ValueError("Out-of-order session trade received.")

        elif session_date > self.current_session_date:
            self._complete_current_session()
            self.current_session_date = session_date
            self.current_profile = self._create_profile()

        self.current_profile.add_trade(
            price=float(price),
            volume=float(volume)
        )

        return self.get_summary()

    def _complete_current_session(self):
        """Freeze the completed session's Value Area."""

        if self.current_session_date is None:
            return

        profile = self.current_profile.get_profile()

        if profile["total_volume"] <= 0:
            return

        if profile["vah"] is None or profile["val"] is None:
            return

        self.reference_session_date = self.current_session_date

        self.reference_levels = {
            "poc": profile["poc"],
            "vah": profile["vah"],
            "val": profile["val"],
            "total_volume": profile["total_volume"]
        }

        self.completed_sessions += 1

    def get_reference_levels(self):
        """Return a copy of the frozen reference levels."""

        if self.reference_levels is None:
            return None

        return self.reference_levels.copy()

    def get_current_profile(self):
        """Return the current session's developing profile."""

        return self.current_profile.get_profile()

    def get_summary(self):
        return {
            "current_session_date": (
                self.current_session_date.isoformat()
                if self.current_session_date
                else None
            ),
            "reference_session_date": (
                self.reference_session_date.isoformat()
                if self.reference_session_date
                else None
            ),
            "reference_levels": self.get_reference_levels(),
            "current_profile": self.get_current_profile(),
            "completed_sessions": self.completed_sessions,
            "timezone": "UTC"
        }

    def reset(self):
        self.current_session_date = None
        self.reference_session_date = None
        self.current_profile = self._create_profile()
        self.reference_levels = None
        self.completed_sessions = 0
