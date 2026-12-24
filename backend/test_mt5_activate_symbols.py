
import MetaTrader5 as mt5

if not mt5.initialize():
    print("MT5 connection failed:", mt5.last_error())
    raise SystemExit

symbols = ["USTEC", "USTECH100M", "US30", "US30M"]

for name in symbols:
    print(f"\nChecking: {name}")

    selected = mt5.symbol_select(name, True)
    print("Selected:", selected)

    info = mt5.symbol_info(name)

    if info:
        print("Visible:", info.visible)
        print("Trade mode:", info.trade_mode)

    tick = mt5.symbol_info_tick(name)

    if tick:
        print("Bid:", tick.bid)
        print("Ask:", tick.ask)
    else:
        print("No current tick. Market may be closed.")

mt5.shutdown()
print("\nMT5 disconnected.")
