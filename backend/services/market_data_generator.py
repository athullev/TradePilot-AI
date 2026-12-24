
import random

from schemas.market_data import MarketEvent

from services.market_data_pipeline import market_data_pipeline
from services.order_flow_manager import order_flow_manager


class SyntheticMarketDataGenerator:
    """
    Generates simulated futures trades and processes them
    through the shared Order Flow Manager.
    """

    def __init__(self):
        self.prices = {
            "NQ": 21500.0,
            "YM": 44000.0,
        }

    def generate_event(self, symbol: str) -> dict:
        symbol = symbol.upper()

        if symbol not in self.prices:
            raise ValueError("Unsupported symbol")

        price_change = random.uniform(-5.0, 5.0)
        self.prices[symbol] += price_change

        event = MarketEvent(
            symbol=symbol,
            market_type="futures",
            event_type="trade",
            last_price=round(self.prices[symbol], 2),
            volume=random.randint(1, 20),
            aggressor_side=random.choice(["buy", "sell"]),
            source="synthetic_generator",
            data_quality="unknown"
        )

        # Validate, normalize and store the event.
        pipeline_result = market_data_pipeline.process(event)

        if pipeline_result.get("status") != "success":
            return {
                "status": "error",
                "market_data": pipeline_result,
                "message": "Market event was not accepted."
            }

        # Process through the shared analyzer.
        analysis = order_flow_manager.process_trade(event)

        return {
            "status": "success",
            "symbol": symbol,
            "market_data": pipeline_result,
            "analysis": analysis
        }

    def generate_batch(self, symbol: str, count: int) -> dict:
        symbol = symbol.upper()

        if symbol not in self.prices:
            raise ValueError("Unsupported symbol")

        if count < 1 or count > 1000:
            raise ValueError("Count must be between 1 and 1000.")

        event_ids = []

        for _ in range(count):
            result = self.generate_event(symbol)

            if result.get("status") != "success":
                raise ValueError(
                    "A generated market event could not be processed."
                )

            event_ids.append(
                result["market_data"]["event_id"]
            )

        return {
            "status": "success",
            "symbol": symbol,
            "generated_count": len(event_ids),
            "event_ids": event_ids,
            "analysis_summary": order_flow_manager.get_summary(
                symbol,
                "futures"
            ),
            "message": "Batch market data generated and analysed successfully."
        }


synthetic_market_data_generator = SyntheticMarketDataGenerator()
