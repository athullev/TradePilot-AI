"""
Read-only MT5 tick diagnostic.

Run from the backend folder:  python diagnose_mt5_ticks.py

Uses the same conversion as the backend: MT5 tick times are in the broker
server's clock and are converted to UTC with
TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS. Only read-only MT5 calls are made.
"""

from datetime import datetime, timezone

import MetaTrader5 as mt5

from services.mt5_adapter import MT5MarketDataAdapter
from services.mt5_time import (
    OFFSET_ENV_VAR,
    format_offset,
    implied_offset_hours,
    offset_from_env,
    server_msc_to_utc,
)


SYMBOLS = ["USTEC", "USTECH100M", "US30", "US30M"]

MAX_TICK_AGE_SECONDS = MT5MarketDataAdapter.MAX_TICK_AGE_SECONDS
MAX_FUTURE_SKEW_SECONDS = MT5MarketDataAdapter.MAX_FUTURE_SKEW_SECONDS


def main():
    try:
        offset = offset_from_env()
    except ValueError as error:
        print("Invalid configuration:", error)
        offset = None

    if offset is None:
        print(f"{OFFSET_ENV_VAR} is not set: UTC times cannot be computed.")
    else:
        print(f"Configured server offset: {format_offset(offset)}")

    if not mt5.initialize():
        print("MT5 connection failed:", mt5.last_error())
        return

    try:
        print("MT5 connected successfully.\n")

        for symbol in SYMBOLS:
            print(f"--- {symbol} ---")

            info = mt5.symbol_info(symbol)

            if info is None:
                print("Symbol information unavailable.")
                continue

            tick = mt5.symbol_info_tick(symbol)

            if tick is None:
                print("No tick received.")
                continue

            print("Bid:", tick.bid)
            print("Ask:", tick.ask)

            if tick.time_msc <= 0:
                print("Status: INVALID TICK TIMESTAMP\n")
                continue

            now = datetime.now(timezone.utc)
            implied, residual = implied_offset_hours(tick.time_msc, now)

            print("Raw server time:", datetime.fromtimestamp(
                tick.time_msc / 1000, tz=timezone.utc
            ).replace(tzinfo=None), "(broker clock, not UTC)")
            print(
                f"Implied server offset if this tick is fresh: "
                f"{format_offset(implied)} (residual {residual:+.1f} s)"
            )

            if offset is None:
                print("Status: OFFSET NOT CONFIGURED\n")
                continue

            tick_time = server_msc_to_utc(tick.time_msc, offset)
            age = (now - tick_time).total_seconds()

            print("Last tick (UTC):", tick_time)
            print("Tick age:", round(age, 2), "seconds")

            if age < -MAX_FUTURE_SKEW_SECONDS:
                print("Status: INVALID FUTURE TIMESTAMP")
            elif age > MAX_TICK_AGE_SECONDS:
                print("Status: STALE TICK")
            else:
                print("Status: FRESH TICK")

            if implied != offset and (
                -MAX_TICK_AGE_SECONDS <= residual <= MAX_FUTURE_SKEW_SECONDS
            ):
                print(
                    f"Warning: if the market is open, the server looks like "
                    f"{format_offset(implied)}, not {format_offset(offset)}."
                )

            print()

    finally:
        mt5.shutdown()
        print("MT5 connection closed.")


if __name__ == "__main__":
    main()
