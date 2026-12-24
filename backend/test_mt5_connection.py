
import MetaTrader5 as mt5


def test_mt5_connection():

    # Initialize MetaTrader 5
    if not mt5.initialize():
        print("MT5 connection failed.")
        print("Error:", mt5.last_error())
        return

    print("MT5 connected successfully!")

    # Get terminal information
    terminal = mt5.terminal_info()

    if terminal:
        print("\nTerminal Information:")
        print("Connected:", terminal.connected)
        print("Trade allowed:", terminal.trade_allowed)

    # Get account information
    account = mt5.account_info()

    if account:
        print("\nDemo Account Information:")
        print("Login:", account.login)
        print("Server:", account.server)
        print("Currency:", account.currency)
        print("Balance:", account.balance)

    # Disconnect
    mt5.shutdown()
    print("\nMT5 disconnected successfully.")


if __name__ == "__main__":
    test_mt5_connection()
