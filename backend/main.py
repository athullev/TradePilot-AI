
import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

from math import isfinite

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from schemas.api_requests import (
    StrategyEvaluationRequest,
    StrategyScoreRequest,
)
from schemas.market_data import (
    MarketEvent,
    MarketType,
    validate_instrument,
)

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
from services.mt5_adapter import MT5MarketDataAdapter
from services.health import build_health_report
from services.order_flow_processing import (
    TradeEventError,
    process_trade_events,
)
from services.security import (
    log_write_protection_status,
    require_api_key,
    write_protection_enabled,
)


logger = logging.getLogger(__name__)

# Endpoints that change stored data or in-memory analysis state.
# Protected when TRADEPILOT_API_KEY is set (see services/security.py).
WRITE_PROTECTED = [Depends(require_api_key)]


# --------------------------------------------------
# APPLICATION LIFECYCLE
# --------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    log_write_protection_status()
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
# VALIDATION ERRORS
# --------------------------------------------------

def _json_safe(value):
    """Replace NaN/Infinity (not valid JSON) with their text form."""
    if isinstance(value, float) and not isfinite(value):
        return str(value)

    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}

    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]

    return value


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(
    request: Request,
    exc: RequestValidationError,
):
    """
    Same response as FastAPI's default 422 handler, except that echoed
    NaN/Infinity inputs are returned as text. The default handler fails
    to encode them and turns a client error into a server error.
    """
    return JSONResponse(
        status_code=422,
        content={"detail": _json_safe(jsonable_encoder(exc.errors()))},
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
    """
    Store and analyse one trade event, all-or-nothing.

    A rejected event is neither stored nor applied to any analyzer.
    """
    return process_trade_events([event])[0]


STORAGE_UNAVAILABLE_DETAIL = (
    "Market data storage is temporarily unavailable. "
    "No events were stored."
)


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
    """
    Report API, MT5 and market-data health separately.

    "status" is "healthy" only when the MT5 poller is running and
    connected and every monitored symbol has fresh data; otherwise
    "degraded", with the reasons listed in "issues".
    """
    report = build_health_report(
        poller_status=mt5_market_data_poller.status,
        max_tick_age_seconds=MT5MarketDataAdapter.MAX_TICK_AGE_SECONDS,
    )

    report["security"] = {
        "write_protection": (
            "enabled" if write_protection_enabled() else "disabled"
        ),
    }

    return report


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

@app.post("/market-data/events", dependencies=WRITE_PROTECTED)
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


@app.get("/market-data/simulate/{symbol}", dependencies=WRITE_PROTECTED)
def simulate_market_data(symbol: str):
    # Note: despite being a GET, this stores a synthetic event.
    try:
        with order_flow_manager.lock:
            return synthetic_market_data_generator.generate_event(
                symbol.upper()
            )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


@app.post(
    "/market-data/simulate/{symbol}/batch",
    dependencies=WRITE_PROTECTED,
)
def simulate_market_data_batch(
    symbol: str,
    count: int = Query(default=100, ge=1, le=1000),
):
    try:
        with order_flow_manager.lock:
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

@app.post("/order-flow/analyze", dependencies=WRITE_PROTECTED)
def analyze_order_flow(event: MarketEvent):
    try:
        return process_order_flow_event(event)

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )

    except sqlite3.Error:
        logger.exception("Storing an order-flow event failed.")
        raise HTTPException(
            status_code=503,
            detail=STORAGE_UNAVAILABLE_DETAIL,
        )


# --------------------------------------------------
# BATCH ORDER FLOW ANALYSIS
# --------------------------------------------------

@app.post("/order-flow/analyze/batch", dependencies=WRITE_PROTECTED)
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

    batch_keys = {
        (get_enum_value(event.symbol), get_enum_value(event.market_type))
        for event in events
    }

    try:
        # All-or-nothing: if any event fails, no event is stored and
        # no analyzer is changed.
        with order_flow_manager.lock:
            results = process_trade_events(events)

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

    except TradeEventError as error:
        raise HTTPException(
            status_code=422,
            detail=(
                f"Event at index {error.index} was rejected: {error}. "
                "No events in this batch were stored or analysed."
            ),
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )

    except sqlite3.Error:
        logger.exception("Storing an order-flow batch failed.")
        raise HTTPException(
            status_code=503,
            detail=STORAGE_UNAVAILABLE_DETAIL,
        )


# --------------------------------------------------
# ORDER FLOW SUMMARY
# --------------------------------------------------

CFD_ORDER_FLOW_NOTE = (
    "MT5 supplies CFD quotes (bid/ask) only. Order flow and CVD require "
    "genuine trade-level data, which is not available for this instrument."
)


@app.get("/order-flow/summary/{symbol}")
def get_order_flow_summary(
    symbol: str,
    market_type: str = Query(default="futures"),
):
    try:
        # Rejects unsupported instruments before any analyzer is created.
        symbol, market_type = validate_instrument(symbol, market_type)

        with order_flow_manager.lock:
            summary = order_flow_manager.get_summary(
                symbol,
                market_type,
            )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )

    order_flow_available = summary.get("processed_trade_count", 0) > 0

    if order_flow_available:
        order_flow_note = None
    elif market_type == MarketType.CFD.value:
        order_flow_note = CFD_ORDER_FLOW_NOTE
    else:
        order_flow_note = "No trade data has been received yet."

    return {
        "status": "success",
        "symbol": symbol,
        "market_type": market_type,
        "order_flow_available": order_flow_available,
        "order_flow_note": order_flow_note,
        "summary": summary,
    }


# --------------------------------------------------
# RESET ORDER FLOW
# --------------------------------------------------

@app.post("/order-flow/reset/{symbol}", dependencies=WRITE_PROTECTED)
def reset_order_flow(
    symbol: str,
    market_type: str = Query(default="futures"),
):
    try:
        symbol, market_type = validate_instrument(symbol, market_type)

        with order_flow_manager.lock:
            order_flow_manager.reset(
                symbol,
                market_type,
            )

        return {
            "status": "success",
            "message": "Order flow analysis has been reset.",
            "symbol": symbol,
            "market_type": market_type,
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
def evaluate_strategy(request: StrategyEvaluationRequest):
    """
    Dry-run strategy evaluation for a caller-supplied analysis.

    Never saves alerts: eligible alerts are returned with status
    "preview". Alerts are only saved by the live order-flow pipeline.
    """
    try:
        return strategy_integration.evaluate(
            request.to_analysis(),
            persist_alerts=False,
        )

    except ValueError as error:
        raise HTTPException(
            status_code=422,
            detail=str(error),
        )


# --------------------------------------------------
# STRATEGY SIGNAL SCORING
# --------------------------------------------------

@app.post("/strategy/score")
def score_strategy(request: StrategyScoreRequest):
    try:
        return strategy_signal_scorer.evaluate(
            request.to_evaluation()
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


@app.post("/alerts/{alert_id}/acknowledge", dependencies=WRITE_PROTECTED)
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


@app.post("/alerts/test", dependencies=WRITE_PROTECTED)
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
