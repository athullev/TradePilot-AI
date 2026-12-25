
import MetaTrader5 as mt5


if not mt5.initialize():
    print("MT5 connection failed:", mt5.last_error())
    raise SystemExit

symbols_to_check = [
    "USTEC",
    "USTECH100M",
    "US30",
    "US30M"
]

for name in symbols_to_check:

    print(f"\n{'=' * 40}")
    print("SYMBOL:", name)

    symbol = mt5.symbol_info(name)

    if symbol is None:
        print("Symbol information unavailable.")
        continue

    print("Description:", symbol.description)
    print("Visible:", symbol.visible)
    print("Trade mode:", symbol.trade_mode)
    print("Digits:", symbol.digits)
    print("Point:", symbol.point)
    print("Tick size:", symbol.trade_tick_size)
    print("Tick value:", symbol.trade_tick_value)
    print("Contract size:", symbol.trade_contract_size)

    tick = mt5.symbol_info_tick(name)

    if tick:
        print("Bid:", tick.bid)
        print("Ask:", tick.ask)
        print("Last:", tick.last)
        print("Tick volume:", tick.volume)
    else:
        print("No current tick available.")

mt5.shutdown()

print("\nMT5 disconnected.")
