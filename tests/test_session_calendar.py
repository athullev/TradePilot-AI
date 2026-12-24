"""
Session calendar tests.

US daylight saving in 2026 starts Sunday 8 March and ends Sunday
1 November. New York is UTC-5 in winter (EST) and UTC-4 in summer (EDT).
"""

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from services import session_calendar as sc
from services.session_value_area_manager import SessionValueAreaManager

NY = ZoneInfo("America/New_York")


def utc(*args):
    return datetime(*args, tzinfo=timezone.utc)


def ny(*args):
    return datetime(*args, tzinfo=NY)


# --------------------------------------------------
# RTH (analytical) DATE ASSIGNMENT
# --------------------------------------------------

@pytest.mark.parametrize(
    "timestamp, expected",
    [
        (ny(2026, 3, 4, 9, 29, 59), None),               # one second before open
        (ny(2026, 3, 4, 9, 30, 0), date(2026, 3, 4)),     # open is inclusive
        (ny(2026, 3, 4, 15, 59, 59, 999999), date(2026, 3, 4)),
        (ny(2026, 3, 4, 16, 0, 0), None),                 # close is exclusive
        (ny(2026, 3, 7, 12, 0), None),                    # Saturday
        (ny(2026, 3, 8, 12, 0), None),                    # Sunday
        (ny(2026, 3, 4, 0, 0), None),                     # New York midnight
    ],
)
def test_rth_session_date_boundaries(timestamp, expected):
    assert sc.rth_session_date(timestamp) == expected


def test_rth_window_winter_and_summer_in_utc():
    # Friday before DST start: EST, open 14:30 UTC
    assert sc.rth_window(date(2026, 3, 6)) == (utc(2026, 3, 6, 14, 30), utc(2026, 3, 6, 21, 0))
    # Monday after DST start: EDT, open 13:30 UTC
    assert sc.rth_window(date(2026, 3, 9)) == (utc(2026, 3, 9, 13, 30), utc(2026, 3, 9, 20, 0))
    # Friday before DST end: EDT
    assert sc.rth_window(date(2026, 10, 30)) == (utc(2026, 10, 30, 13, 30), utc(2026, 10, 30, 20, 0))
    # Monday after DST end: EST
    assert sc.rth_window(date(2026, 11, 2)) == (utc(2026, 11, 2, 14, 30), utc(2026, 11, 2, 21, 0))


def test_same_utc_clock_time_is_rth_only_in_summer():
    # 13:45 UTC is 08:45 EST (before open) but 09:45 EDT (inside RTH).
    assert sc.rth_session_date(utc(2026, 3, 6, 13, 45)) is None
    assert sc.rth_session_date(utc(2026, 3, 9, 13, 45)) == date(2026, 3, 9)


def test_rth_window_rejects_weekend():
    with pytest.raises(ValueError):
        sc.rth_window(date(2026, 3, 7))


# --------------------------------------------------
# ANALYTICAL DAY (18:00 New York roll)
# --------------------------------------------------

@pytest.mark.parametrize(
    "timestamp, expected",
    [
        (ny(2026, 3, 2, 17, 59, 59), date(2026, 3, 2)),   # Mon before roll
        (ny(2026, 3, 2, 18, 0, 0), date(2026, 3, 3)),     # Mon at roll -> Tue
        (ny(2026, 3, 3, 0, 0, 0), date(2026, 3, 3)),      # NY midnight stays Tue
        (ny(2026, 3, 6, 17, 59), date(2026, 3, 6)),       # Fri before roll
        (ny(2026, 3, 6, 18, 0), date(2026, 3, 9)),        # Fri at roll -> Mon
        (ny(2026, 3, 7, 12, 0), date(2026, 3, 9)),        # Sat -> Mon
        (ny(2026, 3, 8, 19, 0), date(2026, 3, 9)),        # Sun evening -> Mon
    ],
)
def test_analytical_session_date_boundaries(timestamp, expected):
    assert sc.analytical_session_date(timestamp) == expected


def test_utc_midnight_does_not_change_analytical_date():
    # 23:59:59 UTC and 00:00 UTC Tuesday are both Monday evening in New York,
    # after the 18:00 roll, so both belong to Tuesday's analytical day.
    before = utc(2026, 3, 2, 23, 59, 59)
    after = utc(2026, 3, 3, 0, 0, 0)

    assert sc.analytical_session_date(before) == date(2026, 3, 3)
    assert sc.analytical_session_date(after) == date(2026, 3, 3)


def test_roll_instant_in_utc_follows_dst():
    # Winter: 18:00 EST = 23:00 UTC
    assert sc.analytical_session_date(utc(2026, 3, 5, 22, 59, 59)) == date(2026, 3, 5)
    assert sc.analytical_session_date(utc(2026, 3, 5, 23, 0)) == date(2026, 3, 6)
    # Summer: 18:00 EDT = 22:00 UTC
    assert sc.analytical_session_date(utc(2026, 3, 10, 21, 59, 59)) == date(2026, 3, 10)
    assert sc.analytical_session_date(utc(2026, 3, 10, 22, 0)) == date(2026, 3, 11)


def test_analytical_window_across_dst_start_weekend():
    start, end = sc.analytical_day_window(date(2026, 3, 9))

    assert start == utc(2026, 3, 6, 23, 0)   # Fri 18:00 EST
    assert end == utc(2026, 3, 9, 22, 0)     # Mon 18:00 EDT
    assert end - start == timedelta(hours=71)


def test_analytical_window_across_dst_end_weekend():
    start, end = sc.analytical_day_window(date(2026, 11, 2))

    assert start == utc(2026, 10, 30, 22, 0)  # Fri 18:00 EDT
    assert end == utc(2026, 11, 2, 23, 0)     # Mon 18:00 EST
    assert end - start == timedelta(hours=73)


def test_analytical_window_ordinary_weekday():
    start, end = sc.analytical_day_window(date(2026, 3, 4))

    assert start == utc(2026, 3, 3, 23, 0)
    assert end == utc(2026, 3, 4, 23, 0)


def test_window_and_assignment_agree_at_every_edge():
    for day in [date(2026, 3, 9), date(2026, 11, 2), date(2026, 6, 17), date(2026, 3, 4)]:
        start, end = sc.analytical_day_window(day)
        assert sc.analytical_session_date(start) == day
        assert sc.analytical_session_date(end - timedelta(microseconds=1)) == day
        assert sc.analytical_session_date(end) != day

        if day.weekday() < 5:
            rth_start, rth_end = sc.rth_window(day)
            assert sc.rth_session_date(rth_start) == day
            assert sc.rth_session_date(rth_end - timedelta(microseconds=1)) == day
            assert sc.rth_session_date(rth_end) is None
            # RTH lies inside the analytical day of the same date.
            assert start < rth_start < rth_end < end


def test_analytical_window_rejects_weekend_dates():
    with pytest.raises(ValueError):
        sc.analytical_day_window(date(2026, 3, 8))


# --------------------------------------------------
# PERIODS
# --------------------------------------------------

def test_periods_count_elapsed_time_across_dst():
    start, _ = sc.analytical_day_window(date(2026, 3, 9))

    # The 02:00 local jump does not shift period numbers.
    assert sc.period_index(start, start) == 0
    assert sc.period_index(start + timedelta(minutes=29, seconds=59), start) == 0
    assert sc.period_index(start + timedelta(minutes=30), start) == 1
    assert sc.period_index(start + timedelta(hours=71) - timedelta(seconds=1), start) == 141


def test_period_before_start_is_rejected():
    start = utc(2026, 3, 4, 14, 30)
    with pytest.raises(ValueError):
        sc.period_index(start - timedelta(seconds=1), start)


@pytest.mark.parametrize("index, label", [(0, "A"), (1, "B"), (25, "Z"), (26, "a"), (51, "z"), (52, "P52")])
def test_period_labels(index, label):
    assert sc.period_label(index) == label


@pytest.mark.parametrize("bad", [0, -5, 1.5, True])
def test_invalid_period_length(bad):
    with pytest.raises(ValueError):
        sc.period_index(utc(2026, 3, 4, 15), utc(2026, 3, 4, 14, 30), bad)


# --------------------------------------------------
# INPUT VALIDATION AND LABELS
# --------------------------------------------------

def test_naive_timestamps_are_rejected():
    with pytest.raises(ValueError):
        sc.rth_session_date(datetime(2026, 3, 4, 10, 0))
    with pytest.raises(ValueError):
        sc.analytical_session_date(datetime(2026, 3, 4, 10, 0))


def test_datetime_is_not_accepted_as_session_date():
    with pytest.raises(ValueError):
        sc.rth_window(datetime(2026, 3, 4, tzinfo=timezone.utc))


def test_unknown_segment_and_rule():
    with pytest.raises(ValueError):
        sc.segment_session_date("globex", utc(2026, 3, 4, 15))
    with pytest.raises(ValueError):
        sc.session_date_for_rule("london", utc(2026, 3, 4, 15))


def test_labels_say_analytical_not_broker_hours():
    for label in sc.SEGMENT_LABELS.values():
        assert "not broker trading hours" in label
    assert "unknown" in sc.BROKER_TRADING_HOURS_NOTE


def test_cme_daily_halt():
    assert sc.in_cme_daily_halt(ny(2026, 3, 4, 16, 59, 59)) is False
    assert sc.in_cme_daily_halt(ny(2026, 3, 4, 17, 0)) is True
    assert sc.in_cme_daily_halt(ny(2026, 3, 4, 17, 59, 59)) is True
    assert sc.in_cme_daily_halt(ny(2026, 3, 4, 18, 0)) is False


def test_utc_rule_keeps_original_behaviour():
    assert sc.session_date_for_rule("utc", utc(2026, 3, 2, 23, 59)) == date(2026, 3, 2)
    assert sc.session_date_for_rule("utc", utc(2026, 3, 3, 0, 0)) == date(2026, 3, 3)


# --------------------------------------------------
# SESSION VALUE AREA MANAGER WITH THE CME RULE
# --------------------------------------------------

def test_manager_default_rule_is_utc():
    manager = SessionValueAreaManager()

    assert manager.session_rule == "utc"
    assert manager.get_summary()["timezone"] == "UTC"


def test_manager_rejects_unknown_rule():
    with pytest.raises(ValueError):
        SessionValueAreaManager(session_rule="tokyo")


def test_cme_rule_rolls_at_new_york_18_00_not_utc_midnight():
    manager = SessionValueAreaManager(tick_size=0.25, session_rule="cme_equity_index")

    manager.process_trade(ny(2026, 3, 2, 10, 0), 100.0, 5)
    # 23:30 UTC = 18:30 EST Monday -> Tuesday's trading day: rolls here.
    manager.process_trade(utc(2026, 3, 2, 23, 30), 101.0, 5)

    assert manager.current_session_date == date(2026, 3, 3)
    assert manager.reference_session_date == date(2026, 3, 2)

    # 00:30 UTC Tuesday is still Tuesday's trading day: no second roll.
    manager.process_trade(utc(2026, 3, 3, 0, 30), 102.0, 5)

    assert manager.completed_sessions == 1
    assert manager.get_summary()["session_rule"] == "cme_equity_index"


def test_cme_rule_out_of_order_uses_trading_day():
    manager = SessionValueAreaManager(session_rule="cme_equity_index")
    manager.process_trade(ny(2026, 3, 2, 18, 30), 100.0, 1)  # Tuesday's day

    # Monday 17:00 NY belongs to Monday's day, which is earlier.
    with pytest.raises(ValueError, match="Out-of-order"):
        manager.validate_trade(ny(2026, 3, 2, 17, 0), 100.0, 1)

    # 23:00 UTC Monday (18:00 EST) is Tuesday's day: accepted.
    manager.validate_trade(utc(2026, 3, 2, 23, 0), 100.0, 1)
