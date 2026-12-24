
from schemas.market_data import MarketEvent

from services.market_data_service import process_market_event
from services.market_data_quality import validate_market_data_quality


class MarketDataPipeline:
    """
    Central pipeline for validating and processing market events.
    """

    def process(self, event: MarketEvent) -> dict:

        # Step 1: Check market data quality
        quality_result = validate_market_data_quality(event)

        # Step 2: Reject invalid events
        if not quality_result["is_valid"]:
            return {
                "status": "failed",
                "message": "Market data quality validation failed.",
                "quality": quality_result
            }

        # Step 3: Process and store valid events
        event_id = process_market_event(event)

        return {
            "status": "success",
            "event_id": event_id,
            "symbol": event.symbol,
            "market_type": event.market_type,
            "quality": quality_result,
            "message": "Market event validated and processed successfully."
        }


market_data_pipeline = MarketDataPipeline()