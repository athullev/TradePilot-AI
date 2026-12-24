
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from schemas.market_data import MarketEvent

from services.market_data_store import (
    initialize_database,
    get_market_events,
    save_strategy_alert,
    get_strategy_alerts,
    acknowledge_strategy_alert,
)

from services.market_data_pipeline import market_data_pipeline
from services.market_data_generator import synthetic_market_data_generator
from services.order_flow_manager import order_flow_manager
from services.strategy_integration import strategy_integration
from services.strategy_signal_scorer import strategy_signal_scorer
from services.mt5_poller import mt5_market_data_poller


# --------------------------------------------------
# APPLICATION LIFECYCLE
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize_database()

    try:
        await mt5_market_data_poller.start()
        yield

    finally:
        await mt5_market_data_poller.stop()


app = FastAPI(
    title="TradePilot AI",
    description="Order Flow Trading Intelligence Platform",
    version="0.6.0",
    lifespan=lifespan,
)


# --------------------------------------------------
# CORS CONFIGURATION
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# SHARED HELPERS
# --------------------------------------------------

def get_enum_value(value):
    return value.value if hasattr(value, "value") else value


def process_order_flow_event(event: MarketEvent):
    if get_enum_value(event.event_type) != "trade":
        raise ValueError(
            "Order Flow Analyzer only accepts trade events."
        )

    if event.volume is None:
        raise ValueError(
            "Trade volume is unavailable."
        )

    pipeline_result = market_data_pipeline.process(event)

    if pipeline_result.get("status") != "success":
        raise ValueError(
            "Market event was not accepted by the pipeline."
        )

    analysis = order_flow_manager.process_trade(event)

    strategy_result = strategy_integration.evaluate(analysis)

    return {
        "status": "success",
        "market_data": pipeline_result,
        "analysis": analysis,
        "strategy_evaluation": strategy_result,
    }


# --------------------------------------------------
# GENERAL ENDPOINTS
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "project": "TradePilot AI",
        "status": "running",
        "message": "Welcome to TradePilot AI",
        "version": "0.6.0",
    }


@app.get("/health")
def health_check():
    mt5_status = mt5_market_data_poller.status

    return {
        "status": "healthy",
        "mt5_poller": (
            "running"
            if mt5_market_data_poller.is_running
            else "stopped"
        ),
        "mt5_connected": mt5_status["connected"],
    }


# --------------------------------------------------
# MT5 MONITORING
# --------------------------------------------------

@app.get("/mt5/status")
def get_mt5_status():
    """
    Return MT5 poller connection and per-symbol monitoring data.
    """

    status = mt5_market_data_poller.status

    return {
        "status": "success",
        "poller_running": status["running"],
        "connected": status["connected"],
        "last_error": status["last_error"],
        "last_connection_attempt": status[
            "last_connection_attempt"
        ],
        "symbols": status["symbols"],
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }


# --------------------------------------------------
# MARKET DATA ENDPOINTS
# --------------------------------------------------

@app.post("/market-data/events")
def create_market_event(event: MarketEvent):
    try:
        return market_data_pipeline.process(event)

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


@app.get("/market-data/events")
def list_market_events(
    symbol: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
):
    events = get_market_events(
        symbol=symbol.upper() if symbol else None,
        limit=limit,
    )

    return {
        "status": "success",
        "count": len(events),
        "events": events,
    }


@app.get("/market-data/simulate/{symbol}")
def simulate_market_data(symbol: str):
    try:
        return synthetic_market_data_generator.generate_event(
            symbol.upper()
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


@app.post("/market-data/simulate/{symbol}/batch")
def simulate_market_data_batch(
    symbol: str,
    count: int = Query(default=100, ge=1, le=1000),
):
    try:
        return synthetic_market_data_generator.generate_batch(
            symbol.upper(),
            count,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# SINGLE ORDER FLOW ANALYSIS
# --------------------------------------------------

@app.post("/order-flow/analyze")
def analyze_order_flow(event: MarketEvent):
    try:
        return process_order_flow_event(event)

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# BATCH ORDER FLOW ANALYSIS
# --------------------------------------------------

@app.post("/order-flow/analyze/batch")
def analyze_order_flow_batch(events: list[MarketEvent]):
    if not events:
        raise HTTPException(
            status_code=422,
            detail="At least one trade event is required.",
        )

    if len(events) > 1000:
        raise HTTPException(
            status_code=422,
            detail="Maximum batch size is 1000 events.",
        )

    for index, event in enumerate(events):
        if get_enum_value(event.event_type) != "trade":
            raise HTTPException(
                status_code=422,
                detail=f"Event at index {index} is not a trade.",
            )

        if event.volume is None:
            raise HTTPException(
                status_code=422,
                detail=f"Volume is unavailable at index {index}.",
            )

    results = []
    batch_keys = set()

    try:
        for event in events:
            result = process_order_flow_event(event)
            results.append(result)

            symbol = get_enum_value(event.symbol)
            market_type = get_enum_value(event.market_type)

            batch_keys.add((symbol, market_type))

        summaries = {
            f"{symbol}:{market_type}": order_flow_manager.get_summary(
                symbol,
                market_type,
            )
            for symbol, market_type in batch_keys
        }

        return {
            "status": "success",
            "processed_count": len(results),
            "results": results,
            "summaries": summaries,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# ORDER FLOW SUMMARY
# --------------------------------------------------

@app.get("/order-flow/summary/{symbol}")
def get_order_flow_summary(
    symbol: str,
    market_type: str = Query(default="futures"),
):
    symbol = symbol.upper()

    try:
        summary = order_flow_manager.get_summary(
            symbol,
            market_type,
        )

        return {
            "status": "success",
            "symbol": symbol,
            "market_type": market_type.lower(),
            "summary": summary,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# RESET ORDER FLOW
# --------------------------------------------------

@app.post("/order-flow/reset/{symbol}")
def reset_order_flow(
    symbol: str,
    market_type: str = Query(default="futures"),
):
    symbol = symbol.upper()

    try:
        order_flow_manager.reset(
            symbol,
            market_type,
        )

        return {
            "status": "success",
            "message": "Order flow analysis has been reset.",
            "symbol": symbol,
            "market_type": market_type.lower(),
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# STRATEGY EVALUATION
# --------------------------------------------------

@app.post("/strategy/evaluate")
def evaluate_strategy(analysis: dict):
    try:
        return strategy_integration.evaluate(analysis)

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# STRATEGY SIGNAL SCORING
# --------------------------------------------------

@app.post("/strategy/score")
def score_strategy(strategy_evaluation: dict):
    try:
        return strategy_signal_scorer.evaluate(
            strategy_evaluation
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# ALERT CENTRE
# --------------------------------------------------

@app.get("/alerts")
def list_alerts(
    symbol: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=1000),
):
    try:
        alerts = get_strategy_alerts(
            symbol=symbol.upper() if symbol else None,
            status=status,
            limit=limit,
        )

        return {
            "status": "success",
            "count": len(alerts),
            "alerts": alerts,
        }

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


@app.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int):
    if alert_id < 1:
        raise HTTPException(
            status_code=422,
            detail="Alert ID must be a positive integer.",
        )

    result = acknowledge_strategy_alert(alert_id)

    if result.get("status") == "not_found":
        raise HTTPException(
            status_code=404,
            detail="Alert not found.",
        )

    return result


@app.post("/alerts/test")
def create_test_alert():
    try:
        result = save_strategy_alert(
            symbol="NQ",
            market_type="futures",
            strategy="test_alert",
            direction="bullish",
            score=75,
            setup_quality="strong",
            message="This is a test alert from TradePilot AI.",
            payload={
                "source": "manual_test",
                "test": True,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            dedupe_key=f"test-{uuid4()}",
        )

        return result

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )
