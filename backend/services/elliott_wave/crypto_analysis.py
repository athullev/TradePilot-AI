"""
Multi-instrument crypto Elliott Wave analysis (Crypto Expansion, Slice 3).

This module does NOT contain a second Elliott engine. For every eligible crypto instrument and
timeframe it feeds completed candles from the multi-crypto data engine's store
(``crypto_market_data.db``) into the existing, validated ``AnalysisEngine`` (both profiles, the
rulebooks, validation gates, Fibonacci evidence, degree hierarchy, disputed handling and explanations
unchanged), then stores the result in instrument-keyed tables (``crypto_store``) and routes alert events
through the existing alert pipeline (dedupe, cooldown, baseline, audit trail, outbox).

Isolation
---------
* The stream key is ``StreamKey("CRYPTO", <exact symbol>, <tf>, "BID", <instrument ID>)``. The engine
  derives its stream ID, and therefore every pivot, count and scenario ID, from that key, so no two
  instruments can share an identifier even with identical symbols or prices.
* Candles are read only by instrument ID and timeframe. Higher-timeframe context is taken only from
  the SAME instrument's snapshots known at the decision time.
* Alert condition keys are prefixed with the instrument ID and every alert row carries it.

No look-ahead
-------------
Every bar is admitted with ``available_at = open + timeframe`` (its close) and the engine runs with
``as_of`` = the last bar's close, so only completed bars known at that time enter the analysis.
Higher-timeframe snapshots are eligible only if their knowledge time and source end are <= as_of.

Window anchoring
----------------
The engine identifies pivots by their index within the analysed window. A window that slides one
bar per cycle would rename every pivot each bar. The analysed window therefore starts at an anchor
that moves only in steps of ``anchor_step_bars`` (window length between ``window_bars`` and
``window_bars + anchor_step_bars``), so identifiers and alert deduplication stay stable between steps,
and a given ``as_of`` always yields the same window (reproducible).

Data-quality gate (from the data engine's stream status)
--------------------------------------------------------
* NOT_COLLECTED / SELECTION_REQUIRED / no stream          -> NOT_ANALYSED or DATA_UNAVAILABLE
* NO_DATA / ERROR                                         -> DATA_UNAVAILABLE (previous snapshot kept)
* DEGRADED with score below ``min_quality_score``         -> QUALITY_REJECTED (no analysis, event)
* fewer than ``min_bars`` stored candles                  -> INSUFFICIENT_DATA (no wave count)
* STALE / STALE_UNCONFIRMED / INSUFFICIENT_HISTORY        -> analysed, NOT actionable (no alerts)
* HEALTHY / RECOVERED / MARKET_CLOSED / DEGRADED >= min   -> analysed and actionable
The engine's own INSUFFICIENT_DATA result is never actionable either. Alerts are analytical only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time as _time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from services.crypto_data import store as data_store
from services.crypto_registry import registry as crypto_registry

from . import alerts, crypto_store, multi_timeframe
from .engine import SOURCE_KINDS, AnalysisEngine, InstrumentSpec
from .records import Bar, StreamKey

logger = logging.getLogger(__name__)

ANALYSIS_TIMEFRAMES = ("D1", "H4", "H1", "M30", "M15", "M5", "M1")       # slow to fast: context first
TIMEFRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
BROKER = "CRYPTO"
CATEGORY = "CRYPTO"

# Analysis statuses.
ANALYSED, NOT_ACTIONABLE, UNCHANGED = "ANALYSED", "ANALYSED_NOT_ACTIONABLE", "UNCHANGED"
INSUFFICIENT_DATA, QUALITY_REJECTED, DATA_UNAVAILABLE = "INSUFFICIENT_DATA", "QUALITY_REJECTED", "DATA_UNAVAILABLE"
NOT_ANALYSED, ERROR = "NOT_ANALYSED", "ERROR"
ACCEPTED_DATA = frozenset({"HEALTHY", "RECOVERED", "MARKET_CLOSED"})
NOT_ACTIONABLE_DATA = frozenset({"STALE", "STALE_UNCONFIRMED", "INSUFFICIENT_HISTORY"})
UNAVAILABLE_DATA = frozenset({"NO_DATA", "ERROR"})
STOPPED_DATA = frozenset({"NOT_COLLECTED", "SELECTION_REQUIRED"})


@dataclass
class CryptoAnalysisConfig:
    timeframes: Tuple[str, ...] = ANALYSIS_TIMEFRAMES
    window_bars: int = 500
    anchor_step_bars: int = 250
    min_bars: int = 120                 # same minimum as the Elliott scanner
    min_quality_score: float = 80.0
    emit_alerts: bool = True
    source_kind: str = "MT5_LIVE"       # what the data engine stored; tests use SYNTHETIC_TEST

    def __post_init__(self) -> None:
        unknown = [tf for tf in self.timeframes if tf not in TIMEFRAME_SECONDS]
        if unknown:
            raise ValueError(f"Unsupported timeframes: {unknown}")
        if self.source_kind not in SOURCE_KINDS:
            raise ValueError(f"Unknown source kind {self.source_kind!r}.")
        if self.min_bars < 20 or self.window_bars < self.min_bars or self.anchor_step_bars < 1:
            raise ValueError("Require min_bars >= 20, window_bars >= min_bars and anchor_step_bars >= 1.")


def _h(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def _iso(ts: Optional[float]) -> Optional[str]:
    return None if ts is None else datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")


def anchored_window(times: Sequence[int], seconds: int, window_bars: int, step_bars: int) -> int:
    """Start time of the analysed window for candles ``times`` (sorted). Moves only in whole steps."""
    last = times[-1]
    step = step_bars * seconds
    anchor = ((last - window_bars * seconds) // step) * step
    return max(times[0], anchor)


def analysis_digest(snap: Dict[str, Any]) -> str:
    """Digest of the analysis content that matters (counts, stages, lifecycles, scenarios, statuses)."""
    parts = []
    for pname in sorted(snap["profiles"]):
        prof = snap["profiles"][pname]
        cands = ([prof["primary"]] if prof.get("primary") else []) + list(prof.get("alternates", []))
        parts.append((pname, prof["status"],
                      [(c["id"], c["stage"], c["lifecycle"], c["certainty"], tuple(l["time"] for l in c["labels"]))
                       for c in cands],
                      [(s["scenario_id"], s["status"], s["revision_digest"]) for s in prof.get("scenarios", [])],
                      [c["id"] for c in prof.get("invalidated", [])]))
    return hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:24]


def analysis_record(snap: Dict[str, Any], inst: Dict[str, Any], data_stream: Dict[str, Any], status: str,
                    actionable: bool, reason: Optional[str], analysed_at: float) -> Dict[str, Any]:
    """The per-analysis record required by Slice 3, derived only from the engine's own output."""
    profiles = {}
    for pname, prof in snap["profiles"].items():
        p = prof.get("primary")
        scen = (prof.get("scenarios") or [None])[0]
        profiles[pname] = {
            "status": prof["status"], "status_reason": prof.get("status_reason"),
            "count": None if p is None else {"template": p["template"], "name": p["name"], "family": p["family"],
                                             "id": p["id"]},
            "degree": None if p is None else p["degree"],
            "position": None if p is None else {
                "stage": p["stage"], "expected_legs": p["expected_legs"],
                "last_label": p["labels"][-1]["label"] if p["labels"] else None,
                "next_labels": p.get("next_labels"), "lifecycle": p["lifecycle"]},
            "structure": None if p is None else ("CONFIRMED" if p["lifecycle"] == "COMPLETED" else "PROVISIONAL"),
            "certainty": None if p is None else p["certainty"],
            "direction": scen and scen["bias"],
            "primary_scenario": None if scen is None else {"scenario_id": scen["scenario_id"], "role": scen["role"],
                                                           "status": scen["status"], "bias": scen["bias"]},
            "alternatives": [{"template": a["template"], "name": a["name"], "stage": a["stage"],
                              "expected_legs": a["expected_legs"], "lifecycle": a["lifecycle"], "id": a["id"],
                              "score": a["rank"].get("score")} for a in prof.get("alternates", [])],
            "alternative_scenarios": [{"scenario_id": s["scenario_id"], "role": s["role"], "bias": s["bias"],
                                       "status": s["status"]} for s in (prof.get("scenarios") or [])[1:]],
            "invalidation_levels": [] if p is None else [
                {"rule_id": i["rule_id"], "level": i["level"], "side": i["side"], "basis": i.get("basis"),
                 "reason": i.get("reason")} for i in p.get("invalidations", []) if i.get("level") is not None],
            "confidence": None if p is None else {
                "score": p["rank"].get("score"), "coverage": p["rank"].get("coverage"),
                "dominant": prof["dominance"].get("dominant", False), "dominance_reason": prof["dominance"].get("reason"),
                "ranking_policy": p["rank"].get("policy"), "evidence": [p["id"]] + [
                    f.get("rule_id") for f in (p.get("findings") or [])[:10] if isinstance(f, dict) and f.get("rule_id")]},
            "higher_timeframe_links": prof.get("alignment_links", []),
        }
    metrics = data_stream.get("metrics") or {}
    return {
        "instrument_id": inst["instrument_id"], "symbol": inst["symbol"], "category": CATEGORY,
        "classification": inst.get("classification"), "timeframe": snap["stream"]["timeframe"],
        "analysed_at": _iso(analysed_at), "candle_time": snap.get("source_end"),
        "knowledge_time": snap.get("knowledge_time"), "bar_count": snap.get("bar_count"),
        "window_start": snap.get("source_start"),
        "data_freshness": {"freshness": metrics.get("freshness"), "last_close_age_seconds":
                           metrics.get("last_close_age_seconds"), "data_status": data_stream.get("status")},
        "data_quality": {"status": data_stream.get("status"), "score": data_stream.get("score")},
        "analysis_status": status, "actionable": actionable, "reason": reason,
        "engine_version": snap["engine_version"], "snapshot_id": snap["snapshot_id"], "profiles": profiles,
    }


def scenario_update(prior: Optional[Dict[str, Any]], snap: Dict[str, Any]) -> Dict[str, Any]:
    """Scenario progression between two snapshots of one stream: created, retired, status changes, revisions
    and counts newly invalidated (with the rule that broke them). Empty when nothing changed."""
    out: Dict[str, Any] = {}
    for pname, prof in snap["profiles"].items():
        old = ((prior or {}).get("profiles") or {}).get(pname) or {}
        o = {s["scenario_id"]: s for s in old.get("scenarios", [])}
        n = {s["scenario_id"]: s for s in prof.get("scenarios", [])}
        old_inv = {c["id"] for c in old.get("invalidated", [])}
        d = {"created": sorted(set(n) - set(o)), "retired": sorted(set(o) - set(n)),
             "status_changed": [{"scenario_id": k, "from": o[k]["status"], "to": n[k]["status"]}
                                for k in sorted(set(o) & set(n)) if o[k]["status"] != n[k]["status"]],
             "revised": [k for k in sorted(set(o) & set(n)) if o[k]["revision_digest"] != n[k]["revision_digest"]
                         and o[k]["status"] == n[k]["status"]],
             "counts_invalidated": [{"count_id": c["id"], "template": c["template"],
                                     "rule_id": (c.get("invalidated_by") or {}).get("rule_id")}
                                    for c in prof.get("invalidated", []) if c["id"] not in old_inv]
             if prior is not None else []}
        if any(d.values()):
            out[pname] = d
    return out


class CryptoElliottAnalyzer:
    def __init__(self, engine: Optional[AnalysisEngine] = None, config: Optional[CryptoAnalysisConfig] = None,
                 clock: Callable[[], float] = _time.time):
        self.engine = engine or AnalysisEngine()
        self.config = config or CryptoAnalysisConfig()
        self.clock = clock

    # ---------------- cycle ----------------

    def run_cycle(self) -> Dict[str, Any]:
        now = float(self.clock())
        page = crypto_registry.list_instruments(limit=2000)
        items = list(page["items"])
        for offset in range(2000, page["total"], 2000):
            items += crypto_registry.list_instruments(limit=2000, offset=offset)["items"]
        results: Dict[str, Dict[str, Any]] = {}
        by_status: Dict[str, int] = {}
        for inst in items:
            try:
                results[inst["instrument_id"]] = self.analyse_instrument(inst, now)
            except Exception as error:          # isolation: one instrument never stops the others
                logger.exception("Crypto analysis: %s failed", inst.get("symbol"))
                crypto_store.add_event(inst["instrument_id"], inst["symbol"], None, "ANALYSIS_ERROR",
                                       {"error": f"{type(error).__name__}: {str(error)[:200]}"})
                results[inst["instrument_id"]] = {tf: ERROR for tf in self.config.timeframes}
            for st in results[inst["instrument_id"]].values():
                by_status[st] = by_status.get(st, 0) + 1
        return {"at": now, "instruments": len(results), "streams_by_status": by_status, "results": results}

    # ---------------- instrument ----------------

    def eligibility(self, inst: Dict[str, Any]) -> Optional[str]:
        """None if the instrument may be analysed, else the reason it is not."""
        if not inst["active"]:
            return f"Inactive: {inst.get('status_reason') or 'removed from the broker list'}"
        if inst["classification"] not in ("CONFIRMED", "PROBABLE"):
            return f"Classification {inst['classification']}: {inst.get('classification_reason') or ''}".strip()
        if not inst["analysis_enabled"]:
            return "Analysis is disabled for this instrument."
        if inst["selection_status"] == crypto_registry.DISCOVERED_NOT_SELECTED:
            return "Hidden symbol: no candles until symbol selection is separately approved."
        if not (inst["contract"].get("trade_tick_size") or inst["contract"].get("point")):
            return "No tick size in the contract metadata."
        return None

    def analyse_instrument(self, inst: Dict[str, Any], now: float) -> Dict[str, str]:
        iid, symbol = inst["instrument_id"], inst["symbol"]
        why_not = self.eligibility(inst)
        out: Dict[str, str] = {}
        if why_not is not None:
            for tf in self.config.timeframes:
                prev = crypto_store.get_stream(iid, tf)
                if prev is None or prev["status"] != NOT_ANALYSED:
                    crypto_store.upsert_stream(iid, tf, symbol, category=CATEGORY, status=NOT_ANALYSED,
                                               reason=why_not, actionable=False)
                    if prev is not None:
                        crypto_store.add_event(iid, symbol, tf, "ANALYSIS_STOPPED", {"reason": why_not})
                out[tf] = NOT_ANALYSED
            return out
        spec = InstrumentSpec(symbol=symbol, tick=float(inst["contract"].get("trade_tick_size")
                                                         or inst["contract"]["point"]),
                              point=inst["contract"].get("point"), digits=inst["contract"].get("digits"),
                              broker=BROKER, price_basis="BID", contract_version=iid, category=CATEGORY)
        published: Dict[str, Dict[str, Any]] = {}
        for tf in self.config.timeframes:
            try:
                out[tf] = self.analyse_stream(inst, spec, tf, now, published)
            except Exception as error:
                logger.exception("Crypto analysis: %s %s failed", symbol, tf)
                msg = f"{type(error).__name__}: {str(error)[:200]}"
                crypto_store.upsert_stream(iid, tf, symbol, category=CATEGORY, status=ERROR, reason=msg,
                                           actionable=False)
                crypto_store.add_event(iid, symbol, tf, "ANALYSIS_ERROR", {"error": msg})
                out[tf] = ERROR
        return out

    # ---------------- stream ----------------

    def _set(self, inst: Dict[str, Any], tf: str, status: str, reason: Optional[str], prev: Optional[Dict[str, Any]],
             event: Optional[str] = None, **fields: Any) -> str:
        crypto_store.upsert_stream(inst["instrument_id"], tf, inst["symbol"], category=CATEGORY, status=status,
                                   reason=reason, **fields)
        if event and (prev is None or prev["status"] != status):
            crypto_store.add_event(inst["instrument_id"], inst["symbol"], tf, event, {"status": status,
                                                                                    "reason": reason})
        return status

    def analyse_stream(self, inst: Dict[str, Any], spec: InstrumentSpec, tf: str, now: float,
                       published: Dict[str, Dict[str, Any]]) -> str:
        cfg = self.config
        iid, symbol = inst["instrument_id"], inst["symbol"]
        seconds = TIMEFRAME_SECONDS[tf]
        prev = crypto_store.get_stream(iid, tf)
        if prev and prev["status"] == NOT_ANALYSED:
            crypto_store.add_event(iid, symbol, tf, "ANALYSIS_RESUMED", {"after": prev.get("reason")})
        ds = data_store.get_stream(iid, tf)
        if ds is None:
            return self._set(inst, tf, DATA_UNAVAILABLE, "No data-engine stream for this instrument and timeframe.",
                             prev, actionable=False)
        data_fields = {"data_status": ds["status"], "data_score": ds.get("score")}
        if ds["status"] in STOPPED_DATA:
            return self._set(inst, tf, NOT_ANALYSED, f"Data engine status {ds['status']}.", prev, actionable=False,
                             **data_fields)
        if ds["status"] in UNAVAILABLE_DATA:
            return self._set(inst, tf, DATA_UNAVAILABLE, f"Data engine status {ds['status']}; the previous "
                                                         "snapshot (if any) stays published.", prev,
                             event="DATA_UNAVAILABLE", actionable=False, **data_fields)
        if ds["status"] == "DEGRADED" and (ds.get("score") is None or ds["score"] < cfg.min_quality_score):
            return self._set(inst, tf, QUALITY_REJECTED,
                             f"Data quality {ds.get('score')} below {cfg.min_quality_score} "
                             f"({', '.join(r['code'] for r in ds.get('reasons', []))}).", prev,
                             event="DATA_QUALITY_REJECTED", actionable=False, **data_fields)

        candles = data_store.candles(iid, tf, cfg.window_bars + cfg.anchor_step_bars)
        if len(candles) < cfg.min_bars:
            return self._set(inst, tf, INSUFFICIENT_DATA, f"{len(candles)} completed candles < minimum {cfg.min_bars}; "
                                                          "no wave count is produced.", prev,
                             event="INSUFFICIENT_DATA", actionable=False,
                             last_bar_time=candles[-1]["time"] if candles else None, **data_fields)
        if any(c["instrument_id"] != iid or c["timeframe"] != tf for c in candles):
            raise RuntimeError("Candle isolation violated: a candle of another instrument or timeframe was read.")
        times = [c["time"] for c in candles]
        start = anchored_window(times, seconds, cfg.window_bars, cfg.anchor_step_bars)
        window = [c for c in candles if c["time"] >= start]
        last_time = window[-1]["time"]

        actionable = ds["status"] in ACCEPTED_DATA or ds["status"] == "DEGRADED"
        reason = None if actionable else f"Data engine status {ds['status']}: analysis shown, not actionable."
        if prev and prev.get("last_bar_time") == last_time and prev.get("window_start") == start \
                and prev["status"] in (ANALYSED, NOT_ACTIONABLE, UNCHANGED) and prev.get("latest_snapshot_id") \
                and prev.get("data_status") == ds["status"]:
            snap = crypto_store.get_snapshot(prev["latest_snapshot_id"], iid)
            if snap is not None:
                published[tf] = snap
            return self._set(inst, tf, UNCHANGED, "No newly completed candle since the last analysis.", prev,
                             actionable=prev["actionable"], **data_fields)

        bars = [Bar(index=i, time=c["time"], open=c["open"], high=c["high"], low=c["low"], close=c["close"],
                    tick_volume=c.get("tick_volume") or 0, spread_points=c.get("spread"),
                    available_at=c["time"] + seconds, final=True) for i, c in enumerate(window)]
        as_of = bars[-1].available_at
        higher: Dict[str, Dict[str, Any]] = {}
        for htf in multi_timeframe.higher_frames(tf):
            if htf not in cfg.timeframes:
                continue
            cand = published.get(htf)
            if cand is None or (cand.get("knowledge_time") or 0) > as_of or (cand.get("source_end") or 0) > as_of:
                cand = crypto_store.latest_snapshot(iid, htf, as_of=as_of)
            if cand is not None:
                higher[htf] = cand
        metrics = ds.get("metrics") or {}
        expected = (metrics.get("stored") or len(candles)) + (metrics.get("gaps") or {}).get("missing_bars", 0)
        bad = (metrics.get("gaps") or {}).get("missing_bars", 0) + (metrics.get("issues") or {}).get("invalid_ohlc", 0)
        quality = {"source": "crypto_data engine", "status": ds["status"], "score": ds.get("score"),
                   "clean_ratio": (1 - bad / expected) if expected else None, "freshness": metrics.get("freshness")}
        snap = self.engine.analyse(StreamKey(BROKER, symbol, tf, "BID", iid), spec, bars, as_of=as_of,
                                   timeframe_seconds=seconds, source_kind=cfg.source_kind, time_basis="UTC",
                                   quality=quality, higher_snapshots=higher or None)
        snap["stream"]["instrument_id"] = iid
        engine_insufficient = all(p["status"] == INSUFFICIENT_DATA for p in snap["profiles"].values())
        if engine_insufficient:
            status, actionable = INSUFFICIENT_DATA, False
            reason = "The engine found too few confirmed pivots for a wave count."
        else:
            status = ANALYSED if actionable else NOT_ACTIONABLE
        digest = analysis_digest(snap)
        prior = crypto_store.get_snapshot(prev["latest_snapshot_id"], iid) if prev and prev.get("latest_snapshot_id") \
            else None
        events = alerts.derive_events(prior, snap)
        alertable = [e for e in events if not e.get("baseline")]
        record = analysis_record(snap, inst, ds, status, actionable, reason, now)
        snap["crypto"] = record
        changed = prior is None or prev.get("analysis_digest") != digest or bool(alertable)
        if changed:
            crypto_store.save_snapshot(snap, digest, status, actionable)
            update = scenario_update(prior, snap)
            if update:
                crypto_store.add_event(iid, symbol, tf, "SCENARIO_UPDATE",
                                       {"snapshot_id": snap["snapshot_id"], "candle_time": snap.get("source_end"),
                                        "profiles": update})
            snapshot_id = snap["snapshot_id"]
            published[tf] = snap
        else:
            snapshot_id = prev["latest_snapshot_id"]
            published[tf] = prior
            status = UNCHANGED if status in (ANALYSED, NOT_ACTIONABLE) else status
        self._alerts(inst, tf, events if changed else [], actionable, reason, prev)
        summary = {k: record[k] for k in ("analysed_at", "candle_time", "knowledge_time", "analysis_status",
                                          "actionable", "data_quality", "data_freshness", "bar_count")}
        summary["profiles"] = {p: {k: v[k] for k in ("status", "count", "structure", "direction", "position",
                                                     "invalidation_levels", "confidence", "alternatives")}
                               for p, v in record["profiles"].items()}
        summary["analysis_status"] = status
        return self._set(inst, tf, status, reason, prev, actionable=actionable, last_bar_time=last_time,
                         knowledge_time=snap.get("knowledge_time"), window_start=start,
                         latest_snapshot_id=snapshot_id, analysis_digest=digest, summary=summary, **data_fields)

    def _alerts(self, inst: Dict[str, Any], tf: str, events: List[Dict[str, Any]], actionable: bool,
                reason: Optional[str], prev: Optional[Dict[str, Any]]) -> None:
        if not events or not self.config.emit_alerts:
            return
        iid = inst["instrument_id"]
        if not actionable:
            if prev is None or prev.get("actionable") or prev["status"] not in (NOT_ACTIONABLE, INSUFFICIENT_DATA):
                crypto_store.add_event(iid, inst["symbol"], tf, "ALERTS_SUPPRESSED",
                                       {"reason": reason, "events": len(events)})
            return
        for e in events:
            e["instrument_id"] = iid
            e["condition_key"] = _h("CRYPTO", iid, e["condition_key"])
            e["message"] = f"{e['message']} [{inst['symbol']} {tf}, instrument {iid}]"
        alerts.emit_all(events)


# ---------------- multi-timeframe summary (one instrument) ----------------

def mtf_summary(instrument_id: str, profile: str = "CLASSIC_PROFILE") -> Dict[str, Any]:
    """Per-timeframe view of ONE instrument. Conflicts are recorded, never resolved or forced to align."""
    rows = {s["timeframe"]: s for s in crypto_store.list_streams(instrument_id=instrument_id)}
    frames = []
    for tf in ANALYSIS_TIMEFRAMES:
        s = rows.get(tf)
        prof = ((s or {}).get("summary") or {}).get("profiles", {}).get(profile) or {}
        frames.append({"timeframe": tf, "status": None if s is None else s["status"],
                       "actionable": None if s is None else s["actionable"],
                       "direction": prof.get("direction"), "structure": prof.get("structure"),
                       "count": prof.get("count"), "position": prof.get("position"),
                       "candle_time": None if s is None else s.get("last_bar_time"),
                       "knowledge_time": None if s is None else s.get("knowledge_time")})
    directed = [f for f in frames if f["direction"] in ("BULLISH", "BEARISH")]
    conflicts = [{"higher": a["timeframe"], "lower": b["timeframe"], "higher_direction": a["direction"],
                  "lower_direction": b["direction"]}
                 for i, a in enumerate(directed) for b in directed[i + 1:] if a["direction"] != b["direction"]]
    symbol = next((s["symbol"] for s in rows.values()), None)
    return {"instrument_id": instrument_id, "symbol": symbol, "profile": profile, "frames": frames,
            "conflicts": conflicts, "aligned": bool(directed) and not conflicts,
            "note": "Timeframes are analysed independently; conflicts are reported, not reconciled."}
