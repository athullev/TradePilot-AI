"""
Session calendar.

Two different things are kept strictly apart:

1. ANALYTICAL sessions: conventions used to group quotes for analysis.
   They say nothing about when a broker allows trading.

   - "new_york_rth": New York regular trading hours, 09:30 to 16:00
     America/New_York. A timestamp belongs to RTH date D when its New
     York date is D and its New York time is in [09:30, 16:00).
     Weekends have no RTH session. Exchange holidays and early closes
     are NOT modelled.

   - "analytical_day": an analytical day that rolls at 18:00 New York
     time. Session date D covers [previous weekday 18:00, D 18:00) New
     York time. A timestamp at or after 18:00 belongs to the next day,
     and a Saturday or Sunday date rolls forward to Monday.

2. FUTURES trading day ("cme_equity_index"): for NQ/YM futures only,
   the CME Globex equity-index trading day, which genuinely rolls at
   17:00 Central (18:00 New York). Its date assignment is the same rule
   as the analytical day, and the daily 17:00-18:00 New York halt is
   exposed separately. Holidays are NOT modelled.

Broker CFD trading hours are NOT available through the MetaTrader5
Python API, so this module never presents a CFD trading schedule.

All conversions use zoneinfo("America/New_York"), so daylight saving
transitions are handled by the tz database.
"""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")

RTH_OPEN = time(9, 30)
RTH_CLOSE = time(16, 0)
DAY_ROLL = time(18, 0)
CME_HALT_START = time(17, 0)

SEGMENT_RTH = "new_york_rth"
SEGMENT_ANALYTICAL_DAY = "analytical_day"
SEGMENTS = (SEGMENT_RTH, SEGMENT_ANALYTICAL_DAY)

SESSION_RULE_UTC = "utc"
SESSION_RULE_CME = "cme_equity_index"
SESSION_RULES = (SESSION_RULE_UTC, SESSION_RULE_CME)

SEGMENT_LABELS = {
    SEGMENT_RTH: (
        "New York RTH 09:30-16:00 America/New_York "
        "(analytical reference session, not broker trading hours)"
    ),
    SEGMENT_ANALYTICAL_DAY: (
        "Analytical day rolling at 18:00 America/New_York "
        "(grouping convention, not broker trading hours)"
    ),
}

BROKER_TRADING_HOURS_NOTE = (
    "Broker trading hours are unknown: the MetaTrader5 Python API does "
    "not expose symbol trading sessions. Availability is shown only as "
    "the broker trade mode and the quotes actually observed."
)

HOLIDAY_NOTE = "Exchange holidays and early closes are not modelled."


def _require_aware(timestamp: datetime) -> datetime:
    if not isinstance(timestamp, datetime):
        raise ValueError("Timestamp must be a datetime.")

    if timestamp.tzinfo is None or timestamp.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware.")

    return timestamp


def _require_date(session_date) -> date:
    if not isinstance(session_date, date) or isinstance(session_date, datetime):
        raise ValueError("Session date must be a date.")

    return session_date


def to_new_york(timestamp: datetime) -> datetime:
    return _require_aware(timestamp).astimezone(NEW_YORK)


def _new_york_instant(day: date, clock: time) -> datetime:
    # 09:30, 16:00, 17:00 and 18:00 never fall in a DST gap or overlap
    # (US transitions happen at 02:00), so this is unambiguous.
    return datetime.combine(day, clock, tzinfo=NEW_YORK).astimezone(timezone.utc)


def _next_weekday(day: date) -> date:
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def _previous_weekday(day: date) -> date:
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


# --------------------------------------------------
# NEW YORK RTH (analytical)
# --------------------------------------------------

def rth_session_date(timestamp: datetime):
    """Return the RTH date for a timestamp, or None outside RTH."""

    local = to_new_york(timestamp)

    if local.weekday() >= 5:
        return None

    if RTH_OPEN <= local.time() < RTH_CLOSE:
        return local.date()

    return None


def rth_window(session_date: date):
    """Return the [start, end) UTC window of the RTH session on a date."""

    day = _require_date(session_date)

    if day.weekday() >= 5:
        raise ValueError("There is no RTH session on a weekend.")

    return _new_york_instant(day, RTH_OPEN), _new_york_instant(day, RTH_CLOSE)


# --------------------------------------------------
# ANALYTICAL DAY (18:00 New York roll)
# --------------------------------------------------

def analytical_session_date(timestamp: datetime) -> date:
    local = to_new_york(timestamp)
    day = local.date()

    if local.time() >= DAY_ROLL:
        day += timedelta(days=1)

    return _next_weekday(day)


def analytical_day_window(session_date: date):
    """Return the [start, end) UTC window of an analytical day."""

    day = _require_date(session_date)

    if day.weekday() >= 5:
        raise ValueError("Analytical days are only labelled Monday to Friday.")

    return (
        _new_york_instant(_previous_weekday(day), DAY_ROLL),
        _new_york_instant(day, DAY_ROLL),
    )


# --------------------------------------------------
# GENERIC HELPERS
# --------------------------------------------------

def segment_session_date(segment: str, timestamp: datetime):
    if segment == SEGMENT_RTH:
        return rth_session_date(timestamp)
    if segment == SEGMENT_ANALYTICAL_DAY:
        return analytical_session_date(timestamp)
    raise ValueError(f"Unknown session segment: {segment}.")


def segment_window(segment: str, session_date: date):
    if segment == SEGMENT_RTH:
        return rth_window(session_date)
    if segment == SEGMENT_ANALYTICAL_DAY:
        return analytical_day_window(session_date)
    raise ValueError(f"Unknown session segment: {segment}.")


def period_index(timestamp: datetime, session_start: datetime, period_minutes: int = 30) -> int:
    """
    Index of the fixed-length period containing a timestamp, counted in
    elapsed real time from the session start (stable across DST changes).
    """

    if (
        not isinstance(period_minutes, int)
        or isinstance(period_minutes, bool)
        or period_minutes <= 0
    ):
        raise ValueError("Period length must be a positive whole number of minutes.")

    elapsed = _require_aware(timestamp) - _require_aware(session_start)

    if elapsed < timedelta(0):
        raise ValueError("Timestamp is before the session start.")

    return int(elapsed // timedelta(minutes=period_minutes))


_LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def period_label(index: int) -> str:
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        raise ValueError("Period index must be a non-negative integer.")

    if index < len(_LETTERS):
        return _LETTERS[index]

    return f"P{index}"


# --------------------------------------------------
# SESSION RULES used by the order-flow session manager
# --------------------------------------------------

def session_date_for_rule(rule: str, timestamp: datetime) -> date:
    _require_aware(timestamp)

    if rule == SESSION_RULE_UTC:
        return timestamp.astimezone(timezone.utc).date()

    if rule == SESSION_RULE_CME:
        return analytical_session_date(timestamp)

    raise ValueError(f"Unknown session rule: {rule}.")


def session_rule_timezone_label(rule: str) -> str:
    if rule == SESSION_RULE_UTC:
        return "UTC"
    if rule == SESSION_RULE_CME:
        return "America/New_York (CME trading day, 18:00 roll)"
    raise ValueError(f"Unknown session rule: {rule}.")


def in_cme_daily_halt(timestamp: datetime) -> bool:
    """True during the CME equity-index daily halt, 17:00-18:00 New York."""

    local = to_new_york(timestamp)

    return local.weekday() < 5 and CME_HALT_START <= local.time() < DAY_ROLL
