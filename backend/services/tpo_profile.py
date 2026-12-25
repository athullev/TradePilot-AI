"""
Quote-derived Time-at-Price Profile (TPO).

Built ONLY from genuine broker bid/ask quotes. It measures how many
30-minute periods price (the bid/ask midpoint) spent at each price row.
It is NOT a volume profile: it contains no traded volume, no CVD and no
aggressor-side information, and none is inferred.

The module is pure (no database, no MT5) and fully deterministic: the
result depends only on the set of quotes and the parameters, never on
input order, and all price arithmetic is exact integer arithmetic.

ALGORITHM
---------
1. Integer prices. Each bid and ask is converted to an exact integer
   number of ticks using decimal arithmetic on the shortest repr of the
   float. A price that is not an exact multiple of the tick size is
   excluded (counted as "off_tick_grid"), never rounded.

2. Midpoint at half-tick precision. mid2 = bid_ticks + ask_ticks is the
   midpoint in HALF-ticks. It is never rounded: an odd sum is a genuine
   half-tick midpoint.

3. Rows. ticks_per_row = row_size / tick_size must be a positive whole
   number. The row of a midpoint is floor(mid2 / (2 * ticks_per_row)).
   Row r spans [r * row_size, (r + 1) * row_size); a midpoint exactly on
   a row boundary belongs to the upper row.

4. Periods. A quote belongs to period floor(elapsed / 30 minutes) from
   the session start (elapsed real time, so DST changes cannot shift
   periods). Each period with quotes marks every row from its lowest to
   its highest midpoint row (a sampled range is assumed to have traded
   through the rows in between). A row is marked at most once per period.

5. TPO count of a row = number of periods that marked it. Rows inside
   the profile range with no marks count as zero.

6. POC = row with the highest TPO count. Ties: the row nearest the
   centre of the profile range, i.e. minimal |2r - (r_min + r_max)|;
   if still tied, the LOWER row.

7. Value area (default 70%). target = ceil(percent * total / 100) in
   integers. Start with the POC row. While the accumulated count is below
   target and rows remain:
     - above = TPOs of the next up-to-two rows above the area,
       below = TPOs of the next up-to-two rows below the area;
     - if no rows remain above, add the pair below (and vice versa);
     - otherwise add the larger pair; if equal, add BOTH pairs.
   The area may overshoot the target, as in the standard method.
   VAL is the lower edge of the lowest area row, VAH the upper edge of
   the highest area row.

LIMITATIONS
-----------
The live poller samples one quote per second, so moves between samples
can be missed, and step 4 assumes price passed through intermediate rows.
"""

from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from math import isfinite

from services.session_calendar import period_label

PROFILE_LABEL = "Quote-derived Time-at-Price Profile"
PROFILE_TYPE = "quote_derived_time_at_price"

PROFILE_NOTES = (
    "Time-at-price built from sampled broker bid/ask midpoints; "
    "this is not traded volume and not a volume profile.",
    "No traded volume, CVD or aggressor-side information is used or inferred.",
    "Quotes are sampled about once per second by the MT5 poller, so price "
    "moves between samples can be missed.",
    "Each 30-minute period marks every row between its lowest and highest "
    "sampled midpoint.",
)


def _decimal(value) -> Decimal:
    return Decimal(repr(float(value)))


def _valid_price(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value > 0
    )


def _to_ticks(price, tick: Decimal):
    """Exact integer ticks, or None if the price is off the tick grid."""
    ratio = _decimal(price) / tick

    if ratio != ratio.to_integral_value():
        return None

    return int(ratio)


def _validate_positive_decimal(value, name) -> Decimal:
    if not _valid_price(value):
        raise ValueError(f"{name} must be a positive finite number.")

    try:
        return _decimal(value)
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{name} is not a valid number.") from error


def _require_aware(value, name):
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"{name} must be a timezone-aware datetime.")
    return value


def _price(units: int, unit: Decimal) -> float:
    return float(Decimal(units) * unit)


def build_tpo_profile(
    quotes,
    *,
    tick_size: float,
    row_size: float,
    session_start: datetime,
    session_end: datetime,
    period_minutes: int = 30,
    value_area_percent: int = 70,
    initial_balance_periods: int = 0,
    location_buffer: float = None,
) -> dict:
    """
    Build the profile.

    quotes: iterable of mappings with "timestamp" (timezone-aware
    datetime), "bid" and "ask". Quotes outside [session_start,
    session_end) or failing validation are excluded and counted.
    """

    tick = _validate_positive_decimal(tick_size, "Tick size")
    row = _validate_positive_decimal(row_size, "Row size")

    ticks_per_row_decimal = row / tick

    if (
        ticks_per_row_decimal != ticks_per_row_decimal.to_integral_value()
        or ticks_per_row_decimal < 1
    ):
        raise ValueError(
            "Row size must be a whole multiple of the tick size."
        )

    ticks_per_row = int(ticks_per_row_decimal)
    half_ticks_per_row = 2 * ticks_per_row

    session_start = _require_aware(session_start, "Session start")
    session_end = _require_aware(session_end, "Session end")

    if session_end <= session_start:
        raise ValueError("Session end must be after session start.")

    for name, value, minimum in (
        ("Period length", period_minutes, 1),
        ("Value area percent", value_area_percent, 1),
        ("Initial balance periods", initial_balance_periods, 0),
    ):
        if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
            raise ValueError(f"{name} must be a whole number >= {minimum}.")

    if value_area_percent > 100:
        raise ValueError("Value area percent cannot exceed 100.")

    buffer = None

    if location_buffer is not None:
        if (
            not isinstance(location_buffer, (int, float))
            or isinstance(location_buffer, bool)
            or not isfinite(location_buffer)
            or location_buffer < 0
        ):
            raise ValueError(
                "Location buffer must be a non-negative finite number."
            )

        buffer = _decimal(location_buffer)

    period_length = timedelta(minutes=period_minutes)

    excluded = {
        "outside_session": 0,
        "invalid_quote": 0,
        "crossed_quote": 0,
        "off_tick_grid": 0,
    }

    # (timestamp, mid2) for every accepted quote
    accepted = []

    for quote in quotes:
        try:
            timestamp = quote["timestamp"]
            bid = quote["bid"]
            ask = quote["ask"]
        except (KeyError, TypeError):
            excluded["invalid_quote"] += 1
            continue

        if (
            not isinstance(timestamp, datetime)
            or timestamp.tzinfo is None
            or not _valid_price(bid)
            or not _valid_price(ask)
        ):
            excluded["invalid_quote"] += 1
            continue

        if not session_start <= timestamp < session_end:
            excluded["outside_session"] += 1
            continue

        bid_ticks = _to_ticks(bid, tick)
        ask_ticks = _to_ticks(ask, tick)

        if bid_ticks is None or ask_ticks is None:
            excluded["off_tick_grid"] += 1
            continue

        if bid_ticks > ask_ticks:
            excluded["crossed_quote"] += 1
            continue

        accepted.append((timestamp, bid_ticks + ask_ticks))

    # Deterministic order regardless of input order.
    accepted.sort()

    period_count = -(-(session_end - session_start) // period_length)
    half_tick = tick / 2

    result = {
        "label": PROFILE_LABEL,
        "profile_type": PROFILE_TYPE,
        "notes": list(PROFILE_NOTES),
        "parameters": {
            "tick_size": float(tick),
            "row_size": float(row),
            "ticks_per_row": ticks_per_row,
            "period_minutes": period_minutes,
            "value_area_percent": value_area_percent,
            "session_start": session_start.isoformat(),
            "session_end": session_end.isoformat(),
        },
        "coverage": {
            "quotes_used": len(accepted),
            "quotes_excluded": excluded,
            "periods_in_session": period_count,
            "periods_with_quotes": 0,
            "first_quote_time": None,
            "last_quote_time": None,
            "largest_gap_seconds": None,
        },
    }

    if not accepted:
        result.update(
            status="no_data",
            rows=[],
            total_tpo=0,
            poc=None,
            value_area=None,
            session_range=None,
            initial_balance=None,
            last_mid=None,
            last_mid_location=None,
        )
        return result

    # Per-period midpoint extremes (half-ticks).
    period_extremes = {}

    for timestamp, mid2 in accepted:
        index = (timestamp - session_start) // period_length
        low, high = period_extremes.get(index, (mid2, mid2))
        period_extremes[index] = (min(low, mid2), max(high, mid2))

    marks = {}  # row -> sorted list of period indices

    for index in sorted(period_extremes):
        low, high = period_extremes[index]
        for row_index in range(low // half_ticks_per_row, high // half_ticks_per_row + 1):
            marks.setdefault(row_index, []).append(index)

    row_min = min(marks)
    row_max = max(marks)
    counts = {r: len(marks.get(r, ())) for r in range(row_min, row_max + 1)}
    total = sum(counts.values())

    # POC
    centre2 = row_min + row_max
    poc_row = min(
        counts,
        key=lambda r: (-counts[r], abs(2 * r - centre2), r),
    )

    # Value area expansion
    target = (value_area_percent * total + 99) // 100
    low_row = high_row = poc_row
    accumulated = counts[poc_row]

    def pair(start, step, limit_ok):
        rows = [r for r in (start + step, start + 2 * step) if limit_ok(r)]
        return rows, sum(counts[r] for r in rows)

    while accumulated < target and (low_row > row_min or high_row < row_max):
        above_rows, above = pair(high_row, 1, lambda r: r <= row_max)
        below_rows, below = pair(low_row, -1, lambda r: r >= row_min)

        if not above_rows:
            take_above, take_below = False, True
        elif not below_rows:
            take_above, take_below = True, False
        elif above > below:
            take_above, take_below = True, False
        elif below > above:
            take_above, take_below = False, True
        else:
            take_above = take_below = True

        if take_above:
            high_row = max(above_rows)
            accumulated += above
        if take_below:
            low_row = min(below_rows)
            accumulated += below

    row_unit = tick * ticks_per_row

    def label_periods(indices):
        return "".join(period_label(i) for i in indices)

    rows = [
        {
            "price_low": _price(r, row_unit),
            "price_high": _price(r + 1, row_unit),
            "tpo_count": counts[r],
            "periods": label_periods(marks.get(r, [])),
            "in_value_area": low_row <= r <= high_row,
            "is_poc": r == poc_row,
        }
        for r in range(row_max, row_min - 1, -1)
    ]

    mids = [mid2 for _, mid2 in accepted]
    times = [timestamp for timestamp, _ in accepted]
    gaps = [
        (later - earlier).total_seconds()
        for earlier, later in zip(times, times[1:])
    ]

    result["coverage"].update(
        periods_with_quotes=len(period_extremes),
        first_quote_time=times[0].isoformat(),
        last_quote_time=times[-1].isoformat(),
        largest_gap_seconds=max(gaps) if gaps else 0.0,
    )

    initial_balance = None

    if initial_balance_periods:
        ib = [
            period_extremes[i]
            for i in range(initial_balance_periods)
            if i in period_extremes
        ]
        if ib:
            initial_balance = {
                "low": _price(min(low for low, _ in ib), half_tick),
                "high": _price(max(high for _, high in ib), half_tick),
                "periods": initial_balance_periods,
                "complete": len(ib) == initial_balance_periods,
            }

    vah_units = high_row + 1
    val_units = low_row
    last_mid2 = accepted[-1][1]

    location = None

    if buffer is not None:
        last_mid = Decimal(last_mid2) * half_tick
        vah_price = Decimal(vah_units) * row_unit
        val_price = Decimal(val_units) * row_unit

        if val_price <= last_mid <= vah_price:
            location = "inside_value_area"
        elif last_mid > vah_price:
            location = (
                "above_value_area_within_buffer"
                if last_mid - vah_price <= buffer
                else "above_value_area_beyond_buffer"
            )
        else:
            location = (
                "below_value_area_within_buffer"
                if val_price - last_mid <= buffer
                else "below_value_area_beyond_buffer"
            )

    result.update(
        status="ok",
        rows=rows,
        total_tpo=total,
        poc={
            "price_low": _price(poc_row, row_unit),
            "price_high": _price(poc_row + 1, row_unit),
            "tpo_count": counts[poc_row],
        },
        value_area={
            "val": _price(val_units, row_unit),
            "vah": _price(vah_units, row_unit),
            "tpo_count": accumulated,
            "target_tpo_count": target,
        },
        session_range={
            "low_mid": _price(min(mids), half_tick),
            "high_mid": _price(max(mids), half_tick),
        },
        initial_balance=initial_balance,
        last_mid=_price(last_mid2, half_tick),
        last_mid_location=location,
    )

    return result
