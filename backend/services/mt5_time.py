"""
MT5 broker server clock -> UTC.

MetaTrader 5 tick times (``time`` and ``time_msc``) count from 1970-01-01
in the broker *server's* local time, not in UTC. A broker whose server
runs on UTC+2 reports a tick made at 14:57 UTC as 16:57. Reading the value
as UTC therefore places every tick hours in the future.

The server offset cannot be derived safely from the data alone (when the
market is closed the latest tick can be hours old), so it is configured
explicitly:

    TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS=2

The offset is never changed automatically. ``implied_offset_hours`` only
reports what a fresh tick suggests, for error messages and diagnostics.
"""

import math
import os
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional, Tuple


OFFSET_ENV_VAR = "TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS"

MIN_OFFSET_HOURS = -12.0
MAX_OFFSET_HOURS = 14.0

# Real time zones use whole quarter hours (e.g. +5:45).
QUARTER_HOUR_SECONDS = 900

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


class BrokerClockError(ValueError):
    """The broker server clock offset is missing, invalid or wrong."""


class BrokerOffsetNotConfiguredError(BrokerClockError):
    """No valid server UTC offset is configured."""


class BrokerOffsetMismatchError(BrokerClockError):
    """Fresh ticks show a different server offset from the configured one."""


def parse_offset_hours(raw: Optional[str]) -> Optional[float]:
    """
    Parse a configured offset such as "2", "+3", "-5" or "5.75".

    Returns None when unset or blank. Raises ValueError for anything else
    that is not a whole number of quarter hours between -12 and +14.
    """
    if raw is None or not str(raw).strip():
        return None

    text = str(raw).strip()

    try:
        hours = float(text)
    except ValueError:
        raise ValueError(
            f"{OFFSET_ENV_VAR} must be a number of hours such as 2 or 3, "
            f"got {text!r}."
        ) from None

    if not math.isfinite(hours):
        raise ValueError(f"{OFFSET_ENV_VAR} must be a finite number.")

    if not MIN_OFFSET_HOURS <= hours <= MAX_OFFSET_HOURS:
        raise ValueError(
            f"{OFFSET_ENV_VAR} must be between -12 and +14 hours, "
            f"got {text}."
        )

    if not float(hours * 4).is_integer():
        raise ValueError(
            f"{OFFSET_ENV_VAR} must be a whole number of quarter hours "
            f"(e.g. 2, 3, 5.5 or 5.75), got {text}."
        )

    return hours


def offset_from_env(environ: Mapping[str, str] = os.environ) -> Optional[float]:
    """Read and validate the configured offset; None when unset."""
    return parse_offset_hours(environ.get(OFFSET_ENV_VAR))


def offset_seconds(offset_hours: float) -> int:
    return int(round(offset_hours * 3600))


def format_offset(offset_hours: float) -> str:
    """2 -> "UTC+2", -3.5 -> "UTC-3:30", 5.75 -> "UTC+5:45"."""
    total_minutes = int(round(offset_hours * 60))
    sign = "-" if total_minutes < 0 else "+"
    hours, minutes = divmod(abs(total_minutes), 60)
    return f"UTC{sign}{hours}" + (f":{minutes:02d}" if minutes else "")


def server_msc_to_utc(time_msc: int, offset_hours: float) -> datetime:
    """
    Convert MT5 ``time_msc`` (server-local epoch milliseconds) to UTC.

    Integer arithmetic only: no float rounding of milliseconds.
    """
    return (
        _EPOCH
        + timedelta(milliseconds=int(time_msc))
        - timedelta(seconds=offset_seconds(offset_hours))
    )


def implied_offset_hours(
    time_msc: int,
    now: datetime,
) -> Tuple[float, float]:
    """
    The server offset a tick implies *if it was made just now*.

    Returns (offset rounded to the nearest quarter hour, residual seconds).
    The residual is how far the tick is from that whole offset: about
    minus the tick's real age for a fresh tick. For an old tick the result
    is meaningless, so callers must only trust it for ticks known to be
    fresh.
    """
    difference = time_msc / 1000 - now.timestamp()
    quarters = round(difference / QUARTER_HOUR_SECONDS)
    return quarters / 4, difference - quarters * QUARTER_HOUR_SECONDS
