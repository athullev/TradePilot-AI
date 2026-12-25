
from services.mt5_adapter import mt5_market_data_adapter


def main():
    try:
        connection = mt5_market_data_adapter.connect()
        print(connection)

        symbols = ["USTEC", "USTECH100M", "US30", "US30M"]

        for symbol in symbols:
            print(f"\nTesting symbol: {symbol}")

            try:
                result = mt5_market_data_adapter.process_quote(symbol)
                print(result)

            except Exception as error:
                print(f"Error testing {symbol}: {error}")

    except Exception as error:
        print("Adapter test failed:", error)

    finally:
        mt5_market_data_adapter.disconnect()
        print("\nMT5 connection closed.")


if __name__ == "__main__":
    main()
