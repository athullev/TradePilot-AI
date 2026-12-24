"""
All-or-nothing processing of trade events for the order-flow API.

A request's events are processed in four stages:

1. Prepare: quality-check, validate and normalize every event (no state
   is changed and nothing is stored).
2. Analyse: snapshot the affected analyzers, then run every event through
   order-flow analysis. On any failure the snapshots are restored.
3. Persist: store every event in one SQLite transaction. On failure the
   transaction is rolled back and the analyzer snapshots are restored.
4. Evaluate: run strategy evaluation on a copy of each event's analysis,
   taken immediately after that event was analysed.

So a failed request leaves neither stored events nor analyzer changes.
"""

import copy

from schemas.market_data import MarketEvent
from services.market_data_pipeline import market_data_pipeline
from services.order_flow_manager import (
    CFD_ORDER_FLOW_UNAVAILABLE,
    order_flow_manager,
)
from services.strategy_integration import strategy_integration


class TradeEventError(ValueError):
    """A trade event was rejected. ``index`` is its position in the request."""

    def __init__(self, index: int, message: str):
        super().__init__(message)
        self.index = index


def _value(value):
    return value.value if hasattr(value, "value") else value


def _prepare(events: list[MarketEvent]) -> list[dict]:
    qualities = []

    for index, event in enumerate(events):
        if _value(event.event_type) != "trade":
            raise TradeEventError(
                index, "Order Flow Analyzer only accepts trade events."
            )

        if event.volume is None:
            raise TradeEventError(index, "Trade volume is unavailable.")

        try:
            prepared = market_data_pipeline.prepare(event)
        except ValueError as error:
            raise TradeEventError(index, str(error)) from error

        if prepared.get("status") != "prepared":
            raise TradeEventError(
                index, "Market event was not accepted by the pipeline."
            )

        # Validated instrument; CFDs have no genuine trade data.
        if _value(event.market_type) != "futures":
            raise TradeEventError(index, CFD_ORDER_FLOW_UNAVAILABLE)

        qualities.append(prepared["quality"])

    return qualities


def process_trade_events(events: list[MarketEvent]) -> list[dict]:
    """
    Process trade events all-or-nothing.

    Returns one result per event, in order:
    ``{"status", "market_data", "analysis", "strategy_evaluation"}``.

    Raises TradeEventError for a rejected event. Storage errors propagate
    unchanged. In both cases no event is stored and no analyzer changes.
    """

    if not events:
        raise ValueError("At least one trade event is required.")

    with order_flow_manager.lock:
        # 1. Prepare (no side effects)
        qualities = _prepare(events)

        keys = {
            (_value(event.symbol), _value(event.market_type))
            for event in events
        }

        # 2 + 3. Analyse and persist, restoring analyzers on failure
        snapshot = order_flow_manager.snapshot(keys)

        try:
            analyses = []

            for index, event in enumerate(events):
                try:
                    analysis = order_flow_manager.process_trade(event)
                except ValueError as error:
                    raise TradeEventError(index, str(error)) from error

                # Copy now: later trades in the batch must not change it.
                analyses.append(copy.deepcopy(analysis))

            market_data_results = market_data_pipeline.persist_prepared(
                events,
                qualities,
            )

        except BaseException:
            order_flow_manager.restore(snapshot)
            raise

        # 4. Strategy evaluation on each event's own analysis. The stored
        # event id (SQLite AUTOINCREMENT, never reused) gives every alert
        # a stable source identity that survives resets and restarts.
        results = []

        for market_data, analysis in zip(market_data_results, analyses):
            evaluation_input = dict(analysis)
            evaluation_input["source_event_id"] = market_data.get("event_id")

            results.append({
                "status": "success",
                "market_data": market_data,
                "analysis": analysis,
                "strategy_evaluation": strategy_integration.evaluate(
                    evaluation_input
                ),
            })

        return results
