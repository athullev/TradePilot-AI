
from schemas.market_data import MarketEvent

from services.market_data_service import prepare_market_event
from services.market_data_store import save_market_event, save_market_events
from services.market_data_quality import validate_market_data_quality


class MarketDataPipeline:
    """
    Central pipeline for validating and processing market events.
    """

    def prepare(self, event: MarketEvent) -> dict:
        """
        Check quality, validate and normalize an event without saving it.

        Returns a "failed" result when quality validation fails, or a
        "prepared" result otherwise. Market rule violations raise
        ValueError, exactly as process() does.
        """

        # Step 1: Check market data quality
        quality_result = validate_market_data_quality(event)

        # Step 2: Reject invalid events
        if not quality_result["is_valid"]:
            return {
                "status": "failed",
                "message": "Market data quality validation failed.",
                "quality": quality_result
            }

        # Step 3: Validate market rules and normalize
        prepare_market_event(event)

        return {
            "status": "prepared",
            "quality": quality_result,
        }

    @staticmethod
    def _success_result(event: MarketEvent, event_id: int, quality: dict):
        return {
            "status": "success",
            "event_id": event_id,
            "symbol": event.symbol,
            "market_type": event.market_type,
            "quality": quality,
            "message": "Market event validated and processed successfully."
        }

    def process(self, event: MarketEvent) -> dict:
        prepared = self.prepare(event)

        if prepared["status"] != "prepared":
            return prepared

        # Step 4: Store the valid event
        event_id = save_market_event(event)

        return self._success_result(event, event_id, prepared["quality"])

    def persist_prepared(
        self,
        events: list[MarketEvent],
        qualities: list[dict],
    ) -> list[dict]:
        """
        Store already-prepared events in one transaction.

        Either all events are stored or, if any insert fails, none are.
        """

        if len(events) != len(qualities):
            raise ValueError("Each event requires its quality result.")

        event_ids = save_market_events(events)

        return [
            self._success_result(event, event_id, quality)
            for event, event_id, quality in zip(events, event_ids, qualities)
        ]


market_data_pipeline = MarketDataPipeline()
