"""
Elliott Wave Intelligence API (analysis only), mounted at /api/v1/elliott-wave.

Reads are open like the rest of the platform API; state-changing calls
(scan triggers, settings, alert actions) require the API key when write
protection is enabled. No endpoint places, checks or modifies an order.
The whole router answers 503 when TRADEPILOT_ELLIOTT_WAVE=0.
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from services.elliott_wave import ENGINE_VERSION, MODE, alerts, multi_timeframe, scanner, store
from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec
from services.elliott_wave.manifest import manifest_digests, verify_rulebook
from services.elliott_wave.mt5_port import TIMEFRAME_SECONDS
from services.elliott_wave.records import Bar, StreamKey
from services.security import require_api_key


def feature_enabled() -> bool:
    return os.environ.get("TRADEPILOT_ELLIOTT_WAVE", "1").strip().lower() not in ("0", "false", "no", "off")


def require_enabled() -> None:
    if not feature_enabled():
        raise HTTPException(status_code=503, detail="Elliott Wave Intelligence is disabled (TRADEPILOT_ELLIOTT_WAVE=0).")


router = APIRouter(prefix="/api/v1/elliott-wave", tags=["elliott-wave"], dependencies=[Depends(require_enabled)])
WRITE = [Depends(require_api_key)]
PROFILES = ("CLASSIC_PROFILE", "MODERN_PROFILE")


def _tf(timeframe: str) -> str:
    tf = timeframe.upper()
    if tf not in TIMEFRAME_SECONDS:
        raise HTTPException(status_code=422, detail=f"Unsupported timeframe {timeframe!r}.")
    return tf


def _profile(profile: Optional[str]) -> Optional[str]:
    if profile is None:
        return None
    p = profile.upper()
    if not p.endswith("_PROFILE"):
        p += "_PROFILE"
    if p not in PROFILES:
        raise HTTPException(status_code=422, detail="Profile must be CLASSIC or MODERN.")
    return p


# ---------------------------------------------------------------- status

@router.get("/status")
def status() -> Dict[str, Any]:
    sc = scanner.get_scanner()
    try:
        mt5 = sc.port.status()
    except Exception as error:  # pragma: no cover - defensive
        mt5 = {"state": "UNAVAILABLE", "reason": type(error).__name__}
    return {"mode": MODE, "engine_version": ENGINE_VERSION, "feature_enabled": True,
            "scanner_enabled": scanner.scanner_enabled(), "scanner": sc.progress, "mt5": mt5,
            "symbol_select_allowed": sc.port.allow_symbol_select, "manifests": manifest_digests(),
            "broker_clock": (lambda c: c.describe() if c is not None else None)(getattr(sc.port, "broker_clock", None)),
            "rulebook_problems": verify_rulebook(), "config": sc.config.as_dict(),
            "order_functions": "none (read-only port; order_send/order_check/positions_get/orders_get are blocked)"}


# ---------------------------------------------------------------- instruments

class InstrumentPatch(BaseModel):
    excluded: Optional[bool] = None
    priority: Optional[int] = Field(default=None, ge=-100, le=100)


@router.get("/instruments")
def instruments(search: Optional[str] = Query(None, max_length=64), category: Optional[str] = None,
                state: Optional[str] = None, limit: int = Query(100, ge=1, le=1000),
                offset: int = Query(0, ge=0)) -> Dict[str, Any]:
    return store.list_instruments(search, category, state, limit, offset)


@router.get("/instruments/{symbol}")
def instrument(symbol: str) -> Dict[str, Any]:
    row = store.get_instrument(symbol)
    if row is None:
        raise HTTPException(status_code=404, detail="Instrument not discovered.")
    row["streams"] = store.list_streams(symbol=symbol)["items"]
    return row


@router.patch("/instruments/{symbol}", dependencies=WRITE)
def patch_instrument(symbol: str, body: InstrumentPatch) -> Dict[str, Any]:
    if not store.set_instrument_flags(symbol, body.excluded, body.priority):
        raise HTTPException(status_code=404, detail="Instrument not discovered.")
    if body.excluded is True:
        store.set_instrument_state(symbol, "EXCLUDED", "Excluded by operator.")
    elif body.excluded is False:
        store.set_instrument_state(symbol, "ELIGIBLE", "Re-included by operator.")
    return store.get_instrument(symbol)


# ---------------------------------------------------------------- scanner

class ScanRequest(BaseModel):
    discover: bool = True
    full: bool = False


class ScannerConfigBody(BaseModel):
    timeframes: Optional[List[str]] = None
    history_bars: Optional[int] = Field(default=None, ge=50, le=20000)
    min_bars: Optional[int] = Field(default=None, ge=20, le=20000)
    batch_size: Optional[int] = Field(default=None, ge=1, le=500)
    include: Optional[List[str]] = None
    exclude: Optional[List[str]] = None
    categories: Optional[List[str]] = None
    symbol_pause_seconds: Optional[float] = Field(default=None, ge=0, le=10)
    loop_interval_seconds: Optional[float] = Field(default=None, ge=10, le=86400)


@router.get("/scanner/results")
def scanner_results(search: Optional[str] = Query(None, max_length=64), category: Optional[str] = None,
                    timeframe: Optional[str] = None, profile: Optional[str] = None, direction: Optional[str] = None,
                    state: Optional[str] = None, limit: int = Query(100, ge=1, le=1000),
                    offset: int = Query(0, ge=0)) -> Dict[str, Any]:
    prof = _profile(profile) or "CLASSIC_PROFILE"
    tf = _tf(timeframe) if timeframe else None
    instruments_by = {i["symbol"]: i for i in store.list_instruments(search, category, None, 100_000, 0)["items"]}
    rows = []
    for s in store.list_streams(timeframe=tf, limit=1_000_000)["items"]:
        inst = instruments_by.get(s["symbol"])
        if inst is None:
            continue
        summ = ((s.get("summary") or {}).get("profiles") or {}).get(prof) or {}
        if direction and (summ.get("direction") or "").upper() != direction.upper():
            continue
        if state and s["state"] != state and inst["state"] != state:
            continue
        q = s.get("quality") or {}
        rows.append({"symbol": s["symbol"], "category": inst["category"], "instrument_state": inst["state"],
                     "instrument_reason": inst["state_reason"], "timeframe": s["timeframe"], "stream_state": s["state"],
                     "stream_reason": s["reason"], "last_bar": s["last_bar"], "stale": q.get("stale"),
                     "freshness": q.get("freshness"), "lag_bars": q.get("lag_bars"),
                     "quote_age_seconds": q.get("quote_age_seconds"), "time_basis": q.get("time_basis"),
                     "coverage": q.get("coverage"), "last_analysis_at": s["last_analysis_at"],
                     "snapshot_id": s["latest_snapshot_id"], "profile": prof, **{f"count_{k}": v for k, v in summ.items()}})
    # Instruments without any stream still appear (never hidden from coverage).
    streamed = {r["symbol"] for r in rows} | {s["symbol"] for s in store.list_streams(limit=1_000_000)["items"]}
    if not tf and not direction:
        for sym, inst in instruments_by.items():
            if sym not in streamed and (not state or inst["state"] == state):
                rows.append({"symbol": sym, "category": inst["category"], "instrument_state": inst["state"],
                             "instrument_reason": inst["state_reason"], "timeframe": None, "stream_state": None,
                             "profile": prof})
    rows.sort(key=lambda r: (r["symbol"], r["timeframe"] or ""))
    return {"total": len(rows), "items": rows[offset: offset + limit], "limit": limit, "offset": offset,
            "profile": prof}


@router.get("/scanner/coverage")
def scanner_coverage() -> Dict[str, Any]:
    return scanner.coverage()


class QuarantineRelease(BaseModel):
    stream_key: str = Field(min_length=3, max_length=200)
    reason: str = Field(min_length=10, max_length=500)


@router.get("/scanner/quarantine")
def quarantine_list() -> Dict[str, Any]:
    items = store.list_streams(state="QUARANTINED", limit=1000)["items"]
    return {"items": [{"stream_key": s["stream_key"], "symbol": s["symbol"], "timeframe": s["timeframe"],
                       "reason": s["reason"], "updated_at": s.get("updated_at")} for s in items],
            "log": store.get_setting("quarantine_log", []) or []}


@router.post("/scanner/quarantine/release", dependencies=WRITE)
def quarantine_release(body: QuarantineRelease) -> Dict[str, Any]:
    """Operator release (spec C5): the next pass re-analyses as a new revision; old snapshots stay."""
    try:
        return scanner.release_quarantine(body.stream_key, body.reason)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error))


@router.get("/scanner/status")
def scanner_status() -> Dict[str, Any]:
    sc = scanner.get_scanner()
    return {"enabled": scanner.scanner_enabled(), "progress": sc.progress, "runs": store.last_scan_runs(10),
            "states": scanner.TRANSITIONS}


@router.post("/scanner/run", dependencies=WRITE)
async def scanner_run(body: ScanRequest) -> Dict[str, Any]:
    sc = scanner.get_scanner()
    if body.full:
        return await run_in_threadpool(sc.run_full, body.discover)
    disc = await run_in_threadpool(sc.discover) if body.discover else None
    if disc is not None and not disc.get("ok"):
        return {"ok": False, "discovery": disc}
    batch = await run_in_threadpool(sc.run_batch)
    await run_in_threadpool(alerts.deliver_pending)
    return {"ok": True, "discovery": disc, "batch": batch}


@router.get("/scanner/config")
def get_config() -> Dict[str, Any]:
    return scanner.get_scanner().config.as_dict()


@router.put("/scanner/config", dependencies=WRITE)
def put_config(body: ScannerConfigBody) -> Dict[str, Any]:
    sc = scanner.get_scanner()
    merged = sc.config.as_dict()
    merged.update({k: v for k, v in body.model_dump().items() if v is not None})
    try:
        cfg = scanner.ScannerConfig.from_dict(merged)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    store.set_setting("scanner_config", cfg.as_dict())
    sc.config = cfg
    return cfg.as_dict()


# ---------------------------------------------------------------- analysis

@router.get("/analysis/{symbol}/{timeframe}")
def analysis(symbol: str, timeframe: str, snapshot_id: Optional[str] = None, as_of: Optional[int] = None,
             include_chart: bool = True) -> Dict[str, Any]:
    tf = _tf(timeframe)
    snap = store.get_snapshot(snapshot_id) if snapshot_id else store.latest_snapshot(symbol, tf, as_of)
    if snap is None or snap["stream"]["symbol"] != symbol or snap["stream"]["timeframe"] != tf:
        raise HTTPException(status_code=404, detail="No snapshot for this instrument and timeframe yet.")
    if not include_chart:
        snap = {k: v for k, v in snap.items() if k != "chart"}
    return snap


@router.get("/analysis/{symbol}/{timeframe}/history")
def analysis_history(symbol: str, timeframe: str, limit: int = Query(20, ge=1, le=200)) -> Dict[str, Any]:
    return {"items": store.snapshot_history(symbol, _tf(timeframe), limit)}


@router.get("/mtf/{symbol}")
def mtf(symbol: str, profile: Optional[str] = None, as_of: Optional[int] = None) -> Dict[str, Any]:
    prof = _profile(profile) or "CLASSIC_PROFILE"
    snaps = {tf: store.latest_snapshot(symbol, tf, as_of) for tf in multi_timeframe.ORDER}
    now = as_of
    if now is None:
        import time
        now = int(time.time())
    return {"symbol": symbol, "profile": prof, "as_of": as_of,
            "rows": multi_timeframe.matrix(snaps, prof, now),
            "note": "Missing or stale frames are NOT_AVAILABLE/UNKNOWN, never directional evidence."}


class AdhocBar(BaseModel):
    time: int
    open: float
    high: float
    low: float
    close: float
    tick_volume: int = 0


class AdhocRequest(BaseModel):
    symbol: str = Field(min_length=1, max_length=64)
    timeframe: str = "H1"
    tick_size: float = Field(gt=0)
    bars: List[AdhocBar] = Field(min_length=1, max_length=10000)


@router.post("/analysis/adhoc", dependencies=WRITE)
async def adhoc(body: AdhocRequest) -> Dict[str, Any]:
    """Analyse caller-supplied completed bars (HISTORICAL_FIXTURE). Nothing is stored."""
    tf = _tf(body.timeframe)
    sec = TIMEFRAME_SECONDS[tf]
    bars = [Bar(index=i, time=b.time, open=b.open, high=b.high, low=b.low, close=b.close, tick_volume=b.tick_volume,
                available_at=b.time + sec) for i, b in enumerate(sorted(body.bars, key=lambda x: x.time))]
    spec = InstrumentSpec(symbol=body.symbol, tick=body.tick_size)
    return await run_in_threadpool(AnalysisEngine().analyse, StreamKey("ADHOC", body.symbol, tf), spec, bars,
                                   timeframe_seconds=sec, source_kind="HISTORICAL_FIXTURE")


# ---------------------------------------------------------------- scenarios

@router.get("/scenarios")
def scenarios(symbol: Optional[str] = None, timeframe: Optional[str] = None, profile: Optional[str] = None,
              limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)) -> Dict[str, Any]:
    return store.list_scenarios(symbol, _tf(timeframe) if timeframe else None, _profile(profile), limit, offset)


@router.get("/scenarios/{scenario_id}/revisions")
def scenario_revisions(scenario_id: str) -> Dict[str, Any]:
    items = store.scenario_revisions(scenario_id)
    if not items:
        raise HTTPException(status_code=404, detail="Unknown scenario.")
    return {"scenario_id": scenario_id, "items": items}


# ---------------------------------------------------------------- alerts

class AlertIds(BaseModel):
    ids: List[int] = Field(min_length=1, max_length=1000)


class SnoozeBody(AlertIds):
    minutes: int = Field(ge=1, le=10080)


class PrefsBody(BaseModel):
    scope: str = Field(default="global", max_length=100)
    prefs: Dict[str, Any]


@router.get("/alerts")
def alert_feed(category: Optional[str] = None, symbol: Optional[str] = None, timeframe: Optional[str] = None,
               state: Optional[str] = None, unread_only: bool = False, include_preview: bool = True,
               limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), active_only: bool = True,
               priority_max: Optional[int] = Query(None, ge=1, le=3)) -> Dict[str, Any]:
    if category and category not in alerts.CATEGORIES:
        raise HTTPException(status_code=422, detail="Unknown category.")
    if state and state not in alerts.STATES:
        raise HTTPException(status_code=422, detail="Unknown alert state.")
    return alerts.feed(category, symbol, timeframe, state, unread_only, include_preview, limit, offset,
                       active_only=active_only, priority_max=priority_max)


@router.get("/alerts/{alert_id}/audit")
def alert_audit(alert_id: int) -> Dict[str, Any]:
    return {"alert_id": alert_id, "trail": alerts.audit_trail(alert_id)}


@router.post("/alerts/read", dependencies=WRITE)
def alerts_read(body: AlertIds) -> Dict[str, int]:
    return {"updated": alerts.mark_read(body.ids)}


@router.post("/alerts/acknowledge", dependencies=WRITE)
def alerts_ack(body: AlertIds) -> Dict[str, int]:
    return {"updated": alerts.acknowledge(body.ids)}


@router.post("/alerts/snooze", dependencies=WRITE)
def alerts_snooze(body: SnoozeBody) -> Dict[str, int]:
    return {"updated": alerts.snooze(body.ids, body.minutes)}


@router.post("/alerts/resolve", dependencies=WRITE)
def alerts_resolve(body: AlertIds) -> Dict[str, int]:
    return {"updated": alerts.resolve(body.ids)}


@router.get("/alerts/preferences")
def get_prefs() -> Dict[str, Any]:
    return alerts.list_prefs()


@router.put("/alerts/preferences", dependencies=WRITE)
def put_prefs(body: PrefsBody) -> Dict[str, Any]:
    try:
        return alerts.set_prefs(body.scope, body.prefs)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get("/alerts/delivery")
def alert_delivery() -> Dict[str, Any]:
    return alerts.delivery_diagnostics()


# ---------------------------------------------------------------- diagnostics

@router.get("/diagnostics")
def diagnostics() -> Dict[str, Any]:
    problem_streams = [s for s in store.list_streams(limit=1_000_000)["items"]
                       if s["state"] not in ("ANALYSED",)][:200]
    return {"coverage": scanner.coverage(), "instrument_events": store.instrument_events(100),
            "problem_streams": problem_streams, "scan_runs": store.last_scan_runs(10),
            "alias_conflicts": store.get_setting("alias_conflicts", {}),
            "alert_delivery": alerts.delivery_diagnostics(), "rulebook_problems": verify_rulebook(),
            "limitations": [
                "Diagram-level PDF verification was not possible in this build environment (text only).",
                "Evidence scores are diagnostics, not probabilities; no calibration release exists.",
                "Market sessions/holidays are not modelled; horizons use bar counts.",
                "Depth-1 child verification; deeper structure is reported as PENDING/UNCERTAIN.",
            ]}
