
import MetaTrader5 as mt5


if not mt5.initialize():
    print("MT5 connection failed:", mt5.last_error())
    raise SystemExit

print("Connected to MT5 successfully!\n")

symbols = mt5.symbols_get()

if symbols is None:
    print("Unable to retrieve symbols:", mt5.last_error())
else:
    print(f"Total available symbols: {len(symbols)}\n")
    print("NASDAQ / US30 related symbols:\n")

    keywords = ("NAS", "USTEC", "US100", "NDX", "US30", "DJI", "DOW")

    matches = [
        symbol.name
        for symbol in symbols
        if any(keyword in symbol.name.upper() for keyword in keywords)
    ]

    if matches:
        for name in matches:
            print(name)
    else:
        print("No matching symbols found.")

mt5.shutdown()
print("\nMT5 disconnected.")
