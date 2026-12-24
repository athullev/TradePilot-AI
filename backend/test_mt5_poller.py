
import asyncio
import logging

from services.mt5_poller import MT5MarketDataPoller


async def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s"
    )

    poller = MT5MarketDataPoller()

    try:
        print("Starting MT5 polling test...")

        await poller.start()

        # Run the poller for 30 seconds.
        await asyncio.sleep(30)

    except KeyboardInterrupt:
        print("Test interrupted by user.")

    finally:
        await poller.stop()
        print("Polling test completed.")


if __name__ == "__main__":
    asyncio.run(main())
