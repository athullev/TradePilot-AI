"""
Quote-derived OHLC bars.

Built only from genuine broker bid/ask quotes: each bar is the open,
high, low and close of the bid/ask MIDPOINT. The midpoint is computed
exactly with decimal arithmetic. There is no volume: `sample_count` is
the number of stored quote samples in the bar, which reflects how often
the poller stored a quote, NOT traded volume or tick volume.

Bars are aligned to UTC epoch boundaries of the timeframe (for example
4H bars start at 00:00, 04:00, ... UTC). Bars with no quotes are omitted,
never filled in.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import isfinite

TIMEFRAME_SECONDS = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "1H": 3600,
    "4H": 14400,
}

BARS_LABEL = "Quote-derived midpoint OHLC"

BARS_NOTES = (
    "Open/high/low/close of the broker bid/ask midpoint from stored MT5 "
    "quotes; not traded prices.",
    "No volume: sample_count is the number of stored quote samples, not "
    "traded or tick volume.",
    "Quotes are sampled about once per second while the poller runs; "
    "periods without stored quotes have no bar.",
)


def _valid_price(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and isfinite(value)
        and value > 0
    )


def bar_window(timeframe: str, limit: int, end: datetime):
    """[start, end) covering `limit` bars, end rounded up to a bar edge."""
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError(
            f"Unsupported timeframe: {timeframe}. "
            f"Supported: {', '.join(TIMEFRAME_SECONDS)}."
        )

    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= 500:
        raise ValueError("Limit must be between 1 and 500.")

    if not isinstance(end, datetime) or end.tzinfo is None:
        raise ValueError("End must be a timezone-aware datetime.")

    seconds = TIMEFRAME_SECONDS[timeframe]
    epoch = end.astimezone(timezone.utc).timestamp()
    # End of the bar that contains `end`, so the current bar is included.
    aligned_end = (int(epoch // seconds) + 1) * seconds

    end_aligned = datetime.fromtimestamp(aligned_end, tz=timezone.utc)
    return end_aligned - timedelta(seconds=seconds * limit), end_aligned


def build_quote_bars(quotes, timeframe: str) -> list[dict]:
    if timeframe not in TIMEFRAME_SECONDS:
        raise ValueError(f"Unsupported timeframe: {timeframe}.")

    seconds = TIMEFRAME_SECONDS[timeframe]
    samples = []

    for quote in quotes:
        timestamp = quote.get("timestamp")
        bid = quote.get("bid")
        ask = quote.get("ask")

        if (
            not isinstance(timestamp, datetime)
            or timestamp.tzinfo is None
            or not _valid_price(bid)
            or not _valid_price(ask)
            or bid > ask
        ):
            continue

        mid = (Decimal(repr(float(bid))) + Decimal(repr(float(ask)))) / 2
        samples.append((timestamp.astimezone(timezone.utc), quote.get("id", 0), mid))

    samples.sort(key=lambda item: (item[0], item[1]))

    bars = {}

    for timestamp, _, mid in samples:
        bucket = int(timestamp.timestamp() // seconds) * seconds
        bar = bars.get(bucket)

        if bar is None:
            bars[bucket] = {"open": mid, "high": mid, "low": mid, "close": mid, "count": 1}
        else:
            bar["high"] = max(bar["high"], mid)
            bar["low"] = min(bar["low"], mid)
            bar["close"] = mid
            bar["count"] += 1

    return [
        {
            "time": datetime.fromtimestamp(bucket, tz=timezone.utc).isoformat(),
            "open": float(bar["open"]),
            "high": float(bar["high"]),
            "low": float(bar["low"]),
            "close": float(bar["close"]),
            "sample_count": bar["count"],
        }
        for bucket, bar in sorted(bars.items())
    ]
