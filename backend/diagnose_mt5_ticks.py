from datetime import datetime, timezone

import MetaTrader5 as mt5


SYMBOLS = ["USTEC", "USTECH100M", "US30", "US30M"]


def main():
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

            if tick.time_msc > 0:
                tick_time = datetime.fromtimestamp(
                    tick.time_msc / 1000,
                    tz=timezone.utc,
                )

                now = datetime.now(timezone.utc)
                age = (now - tick_time).total_seconds()

                print("Last tick (UTC):", tick_time)
                print("Tick age:", round(age, 2), "seconds")

                if age > 60:
                    print("Status: STALE TICK")
                elif age < 0:
                    print("Status: INVALID FUTURE TIMESTAMP")
                else:
                    print("Status: FRESH TICK")
            else:
                print("Status: INVALID TICK TIMESTAMP")

            print()

    finally:
        mt5.shutdown()
        print("MT5 connection closed.")


if __name__ == "__main__":
    main()