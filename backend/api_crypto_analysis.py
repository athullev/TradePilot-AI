"""
Multi-instrument crypto Elliott analysis API (read-only), mounted at /api/v1/crypto/analysis.

Every response is keyed by the stable instrument ID and carries the exact broker symbol. GET only:
no endpoint runs analysis, collects data, contacts the terminal, or places, checks or modifies an
order (analysis runs only in ``services.elliott_wave.run_crypto_analysis``). Reads never create a
database file. The whole router answers 503 when TRADEPILOT_ELLIOTT_WAVE=0, like the Elliott API.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from api_elliott_wave import require_enabled
from services.crypto_data import store as data_store
from services.crypto_registry import registry as crypto_registry
from services.elliott_wave import alerts, crypto_store, store
from services.elliott_wave.crypto_analysis import ANALYSIS_TIMEFRAMES, mtf_summary

router = APIRouter(prefix="/api/v1/crypto/analysis", tags=["crypto-analysis"], dependencies=[Depends(require_enabled)])
PROFILES = ("CLASSIC_PROFILE", "MODERN_PROFILE")
FASTEST_FIRST = tuple(reversed(ANALYSIS_TIMEFRAMES))


def _tf(timeframe: str) -> str:
    tf = timeframe.upper()
    if tf not in ANALYSIS_TIMEFRAMES:
        raise HTTPException(status_code=422, detail=f"Unsupported timeframe {timeframe}; use one of "
                                                    f"{list(ANALYSIS_TIMEFRAMES)}.")
    return tf


def _profile(profile: str) -> str:
    if profile not in PROFILES:
        raise HTTPException(status_code=422, detail=f"Unknown profile {profile}; use one of {list(PROFILES)}.")
    return profile


def _instrument(instrument_id: str) -> Dict[str, Any]:
    inst = crypto_registry.get_instrument(instrument_id)
    if inst is None:
        raise HTTPException(status_code=404, detail=f"Unknown instrument {instrument_id}.")
    return inst


def _latest_candle(iid: str) -> Optional[Dict[str, Any]]:
    for tf in FASTEST_FIRST:
        rows = data_store.candles(iid, tf, 1)
        if rows:
            c = rows[-1]
            ds = data_store.get_stream(iid, tf) or {}
            return {"timeframe": tf, "time": c["time"], "open": c["open"], "high": c["high"], "low": c["low"],
                    "close": c["close"], "freshness": (ds.get("metrics") or {}).get("freshness"),
                    "last_close_age_seconds": (ds.get("metrics") or {}).get("last_close_age_seconds")}
    return None


def _row(s: Dict[str, Any], profile: str) -> Dict[str, Any]:
    prof = ((s.get("summary") or {}).get("profiles") or {}).get(profile) or {}
    inv = (prof.get("invalidation_levels") or [None])[0]
    return {"instrument_id": s["instrument_id"], "symbol": s["symbol"], "category": s.get("category"),
            "timeframe": s["timeframe"], "status": s["status"], "reason": s.get("reason"),
            "actionable": s["actionable"], "data_status": s.get("data_status"), "data_score": s.get("data_score"),
            "candle_time": s.get("last_bar_time"), "knowledge_time": s.get("knowledge_time"),
            "updated_at": s.get("updated_at"), "snapshot_id": s.get("latest_snapshot_id"), "profile": profile,
            "count_status": prof.get("status"), "count": prof.get("count"), "structure": prof.get("structure"),
            "direction": prof.get("direction"), "position": prof.get("position"),
            "alternatives": prof.get("alternatives") or [], "confidence": prof.get("confidence"),
            "invalidation": inv}


@router.get("/overview")
def overview(profile: str = "CLASSIC_PROFILE", reference_timeframe: str = "H1"):
    profile, ref = _profile(profile), _tf(reference_timeframe)
    items = []
    for inst in crypto_registry.list_instruments(limit=2000)["items"]:
        iid = inst["instrument_id"]
        health = data_store.get_health(iid)
        streams = {s["timeframe"]: s for s in crypto_store.list_streams(instrument_id=iid)}
        ref_row = _row(streams[ref], profile) if ref in streams else None
        items.append({
            "instrument_id": iid, "symbol": inst["symbol"], "description": inst.get("description"),
            "classification": inst["classification"], "active": inst["active"],
            "analysis_enabled": inst["analysis_enabled"], "selection_status": inst["selection_status"],
            "health": None if health is None else {"status": health["status"], "score": health["score"]},
            "latest_candle": _latest_candle(iid),
            "timeframes_available": inst["timeframes"].get("verified", []),
            "analysis": {tf: streams[tf]["status"] if tf in streams else None for tf in ANALYSIS_TIMEFRAMES},
            "reference_timeframe": ref, "latest_scenario": ref_row})
    return {"total": len(items), "profile": profile, "items": items}


@router.get("/scanner")
def scanner(timeframe: Optional[str] = None, search: Optional[str] = None, status: Optional[str] = None,
            profile: str = "CLASSIC_PROFILE", actionable: Optional[bool] = None, direction: Optional[str] = None,
            limit: int = Query(200, ge=1, le=2000), offset: int = Query(0, ge=0)):
    profile = _profile(profile)
    rows = [_row(s, profile) for s in crypto_store.list_streams(timeframe=_tf(timeframe) if timeframe else None,
                                                                status=status.upper() if status else None)]
    if search:
        q = search.lower()
        rows = [r for r in rows if q in r["symbol"].lower() or q in r["instrument_id"].lower()]
    if actionable is not None:
        rows = [r for r in rows if r["actionable"] == actionable]
    if direction:
        rows = [r for r in rows if (r["direction"] or "").upper() == direction.upper()]
    order = {tf: i for i, tf in enumerate(ANALYSIS_TIMEFRAMES)}
    rows.sort(key=lambda r: (r["symbol"], r["instrument_id"], order[r["timeframe"]]))
    return {"total": len(rows), "items": rows[offset:offset + limit]}


@router.get("/events")
def all_events(kind: Optional[str] = None, limit: int = Query(200, ge=1, le=5000)):
    return {"items": crypto_store.events(kind=kind, limit=limit)}


@router.get("/{instrument_id}")
def detail(instrument_id: str, profile: str = "CLASSIC_PROFILE"):
    inst = _instrument(instrument_id)
    profile = _profile(profile)
    return {"instrument": inst, "health": data_store.get_health(instrument_id),
            "data_streams": data_store.streams(instrument_id),
            "analysis": [_row(s, profile) for s in crypto_store.list_streams(instrument_id=instrument_id)],
            "mtf": mtf_summary(instrument_id, profile)}


@router.get("/{instrument_id}/mtf")
def mtf(instrument_id: str, profile: str = "CLASSIC_PROFILE"):
    _instrument(instrument_id)
    return mtf_summary(instrument_id, _profile(profile))


@router.get("/{instrument_id}/{timeframe}/snapshot")
def latest(instrument_id: str, timeframe: str):
    _instrument(instrument_id)
    tf = _tf(timeframe)
    s = crypto_store.get_stream(instrument_id, tf)
    snap = crypto_store.get_snapshot(s["latest_snapshot_id"], instrument_id) if s and s.get("latest_snapshot_id") \
        else None
    if snap is None:
        raise HTTPException(status_code=404, detail=f"No analysis snapshot for {instrument_id} {tf}.")
    return snap


@router.get("/{instrument_id}/{timeframe}/history")
def history(instrument_id: str, timeframe: str, limit: int = Query(50, ge=1, le=500)):
    _instrument(instrument_id)
    return {"items": crypto_store.snapshot_history(instrument_id, _tf(timeframe), limit)}


@router.get("/{instrument_id}/scenarios")
def scenarios(instrument_id: str, timeframe: Optional[str] = None, scenario_id: Optional[str] = None,
              limit: int = Query(200, ge=1, le=2000)):
    _instrument(instrument_id)
    return {"items": crypto_store.scenarios(instrument_id, _tf(timeframe) if timeframe else None, scenario_id, limit)}


@router.get("/{instrument_id}/alerts")
def instrument_alerts(instrument_id: str, limit: int = Query(100, ge=1, le=1000), include_inactive: bool = True):
    _instrument(instrument_id)
    if not store.db_path().exists():
        return {"total": 0, "items": []}
    feed = alerts.feed(instrument_id=instrument_id, active_only=not include_inactive, limit=limit)
    return {"total": feed["total"], "items": feed["items"]}


@router.get("/{instrument_id}/events")
def instrument_events(instrument_id: str, timeframe: Optional[str] = None, limit: int = Query(200, ge=1, le=5000)):
    _instrument(instrument_id)
    return {"items": crypto_store.events(instrument_id=instrument_id, timeframe=_tf(timeframe) if timeframe else None,
                                         limit=limit)}
