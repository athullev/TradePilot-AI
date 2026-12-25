"""
Multi-crypto data engine API (read-only), mounted at /api/v1/crypto/data.

Health, stream state, candles, spread samples and events, all keyed by the stable instrument ID.
There is no endpoint that triggers collection: collection runs only in the operator runner
(``services.crypto_data.run``), so no API call can contact the terminal. No endpoint selects a
symbol or places, checks or modifies an order.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query

from services.crypto_data import store
from services.crypto_data.engine import TIMEFRAMES

router = APIRouter(prefix="/api/v1/crypto/data", tags=["crypto-data"])


@router.get("/health")
def all_health(status: Optional[str] = None):
    items = store.all_health()
    if status:
        items = [h for h in items if h["status"] == status.upper()]
    by_status = {}
    for h in store.all_health():
        by_status[h["status"]] = by_status.get(h["status"], 0) + 1
    return {"total": len(items), "by_status": by_status, "items": items}


@router.get("/quality")
def quality():
    """Data-quality summary per instrument: status, score, weakest stream and per-timeframe scores."""
    items = []
    for h in store.all_health():
        streams = h["detail"].get("streams", {})
        items.append({"instrument_id": h["instrument_id"], "symbol": h["symbol"], "status": h["status"],
                      "score": h["score"], "minimum_stream_score": h["detail"].get("minimum_stream_score"),
                      "spread_status": (h["detail"].get("spread") or {}).get("status"),
                      "timeframes": {tf: {"status": s["status"], "score": s["score"]} for tf, s in streams.items()},
                      "updated_at": h["updated_at"]})
    return {"total": len(items), "items": items}


@router.get("/events")
def all_events(kind: Optional[str] = None, limit: int = Query(200, ge=1, le=5000)):
    return {"items": store.events(kind=kind, limit=limit)}


def _known(instrument_id: str):
    health = store.get_health(instrument_id)
    if health is None:
        raise HTTPException(status_code=404, detail=f"No data-engine record for {instrument_id}.")
    return health


@router.get("/{instrument_id}/health")
def instrument_health(instrument_id: str):
    return {**_known(instrument_id), "streams": store.streams(instrument_id)}


@router.get("/{instrument_id}/streams/{timeframe}")
def instrument_stream(instrument_id: str, timeframe: str):
    _known(instrument_id)
    tf = timeframe.upper()
    if tf not in TIMEFRAMES:
        raise HTTPException(status_code=422, detail=f"Unsupported timeframe {timeframe}; use one of {list(TIMEFRAMES)}.")
    s = store.get_stream(instrument_id, tf)
    if s is None:
        raise HTTPException(status_code=404, detail=f"No {tf} stream for {instrument_id}.")
    return s


@router.get("/{instrument_id}/candles")
def instrument_candles(instrument_id: str, timeframe: str = Query(...), limit: int = Query(500, ge=1, le=10000)):
    health = _known(instrument_id)
    tf = timeframe.upper()
    if tf not in TIMEFRAMES:
        raise HTTPException(status_code=422, detail=f"Unsupported timeframe {timeframe}; use one of {list(TIMEFRAMES)}.")
    return {"instrument_id": instrument_id, "symbol": health["symbol"], "timeframe": tf,
            "items": store.candles(instrument_id, tf, limit)}


@router.get("/{instrument_id}/spreads")
def instrument_spreads(instrument_id: str, limit: int = Query(200, ge=1, le=2000)):
    health = _known(instrument_id)
    return {"instrument_id": instrument_id, "symbol": health["symbol"], "items": store.spreads(instrument_id, limit)}


@router.get("/{instrument_id}/events")
def instrument_events(instrument_id: str, limit: int = Query(200, ge=1, le=5000)):
    _known(instrument_id)
    return {"items": store.events(instrument_id=instrument_id, limit=limit)}
