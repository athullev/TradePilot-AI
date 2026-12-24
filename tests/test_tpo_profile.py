"""
Quote-derived Time-at-Price Profile: deterministic, hand-computed tests.

Helper `ranges(...)` builds quotes so that period i marks exactly the
rows low..high (two zero-spread quotes at the extremes), which makes
expected TPO counts easy to compute by hand.
"""

import random
from datetime import datetime, timedelta, timezone

import pytest

from services.tpo_profile import PROFILE_LABEL, build_tpo_profile

START = datetime(2026, 3, 4, 14, 30, tzinfo=timezone.utc)   # RTH open (EST)
END = START + timedelta(hours=6, minutes=30)


def at(period, seconds=0):
    return START + timedelta(minutes=30 * period, seconds=seconds)


def q(timestamp, bid, ask=None):
    return {"timestamp": timestamp, "bid": bid, "ask": bid if ask is None else ask}


def ranges(*period_ranges):
    quotes = []
    for period, (low, high) in enumerate(period_ranges):
        quotes.append(q(at(period, 1), float(low)))
        quotes.append(q(at(period, 2), float(high)))
    return quotes


def build(quotes, tick=1.0, row=1.0, **kwargs):
    return build_tpo_profile(
        quotes, tick_size=tick, row_size=row,
        session_start=START, session_end=END, **kwargs,
    )


def counts(profile):
    return {row["price_low"]: row["tpo_count"] for row in profile["rows"]}


# --------------------------------------------------
# HALF-TICK MIDPOINT PRECISION (integer arithmetic)
# --------------------------------------------------

def test_even_tick_sum_gives_whole_tick_midpoint():
    # tick 0.25: bid 100.00 = 400 ticks, ask 100.50 = 402 -> sum 802 (even)
    profile = build([q(at(0), 100.00, 100.50)], tick=0.25, row=0.25)

    assert profile["last_mid"] == 100.25
    assert profile["poc"]["price_low"] == 100.25


def test_odd_tick_sum_keeps_half_tick_midpoint():
    # bid 100.00 = 400, ask 100.25 = 401 -> sum 801 (odd): mid 100.125
    profile = build([q(at(0), 100.00, 100.25)], tick=0.25, row=0.25)

    assert profile["last_mid"] == 100.125
    assert profile["session_range"] == {"low_mid": 100.125, "high_mid": 100.125}
    # 100.125 lies in row [100.00, 100.25), not rounded up to 100.25.
    assert profile["poc"]["price_low"] == 100.00


def test_half_tick_midpoint_is_not_rounded_across_row_boundary():
    # Row size 1.0. bid 100.75 (403) + ask 101.00 (404) = 807 half-ticks:
    # mid 100.875 -> row [100, 101). Rounding the mid to a whole tick
    # (404 -> 101.00) would wrongly move it to row [101, 102).
    profile = build([q(at(0), 100.75, 101.00)], tick=0.25, row=1.0)

    assert profile["last_mid"] == 100.875
    assert profile["poc"] == {"price_low": 100.0, "price_high": 101.0, "tpo_count": 1}


def test_midpoint_exactly_on_row_boundary_goes_to_upper_row():
    # bid 100.75 (403) + ask 101.25 (405) = 808 -> mid 101.00 exactly
    profile = build([q(at(0), 100.75, 101.25)], tick=0.25, row=1.0)

    assert profile["last_mid"] == 101.0
    assert profile["poc"]["price_low"] == 101.0


def test_decimal_tick_sizes_are_exact():
    # tick 0.1 with values that are inexact in binary floating point
    profile = build([q(at(0), 49715.9, 49717.1)], tick=0.1, row=5.0)

    assert profile["last_mid"] == 49716.5
    assert profile["poc"]["price_low"] == 49715.0


def test_off_grid_prices_are_excluded_not_rounded():
    profile = build([q(at(0), 100.10, 100.25), q(at(0, 5), 100.0, 100.25)], tick=0.25, row=0.25)

    assert profile["coverage"]["quotes_used"] == 1
    assert profile["coverage"]["quotes_excluded"]["off_tick_grid"] == 1


# --------------------------------------------------
# PERIOD MARKING
# --------------------------------------------------

def test_period_marks_range_once_per_row():
    quotes = [q(at(0, s), price) for s, price in [(1, 100.0), (2, 103.0), (3, 101.0), (4, 101.0)]]

    profile = build(quotes)

    assert counts(profile) == {103.0: 1, 102.0: 1, 101.0: 1, 100.0: 1}
    assert profile["total_tpo"] == 4


def test_period_letters():
    profile = build(ranges((100, 101), (101, 101)))

    letters = {row["price_low"]: row["periods"] for row in profile["rows"]}
    assert letters == {101.0: "AB", 100.0: "A"}


def test_empty_rows_inside_range_count_zero():
    profile = build([q(at(0), 100.0), q(at(1), 103.0)])

    assert counts(profile) == {103.0: 1, 102.0: 0, 101.0: 0, 100.0: 1}


# --------------------------------------------------
# POC TIES
# --------------------------------------------------

def test_poc_tie_prefers_row_nearest_centre():
    profile = build(ranges((100, 102), (100, 102)))   # all rows count 2

    assert profile["poc"]["price_low"] == 101.0


def test_poc_tie_equidistant_prefers_lower_row():
    profile = build(ranges((100, 101)))   # rows 100 and 101 both count 1

    assert profile["poc"]["price_low"] == 100.0


def test_poc_tie_between_non_adjacent_rows():
    # counts: 100:2, 101:1, 102:1, 103:2, 104:1 -> range centre 102;
    # tied rows 100 (|200-204|=4) and 103 (|206-204|=2) -> 103 wins.
    profile = build(ranges((100, 104), (100, 100), (103, 103)))

    assert counts(profile)[100.0] == counts(profile)[103.0] == 2
    assert profile["poc"]["price_low"] == 103.0


# --------------------------------------------------
# VALUE AREA EXPANSION
# --------------------------------------------------

def test_value_area_expansion_tie_adds_both_pairs():
    # counts 10:1 11:2 12:4 13:5 14:3 15:3 16:1, total 19, target 14.
    # From POC 13 (5): above (14,15)=6, below (12,11)=6 -> tie, add both
    # -> 17 >= 14. Area rows 11..15 -> VAL 11, VAH 16.
    profile = build(ranges((10, 16), (11, 15), (12, 15), (12, 13), (13, 13)))

    assert counts(profile) == {16.0: 1, 15.0: 3, 14.0: 3, 13.0: 5, 12.0: 4, 11.0: 2, 10.0: 1}
    assert profile["total_tpo"] == 19
    assert profile["value_area"] == {"val": 11.0, "vah": 16.0, "tpo_count": 17, "target_tpo_count": 14}


def test_value_area_expands_toward_larger_pair():
    # counts 10:1 11:1 12:2 13:5 14:4 15:3 16:1, total 17, target 12.
    # From 13 (5): above (14,15)=7 > below (12,11)=3 -> above, 12 -> stop.
    profile = build(ranges((10, 16), (12, 15), (13, 15), (13, 14), (13, 13)))

    assert profile["total_tpo"] == 17
    assert profile["value_area"] == {"val": 13.0, "vah": 16.0, "tpo_count": 12, "target_tpo_count": 12}


def test_value_area_takes_other_side_when_one_side_exhausted():
    # counts 10:1 11:2 12:3; POC is the top row. total 6, target 5.
    profile = build(ranges((10, 12), (11, 12), (12, 12)))

    assert profile["poc"]["price_low"] == 12.0
    assert profile["value_area"] == {"val": 10.0, "vah": 13.0, "tpo_count": 6, "target_tpo_count": 5}


def test_value_area_target_boundary_uses_ceiling():
    # 12 TPOs -> ceil(8.4) = 9; 10 TPOs -> exactly 7.
    twelve = build(ranges(*[(100, 100)] * 4, (99, 101), (98, 102)))
    assert twelve["total_tpo"] == 4 + 3 + 5 == 12  # sanity of construction
    assert twelve["value_area"]["target_tpo_count"] == (70 * 12 + 99) // 100 == 9

    profile = build(ranges((100, 109)))  # 10 rows x 1 TPO
    assert profile["value_area"]["target_tpo_count"] == 7


def test_single_row_profile():
    profile = build(ranges((100, 100), (100, 100), (100, 100)))

    assert profile["rows"] == [{
        "price_low": 100.0, "price_high": 101.0, "tpo_count": 3,
        "periods": "ABC", "in_value_area": True, "is_poc": True,
    }]
    assert profile["value_area"] == {"val": 100.0, "vah": 101.0, "tpo_count": 3, "target_tpo_count": 3}


def test_value_area_100_percent_covers_everything():
    profile = build(ranges((10, 16), (12, 13)), value_area_percent=100)

    assert profile["value_area"]["val"] == 10.0
    assert profile["value_area"]["vah"] == 17.0


# --------------------------------------------------
# DETERMINISM
# --------------------------------------------------

def test_repeated_runs_are_identical():
    quotes = ranges((10, 16), (11, 15), (12, 15), (12, 13), (13, 13))

    assert all(build(quotes) == build(quotes) for _ in range(5))


def test_input_order_does_not_matter():
    quotes = ranges((10, 16), (11, 15), (12, 15), (12, 13), (13, 13))
    quotes += [q(at(2, 40), 12.0, 13.0), q(at(4, 50), 13.0, 14.0)]
    expected = build(quotes)

    rng = random.Random(1234)
    for _ in range(10):
        shuffled = quotes[:]
        rng.shuffle(shuffled)
        assert build(shuffled) == expected


def test_duplicate_quotes_do_not_change_profile():
    quotes = ranges((10, 12), (11, 13))

    assert build(quotes + quotes)["rows"] == build(quotes)["rows"]


# --------------------------------------------------
# SESSION BOUNDS, COVERAGE, IB, LOCATION
# --------------------------------------------------

def test_session_bounds_start_inclusive_end_exclusive():
    quotes = [
        q(START, 100.0),
        q(END - timedelta(microseconds=1), 101.0),
        q(END, 102.0),
        q(START - timedelta(seconds=1), 103.0),
    ]

    profile = build(quotes)

    assert profile["coverage"]["quotes_used"] == 2
    assert profile["coverage"]["quotes_excluded"]["outside_session"] == 2
    assert profile["coverage"]["periods_in_session"] == 13


@pytest.mark.parametrize(
    "bad, reason",
    [
        ({"timestamp": START, "bid": 101.0, "ask": 100.0}, "crossed_quote"),
        ({"timestamp": START, "bid": float("nan"), "ask": 100.0}, "invalid_quote"),
        ({"timestamp": START, "bid": 0, "ask": 100.0}, "invalid_quote"),
        ({"timestamp": START, "bid": None, "ask": 100.0}, "invalid_quote"),
        ({"timestamp": datetime(2026, 3, 4, 15), "bid": 100.0, "ask": 100.0}, "invalid_quote"),
        ({"bid": 100.0, "ask": 100.0}, "invalid_quote"),
    ],
)
def test_invalid_quotes_are_excluded(bad, reason):
    profile = build([bad, q(at(0), 100.0)])

    assert profile["coverage"]["quotes_used"] == 1
    assert profile["coverage"]["quotes_excluded"][reason] == 1


def test_coverage_reports_gaps_and_periods():
    profile = build([q(at(0, 0), 100.0), q(at(0, 10), 100.0), q(at(3, 0), 100.0)])

    coverage = profile["coverage"]
    assert coverage["periods_with_quotes"] == 2
    assert coverage["largest_gap_seconds"] == 90 * 60 - 10
    assert coverage["first_quote_time"] == START.isoformat()


def test_initial_balance_from_first_two_periods():
    quotes = ranges((100, 104), (98, 103), (90, 110))

    profile = build(quotes, initial_balance_periods=2)

    assert profile["initial_balance"] == {"low": 98.0, "high": 104.0, "periods": 2, "complete": True}


def test_initial_balance_incomplete_when_period_missing():
    profile = build([q(at(0), 100.0), q(at(2), 105.0)], initial_balance_periods=2)

    assert profile["initial_balance"]["complete"] is False


def test_no_initial_balance_by_default():
    assert build(ranges((100, 101)))["initial_balance"] is None


@pytest.mark.parametrize(
    "last_price, location",
    [
        (12.0, "inside_value_area"),
        (17.0, "above_value_area_within_buffer"),
        (19.0, "above_value_area_beyond_buffer"),
        (9.0, "below_value_area_within_buffer"),
        (8.0, "below_value_area_beyond_buffer"),
    ],
)
def test_last_mid_location(last_price, location):
    # Value area 11..16 from the tie example; buffer 2 points.
    quotes = ranges((10, 16), (11, 15), (12, 15), (12, 13), (13, 13))
    quotes.append(q(END - timedelta(seconds=1), last_price))

    profile = build(quotes, location_buffer=2.0)

    assert profile["last_mid"] == last_price
    assert profile["last_mid_location"] == location


# --------------------------------------------------
# LABELLING: NEVER A VOLUME PROFILE
# --------------------------------------------------

def _all_keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from _all_keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from _all_keys(inner)


def test_profile_has_no_volume_cvd_or_aggressor_fields():
    profile = build(ranges((10, 16), (12, 13)), initial_balance_periods=2, location_buffer=1.0)

    for key in _all_keys(profile):
        assert not any(word in key.lower() for word in ("volume", "cvd", "delta", "aggressor"))


def test_profile_is_labelled_quote_derived():
    profile = build(ranges((10, 11)))

    assert profile["label"] == PROFILE_LABEL == "Quote-derived Time-at-Price Profile"
    assert profile["profile_type"] == "quote_derived_time_at_price"
    assert any("not traded volume" in note for note in profile["notes"])
    assert any("once per second" in note for note in profile["notes"])


def test_empty_profile_is_no_data():
    profile = build([])

    assert profile["status"] == "no_data"
    assert profile["poc"] is None
    assert profile["value_area"] is None


# --------------------------------------------------
# PARAMETER VALIDATION
# --------------------------------------------------

@pytest.mark.parametrize(
    "kwargs",
    [
        {"tick": 0},
        {"tick": float("nan")},
        {"tick": None},
        {"tick": 0.25, "row": 0.3},     # row not a multiple of tick
        {"tick": 0.25, "row": 0.1},     # row smaller than tick
        {"value_area_percent": 0},
        {"value_area_percent": 101},
        {"value_area_percent": 70.0},
        {"period_minutes": 0},
        {"initial_balance_periods": -1},
        {"location_buffer": -1.0},
    ],
)
def test_invalid_parameters_rejected(kwargs):
    with pytest.raises(ValueError):
        build([q(at(0), 100.0)], **kwargs)


def test_session_window_validation():
    with pytest.raises(ValueError):
        build_tpo_profile([], tick_size=1.0, row_size=1.0, session_start=END, session_end=START)
    with pytest.raises(ValueError):
        build_tpo_profile([], tick_size=1.0, row_size=1.0,
                          session_start=datetime(2026, 3, 4), session_end=END)
