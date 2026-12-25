"""
Universal instrument scanner (spec H1, H2).

Discovers the full terminal universe through the read-only port, keeps
every discovered symbol visible in coverage, and analyses eligible streams
in bounded, resumable batches with per-symbol fault isolation. Timeframes
are processed slow to fast so lower frames join already-published higher
snapshots by exact as-of time. The background loop is opt-in
(TRADEPILOT_ELLIOTT_SCANNER=1) and never places orders.

Per-symbol states: DISCOVERED, ELIGIBLE, WAITING_FOR_HISTORY, ANALYSING,
ANALYSED, INSUFFICIENT_HISTORY, NO_LIVE_QUOTE, MARKET_CLOSED,
SELECTION_REQUIRED, UNMAPPED, AMBIGUOUS, UNAVAILABLE, ERROR, EXCLUDED.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import logging
import os
import re
import threading
import time as _time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import alerts, multi_timeframe, store
from .engine import AnalysisEngine, InstrumentSpec
from .mt5_port import TIMEFRAME_SECONDS, ForbiddenCallError, ReadOnlyMT5Port, quality_report
from .records import StreamKey

logger = logging.getLogger(__name__)

STATES = ("DISCOVERED", "ELIGIBLE", "WAITING_FOR_HISTORY", "ANALYSING", "ANALYSED", "INSUFFICIENT_HISTORY",
          "NO_LIVE_QUOTE", "MARKET_CLOSED", "SELECTION_REQUIRED", "UNMAPPED", "AMBIGUOUS", "UNAVAILABLE", "ERROR",
          "EXCLUDED", "QUARANTINED")
TRANSITIONS = {
    "DISCOVERED": "Returned by symbols_get(); not yet checked.",
    "ELIGIBLE": "Passed include/exclude and metadata checks; queued.",
    "EXCLUDED": "Matched an exclusion rule or operator exclusion.",
    "ANALYSING": "History requested; analysis running.",
    "ANALYSED": "At least one timeframe produced a snapshot.",
    "INSUFFICIENT_HISTORY": "Fewer completed bars than the configured minimum on every timeframe.",
    "WAITING_FOR_HISTORY": "Terminal returned no bars yet; retried on the next pass.",
    "SELECTION_REQUIRED": "Not in Market Watch and symbol_select is disabled.",
    "NO_LIVE_QUOTE": "History analysed but no current quote is available.",
    "MARKET_CLOSED": "Quote older than three bars of the fastest scanned timeframe.",
    "UNAVAILABLE": "No longer returned by the terminal, or not found.",
    "ERROR": "Unexpected failure isolated to this symbol.",
    "AMBIGUOUS": "Requested name matches more than one discovered broker symbol; never silently merged (spec E2).",
    "UNMAPPED": "Requested name matches no discovered broker symbol exactly; similar names are suggestions only.",
    "QUARANTINED": "Historical bars changed or conflicted; analysis held until an operator releases it (spec C5).",
}
QUARANTINE_RELEASE = "quarantine_release:"
# Isolation failures (mt5_isolation) that mean "stop touching the terminal for now".
TERMINAL_BACKOFF_CLASSES = frozenset({"CALL_TIMEOUT", "CIRCUIT_OPEN", "WORKER_CRASHED", "WORKER_START_TIMEOUT",
                                      "WORKER_INIT_FAILED", "PROTOCOL_ERROR", "TEST_GUARD"})


class TerminalBackoff(Exception):
    """Raised inside a batch when the isolated MT5 worker timed out or its circuit is open."""

    def __init__(self, error: Dict[str, Any]):
        super().__init__(error.get("message"))
        self.error = error


def history_revisions(previous_bars: Sequence[Dict[str, Any]], bars: Sequence[Any]) -> List[int]:
    """
    Times of previously analysed completed bars whose OHLC changed or that disappeared inside
    the refetched window (spec C5: "Changes to historical bars enter quarantine").
    """
    if not previous_bars or not bars:
        return []
    now = {b.time: (b.open, b.high, b.low, b.close) for b in bars}
    first, last = bars[0].time, bars[-1].time
    changed = []
    for p in previous_bars:
        t = p["t"]
        if t < first or t > last:
            continue
        if now.get(t) != (p["o"], p["h"], p["l"], p["c"]):
            changed.append(t)
    return changed


def release_quarantine(stream_key: str, reason: str) -> Dict[str, Any]:
    """Operator release of a quarantined stream: the next pass re-analyses as a new revision."""
    if not reason or len(reason.strip()) < 10:
        raise ValueError("A release needs an explicit reason (at least 10 characters).")
    s = store.get_stream(stream_key)
    if s is None or s["state"] != "QUARANTINED":
        raise ValueError("Stream is not quarantined.")
    record = {"at": store.utc_now(), "reason": reason.strip(), "quarantine_reason": s.get("reason")}
    store.set_setting(QUARANTINE_RELEASE + stream_key, record)
    log = store.get_setting("quarantine_log", []) or []
    store.set_setting("quarantine_log", (log + [dict(record, stream_key=stream_key)])[-500:])
    store.upsert_stream(stream_key, s["symbol"], s["timeframe"], state="ELIGIBLE",
                        reason="Released from quarantine: " + reason.strip(), next_due_at=0)
    return record
SCAN_ORDER = multi_timeframe.ORDER  # slow to fast


def _flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    return default if raw is None else raw.strip().lower() in ("1", "true", "yes", "on")


def scanner_enabled() -> bool:
    return _flag("TRADEPILOT_ELLIOTT_WAVE", True) and _flag("TRADEPILOT_ELLIOTT_SCANNER", False)


@dataclass
class ScannerConfig:
    timeframes: Tuple[str, ...] = ("D1", "H4", "H1")
    history_bars: int = 600
    min_bars: int = 120
    batch_size: int = 25
    include: Tuple[str, ...] = ("*",)
    exclude: Tuple[str, ...] = ()
    categories: Optional[Tuple[str, ...]] = None
    symbol_pause_seconds: float = 0.0
    loop_interval_seconds: float = 60.0
    max_retries: int = 3
    quote_stale_bars: int = 3
    broker: str = "MT5"
    # Phase 1: never request history for symbols outside Market Watch (it can force a server
    # download that stalls a shared terminal). True restores the old behaviour.
    hidden_symbol_history: bool = False
    lease_ttl_seconds: float = 900.0
    # Phase 4: stop a batch (checkpoint kept) when the process working set exceeds this many MB; 0 = off.
    max_memory_mb: float = 2048.0

    def as_dict(self) -> Dict[str, Any]:
        return {k: (list(v) if isinstance(v, tuple) else v) for k, v in self.__dict__.items()}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ScannerConfig":
        cfg = cls()
        for k, v in (d or {}).items():
            if not hasattr(cfg, k):
                raise ValueError(f"Unknown scanner setting {k!r}.")
            if k in ("timeframes", "include", "exclude", "categories") and v is not None:
                v = tuple(v)
            setattr(cfg, k, v)
        bad = [t for t in cfg.timeframes if t not in TIMEFRAME_SECONDS]
        if bad:
            raise ValueError(f"Unsupported timeframes {bad}.")
        if cfg.batch_size < 1 or cfg.history_bars < cfg.min_bars or cfg.min_bars < 20:
            raise ValueError("Invalid batch/history settings.")
        return cfg


def metadata_hash(meta: Dict[str, Any]) -> str:
    stable = {k: v for k, v in meta.items() if k not in ("spread", "select", "visible")}
    return hashlib.sha256(json.dumps(stable, sort_keys=True, default=str).encode()).hexdigest()[:16]


def alias_groups(symbols: Sequence[str]) -> Dict[str, List[str]]:
    """Similar names (suffixes, separators, case) reported as mapping conflicts; never merged."""
    groups: Dict[str, List[str]] = defaultdict(list)
    for s in symbols:
        root = re.sub(r"[^A-Z0-9]", "", s.upper())
        root = re.sub(r"(MICRO|MINI|CASH|SPOT|PRO|ECN|RAW|M|C|I)$", "", root) or root
        groups[root].append(s)
    return {k: sorted(v) for k, v in groups.items() if len(v) > 1}


def _alias_root(symbol: str) -> str:
    root = re.sub(r"[^A-Z0-9]", "", symbol.upper())
    return re.sub(r"(MICRO|MINI|CASH|SPOT|PRO|ECN|RAW|M|C|I)$", "", root) or root


def resolve_symbol(requested: str, discovered: Sequence[str]) -> Dict[str, Any]:
    """
    Spec E2 symbol identity: an exact broker name maps; otherwise report UNMAPPED (no or one
    similar name, offered only as a suggestion) or AMBIGUOUS (several similar names). A
    similar name is never substituted for the requested one.
    """
    if requested in discovered:
        return {"state": "MAPPED", "symbol": requested, "candidates": [requested]}
    root = _alias_root(requested)
    similar = sorted(s for s in discovered if _alias_root(s) == root)
    if len(similar) > 1:
        return {"state": "AMBIGUOUS", "symbol": None, "candidates": similar}
    return {"state": "UNMAPPED", "symbol": None, "candidates": similar}


def stream_key(cfg: ScannerConfig, symbol: str, timeframe: str) -> str:
    return f"{cfg.broker}|{symbol}|{timeframe}|BID"


def sync_crypto_registry(result: Dict[str, Any]) -> Dict[str, Any]:
    """
    Hand the SAME discovery result to the independent crypto instrument registry (no second symbol
    enumeration, no MT5 call). Disabled with TRADEPILOT_CRYPTO_REGISTRY=0. A registry failure is
    reported in the result and never interrupts the Elliott scan.
    """
    if os.environ.get("TRADEPILOT_CRYPTO_REGISTRY", "1").strip().lower() in ("0", "false", "no", "off"):
        return {"ok": False, "reason": "disabled (TRADEPILOT_CRYPTO_REGISTRY=0)"}
    try:
        from services.crypto_registry.registry import sync_discovery

        return sync_discovery(result)
    except Exception as error:  # pragma: no cover - defensive
        logger.warning("Crypto registry sync failed: %s", error)
        return {"ok": False, "reason": f"{type(error).__name__}: {str(error)[:200]}"}


class Scanner:
    def __init__(self, port: Optional[ReadOnlyMT5Port] = None, engine: Optional[AnalysisEngine] = None,
                 config: Optional[ScannerConfig] = None, clock=_time.time):
        self.port = port or ReadOnlyMT5Port()
        self.engine = engine or AnalysisEngine()
        self.config = config or ScannerConfig.from_dict(store.get_setting("scanner_config", {}) or {})
        self.clock = clock
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._busy = threading.Lock()
        self._owner = f"{os.getpid()}:{uuid.uuid4().hex[:8]}"
        self.progress: Dict[str, Any] = {"state": "IDLE"}
        self.metrics: Dict[str, Any] = {}
        self._run_health: Dict[str, List[str]] = {"new_gaps": [], "no_history": []}

    # ---------------- discovery ----------------

    def discover(self) -> Dict[str, Any]:
        status = self.port.status()
        if status["state"] != "CONNECTED":
            alerts.emit(alerts.data_event("DATA_HEALTH", "warning", f"MT5 terminal {status['state'].lower()}.",
                                          "Elliott scanner: MT5 not connected", key_parts=(status["state"],)))
            return {"ok": False, "status": status}
        result = self.port.discover()
        if not result["ok"]:
            return {"ok": False, "error": result.get("error")}
        crypto_registry = sync_crypto_registry(result)
        changes = store.upsert_instruments(result["symbols"], metadata_hash)
        # Eligibility for the whole universe: one read and one write transaction (Phase 4: previously
        # two store connections per symbol, i.e. ~26,000 commits for a 13,040-symbol universe).
        rows = {r["symbol"]: r for r in store.list_instruments(limit=1_000_000)["items"]}
        updates = []
        for sym in result["symbols"]:
            decided = self._eligibility_decision(sym, rows.get(sym["name"]))
            if decided is not None:
                updates.append((sym["name"],) + decided)
        store.set_instrument_states(updates)
        if any(changes.values()):
            parts = ", ".join(f"{k}: {len(v)}" for k, v in changes.items() if v)
            alerts.emit(alerts.data_event("DATA_HEALTH", "info", f"Symbol universe changed ({parts}).",
                                          "Elliott scanner: universe changed",
                                          key_parts=(json.dumps(changes, sort_keys=True),)))
        conflicts = alias_groups([s["name"] for s in result["symbols"]])
        store.set_setting("alias_conflicts", conflicts)
        store.set_setting("last_discovery", {"at": self.clock(), "received": result["received"],
                                             "total_reported": result["total_reported"],
                                             "complete": result["complete"], "note": result.get("note")})
        return {"ok": True, "received": result["received"], "changes": changes, "alias_conflicts": len(conflicts),
                "complete": result["complete"], "crypto_registry": crypto_registry}

    def _eligibility(self, meta: Dict[str, Any]) -> str:
        row = store.get_instrument(meta["name"])
        decided = self._eligibility_decision(meta, row)
        if decided is None:
            return row["state"]
        store.set_instrument_state(meta["name"], *decided)
        return decided[0]

    def _eligibility_decision(self, meta: Dict[str, Any], row: Optional[Dict[str, Any]]) -> Optional[Tuple[str, str]]:
        """(state, reason) to record, or None to keep the instrument's current scan state."""
        sym = meta["name"]
        cfg = self.config
        if row and row["excluded"]:
            state, reason = "EXCLUDED", "Excluded by operator."
        elif not any(fnmatch.fnmatchcase(sym, p) for p in cfg.include):
            state, reason = "EXCLUDED", "Not matched by include patterns."
        elif any(fnmatch.fnmatchcase(sym, p) for p in cfg.exclude):
            state, reason = "EXCLUDED", "Matched an exclude pattern."
        elif cfg.categories and meta.get("category") not in cfg.categories:
            state, reason = "EXCLUDED", f"Category {meta.get('category')} not selected."
        elif not meta.get("trade_tick_size") and not meta.get("point"):
            state, reason = "UNAVAILABLE", "No tick size or point in contract metadata."
        else:
            if row and row["state"] not in ("DISCOVERED", "EXCLUDED", "UNAVAILABLE"):
                return None
            state, reason = "ELIGIBLE", TRANSITIONS["ELIGIBLE"]
        if row and row["state"] == state and row["state_reason"] == reason:
            return None
        return state, reason

    # ---------------- analysis ----------------

    def _spec(self, meta: Dict[str, Any]) -> InstrumentSpec:
        tick = meta.get("trade_tick_size") or meta.get("point")
        return InstrumentSpec(symbol=meta["name"], tick=float(tick), point=meta.get("point"), digits=meta.get("digits"),
                              broker=self.config.broker, category=meta.get("category", "UNKNOWN"))

    def scan_symbol(self, symbol: str) -> Dict[str, Any]:
        row = store.get_instrument(symbol)
        if row is None:
            names = [r["symbol"] for r in store.list_instruments(limit=100_000)["items"]]
            if not names:
                return {"symbol": symbol, "state": "UNAVAILABLE", "reason": "Not discovered."}
            res = resolve_symbol(symbol, names)
            hint = f" Similar broker symbols: {res['candidates']}." if res["candidates"] else ""
            return {"symbol": symbol, "state": res["state"], "candidates": res["candidates"],
                    "reason": TRANSITIONS[res["state"]] + hint}
        meta = row["metadata"]
        if row["state"] == "EXCLUDED" or not row["present"]:
            return {"symbol": symbol, "state": row["state"], "reason": row["state_reason"]}
        if self._hidden_fast_path(meta):
            # Market Watch restriction: no history request, recorded in one transaction (Phase 4).
            tfs = [t for t in SCAN_ORDER if t in self.config.timeframes]
            reason = TRANSITIONS["SELECTION_REQUIRED"] + " No history was requested."
            store.mark_selection_required(symbol, [(stream_key(self.config, symbol, tf), tf) for tf in tfs], reason,
                                          self.clock() + 3600)
            return {"symbol": symbol, "state": "SELECTION_REQUIRED", "reason": reason,
                    "timeframes": {tf: "SELECTION_REQUIRED" for tf in tfs}}
        store.set_instrument_state(symbol, "ANALYSING", TRANSITIONS["ANALYSING"])
        try:
            outcome = self._scan_symbol(symbol, meta)
        except TerminalBackoff as backoff:
            store.set_instrument_state(symbol, "WAITING_FOR_HISTORY",
                                       f"Terminal access paused ({backoff.error.get('class')}); retried later.")
            raise
        except ForbiddenCallError:
            raise
        except Exception as error:  # fault isolation: one symbol never stops the scan
            logger.exception("Elliott scan failed for one symbol")
            outcome = {"symbol": symbol, "state": "ERROR", "reason": f"{type(error).__name__}: {str(error)[:200]}"}
            alerts.emit(alerts.data_event("DATA_HEALTH", "warning", f"Scan failed: {outcome['reason']}",
                                          f"Elliott scanner: {symbol} failed", symbol=symbol,
                                          key_parts=(outcome["reason"][:60],)))
        store.set_instrument_state(symbol, outcome["state"], outcome.get("reason"))
        return outcome

    def _hidden_fast_path(self, meta: Dict[str, Any]) -> bool:
        return (not self.port.allow_symbol_select and not self.config.hidden_symbol_history
                and meta.get("visible") is False)

    def _visible(self, symbol: str, meta: Dict[str, Any]) -> bool:
        """
        Market Watch visibility. Discovery metadata marking a symbol hidden is trusted without a
        terminal call (13,000+ hidden symbols cost nothing); a symbol listed as visible is confirmed
        with a cheap live probe, because a symbol hidden since discovery must not get history requests.
        """
        if meta.get("visible") is False:
            return False
        probe = getattr(self.port, "symbol_visible", None)
        live = probe(symbol) if callable(probe) else None
        return bool(meta.get("visible")) if live is None else live

    def _scan_symbol(self, symbol: str, meta: Dict[str, Any]) -> Dict[str, Any]:
        cfg = self.config
        spec = self._spec(meta)
        tfs = [t for t in SCAN_ORDER if t in cfg.timeframes]
        per_tf: Dict[str, str] = {}
        published: Dict[str, Dict[str, Any]] = {}
        selection_needed = False
        if not self.port.allow_symbol_select and not cfg.hidden_symbol_history and not self._visible(symbol, meta):
            # Market Watch restriction: no history request at all for a hidden symbol.
            for tf in tfs:
                store.upsert_stream(stream_key(cfg, symbol, tf), symbol, tf, state="SELECTION_REQUIRED",
                                    reason=TRANSITIONS["SELECTION_REQUIRED"] + " No history was requested.",
                                    next_due_at=self.clock() + 3600)
            return {"symbol": symbol, "state": "SELECTION_REQUIRED",
                    "reason": TRANSITIONS["SELECTION_REQUIRED"] + " No history was requested.",
                    "timeframes": {tf: "SELECTION_REQUIRED" for tf in tfs}}
        # One quote per symbol, before history: its server time decides bar completion and data lag
        # on the broker's own clock (Phase 3), independent of the UTC offset.
        quote = self.port.quote(symbol)
        if (quote.get("error") or {}).get("class") in TERMINAL_BACKOFF_CLASSES:
            raise TerminalBackoff(quote["error"])
        server_now = quote.get("server_time") if quote.get("available") else None
        for tf in tfs:
            key = stream_key(cfg, symbol, tf)
            prev_stream = store.get_stream(key) or {}
            if prev_stream.get("state") == "QUARANTINED":
                per_tf[tf] = "QUARANTINED"   # held until an operator releases it; no terminal call
                continue
            result = self._rates(symbol, tf, server_now)
            if result.error is not None and not result.bars and result.error.get("class") in TERMINAL_BACKOFF_CLASSES:
                retries = (prev_stream.get("retry_count") or 0) + 1
                store.upsert_stream(key, symbol, tf, state="WAITING_FOR_HISTORY",
                                    reason=f"Terminal access paused ({result.error.get('class')}).",
                                    retry_count=retries, last_error=json.dumps(result.error),
                                    next_due_at=self.clock() + min(3600, 60 * 2 ** min(retries, 6)))
                raise TerminalBackoff(result.error)
            if result.error is not None and not result.bars:
                err = result.error
                if err.get("class") == "CONTRADICTORY_DUPLICATE":
                    self._quarantine(key, symbol, tf, f"Contradictory duplicate rows: {err.get('message')}")
                    per_tf[tf] = "QUARANTINED"
                    continue
                if not meta.get("visible") and not self.port.allow_symbol_select:
                    state, reason = "SELECTION_REQUIRED", TRANSITIONS["SELECTION_REQUIRED"]
                    selection_needed = True
                elif err.get("class") == "NOT_FOUND":
                    state, reason = "UNAVAILABLE", "Terminal reports symbol not found."
                elif err.get("transient"):
                    state, reason = "WAITING_FOR_HISTORY", f"Transient terminal error {err.get('class')}."
                else:
                    state, reason = "WAITING_FOR_HISTORY", f"No history returned ({err.get('class')})."
                retries = (prev_stream.get("retry_count") or 0) + 1
                if state == "WAITING_FOR_HISTORY":
                    self._run_health["no_history"].append(f"{symbol} {tf}")
                store.upsert_stream(key, symbol, tf, state=state, reason=reason, requested=cfg.history_bars,
                                    received=0, retry_count=retries, last_error=json.dumps(err),
                                    next_due_at=self.clock() + min(3600, 60 * 2 ** min(retries, 6)))
                per_tf[tf] = state
                continue
            last_t = result.bars[-1].time if result.bars else None
            advanced = None if prev_stream.get("last_bar") is None else last_t != prev_stream.get("last_bar")
            # A quote is "current" by the scanner's existing rule (quote_stale_bars x fastest scanned
            # timeframe), the same on every timeframe: a D1 stream is not live because D1 bars are long.
            live_window = cfg.quote_stale_bars * min(TIMEFRAME_SECONDS[t] for t in tfs)
            q = quality_report(result, now=self.clock(), advanced=advanced, quote_live_seconds=live_window,
                               category=spec.category)
            gap = q.get("last_gap")
            if gap and prev_stream.get("last_bar") is not None and gap["to"] > prev_stream["last_bar"]:
                self._run_health["new_gaps"].append(f"{symbol} {tf} ({gap['missing_bars']} bar(s))")
            if len(result.bars) < cfg.min_bars:
                store.upsert_stream(key, symbol, tf, state="INSUFFICIENT_HISTORY",
                                    reason=f"{len(result.bars)} completed bars < minimum {cfg.min_bars}.",
                                    requested=cfg.history_bars, received=result.received, quality=q,
                                    first_bar=q["first"], last_bar=q["last"], retry_count=0,
                                    next_due_at=self._next_due(tf, q["last"]))
                per_tf[tf] = "INSUFFICIENT_HISTORY"
                continue
            released = store.get_setting(QUARANTINE_RELEASE + key)
            # The previous snapshot is loaded once per stream and reused (Phase 4 profile: it was loaded
            # twice, and is the largest read of an incremental pass).
            prior = store.get_snapshot(prev_stream["latest_snapshot_id"]) if prev_stream.get("latest_snapshot_id") \
                else None
            if released:
                store.set_setting(QUARANTINE_RELEASE + key, None)   # one release authorises one revision
            elif prev_stream.get("latest_snapshot_id"):
                changed = history_revisions(((prior or {}).get("chart") or {}).get("bars") or [], result.bars)
                if changed:
                    when = datetime.fromtimestamp(min(changed), timezone.utc).isoformat()
                    self._quarantine(key, symbol, tf, f"{len(changed)} previously analysed bar(s) changed; "
                                                      f"earliest affected {when} ({result.time_basis}).")
                    per_tf[tf] = "QUARANTINED"
                    continue
            if prev_stream.get("last_bar") == q["last"] and prev_stream.get("latest_snapshot_id") \
                    and prev_stream.get("state") == "ANALYSED":
                # Incremental: no newly completed bar -> keep the published snapshot.
                snap = prior
                if snap is not None:
                    published[tf] = snap
                    per_tf[tf] = "ANALYSED"
                    continue
            higher = {}
            for htf in multi_timeframe.higher_frames(tf):
                if htf in published:
                    knowledge = result.bars[-1].available_at or result.bars[-1].time
                    cand = published[htf]
                    higher[htf] = cand if (cand.get("knowledge_time") or 0) <= knowledge else \
                        store.latest_snapshot(symbol, htf, as_of=knowledge)
            source_kind = "MT5_LIVE"
            snap = self.engine.analyse(StreamKey(cfg.broker, symbol, tf), spec, result.bars, forming=result.forming,
                                       timeframe_seconds=TIMEFRAME_SECONDS[tf], source_kind=source_kind,
                                       time_basis=result.time_basis, quality=q, higher_snapshots=higher or None)
            prev_snap = prior
            store.save_snapshot(key, snap)
            alerts.emit_all(alerts.derive_events(prev_snap, snap))
            summary = self._summary(snap)
            store.upsert_stream(key, symbol, tf, state="ANALYSED", reason=None, requested=cfg.history_bars,
                                received=result.received, quality=q, first_bar=q["first"], last_bar=q["last"],
                                last_analysis_at=store.utc_now(), next_due_at=self._next_due(tf, q["last"]),
                                retry_count=0, last_error=None, latest_snapshot_id=snap["snapshot_id"], summary=summary)
            published[tf] = snap
            per_tf[tf] = "ANALYSED"
        if "ANALYSED" in per_tf.values():
            if not quote.get("available"):
                return {"symbol": symbol, "state": "NO_LIVE_QUOTE", "reason": TRANSITIONS["NO_LIVE_QUOTE"],
                        "timeframes": per_tf}
            fastest = min(TIMEFRAME_SECONDS[t] for t in tfs)
            if quote.get("age_seconds") is not None and quote["age_seconds"] > cfg.quote_stale_bars * fastest:
                return {"symbol": symbol, "state": "MARKET_CLOSED", "timeframes": per_tf,
                        "reason": f"Quote {int(quote['age_seconds'])}s old (stale; market likely closed)."}
            for tf, snap in published.items():
                prefs = alerts.effective_prefs({"symbol": symbol, "timeframe": tf})
                alerts.emit_all(alerts.zone_approach_events(snap, quote, prefs["zone_approach_fraction"]))
            return {"symbol": symbol, "state": "ANALYSED", "reason": None, "timeframes": per_tf}
        if per_tf and all(v == "QUARANTINED" for v in per_tf.values()):
            return {"symbol": symbol, "state": "QUARANTINED", "reason": TRANSITIONS["QUARANTINED"],
                    "timeframes": per_tf}
        if selection_needed:
            return {"symbol": symbol, "state": "SELECTION_REQUIRED", "reason": TRANSITIONS["SELECTION_REQUIRED"],
                    "timeframes": per_tf}
        if per_tf and all(v == "INSUFFICIENT_HISTORY" for v in per_tf.values()):
            return {"symbol": symbol, "state": "INSUFFICIENT_HISTORY", "reason": TRANSITIONS["INSUFFICIENT_HISTORY"],
                    "timeframes": per_tf}
        if per_tf and all(v == "UNAVAILABLE" for v in per_tf.values()):
            return {"symbol": symbol, "state": "UNAVAILABLE", "reason": "Not found on every timeframe.",
                    "timeframes": per_tf}
        return {"symbol": symbol, "state": "WAITING_FOR_HISTORY", "reason": TRANSITIONS["WAITING_FOR_HISTORY"],
                "timeframes": per_tf}

    def _rates(self, symbol: str, tf: str, server_now: Optional[float]):
        if server_now is None:
            return self.port.rates(symbol, tf, self.config.history_bars)
        try:
            return self.port.rates(symbol, tf, self.config.history_bars, server_now=server_now)
        except TypeError:   # a port without server-clock support (legacy fakes)
            return self.port.rates(symbol, tf, self.config.history_bars)

    def _quarantine(self, key: str, symbol: str, tf: str, reason: str) -> None:
        store.upsert_stream(key, symbol, tf, state="QUARANTINED", reason=reason, next_due_at=self.clock() + 3600)
        alerts.emit(alerts.data_event("DATA_HEALTH", "warning", reason,
                                      f"Elliott scanner: {symbol} {tf} history quarantined", symbol=symbol,
                                      timeframe=tf, key_parts=("QUARANTINE", key, reason[:80])))

    def _next_due(self, tf: str, last_bar: Optional[int]) -> Optional[float]:
        if last_bar is None:
            return None
        # The bar after the last completed one closes two periods after its open.
        return float(last_bar + 2 * TIMEFRAME_SECONDS[tf])

    @staticmethod
    def _summary(snap: Dict[str, Any]) -> Dict[str, Any]:
        out = {"snapshot_id": snap["snapshot_id"], "source_end": snap["source_end"], "profiles": {}}
        for pname, prof in snap["profiles"].items():
            p = prof.get("primary")
            scen = (prof.get("scenarios") or [None])[0]
            zone = None
            if scen and scen.get("path") and scen["path"][0]["zones"]:
                z = scen["path"][0]["zones"][0]
                zone = [z["low"], z["high"]]
            inv = next((i for i in (p or {}).get("invalidations", []) if i.get("level") is not None), None)
            out["profiles"][pname] = {
                "status": prof["status"], "dominant": prof["dominance"].get("dominant", False),
                "template": p and p["template"], "name": p and p["name"], "scale": p and p["scale"],
                "direction": scen and scen["bias"], "stage": p and f"{p['stage']}/{p['expected_legs']}",
                "alternates": len(prof.get("alternates", [])), "zone": zone,
                "invalidation": inv and {"rule_id": inv["rule_id"], "level": inv["level"], "side": inv["side"]},
                "score": p and p["rank"].get("score"),
            }
        return out

    # ---------------- batches ----------------

    def _queue(self) -> List[str]:
        """
        Due symbols: Market Watch symbols first, then operator priority, then name. Two queries in
        total (Phase 4: previously one stream query per instrument).
        """
        items = store.list_instruments(limit=1_000_000, include_absent=False)["items"]
        by_symbol: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for st in store.list_streams(limit=10_000_000)["items"]:
            by_symbol[st["symbol"]].append(st)
        now = self.clock()
        due = []
        for it in items:
            if it["state"] in ("EXCLUDED", "UNAVAILABLE"):
                continue
            streams = by_symbol.get(it["symbol"], [])
            hidden = (it.get("metadata") or {}).get("visible") is False
            became_visible = not hidden and it["state"] == "SELECTION_REQUIRED"   # added to Market Watch
            if not became_visible and streams and all((s.get("next_due_at") or 0) > now for s in streams) and \
                    len(streams) >= len(self.config.timeframes):
                continue
            if hidden and it["state"] == "SELECTION_REQUIRED" and not self.config.hidden_symbol_history \
                    and not self.port.allow_symbol_select:
                continue   # recorded; nothing to do until discovery reports it in Market Watch
            due.append((hidden, -it["priority"], it["symbol"]))
        return [s for *_, s in sorted(due)]

    def run_batch(self, run_id: Optional[str] = None) -> Dict[str, Any]:
        """
        One bounded batch; resumes from the unfinished run's cursor. Never waits for another job:
        if a batch is already running in this process (lock) or in another process (store lease),
        it returns ``busy`` immediately (Phase 1 job locking).
        """
        busy = {"run_id": None, "processed": 0, "cursor": None, "total": None, "finished": False,
                "busy": True, "results": []}
        if not self._busy.acquire(blocking=False):
            return busy
        try:
            if not store.acquire_lease("scanner", self._owner, self.config.lease_ttl_seconds, _time.time()):
                return busy
            try:
                return self._run_batch(run_id)
            finally:
                store.release_lease("scanner", self._owner)
        finally:
            self._busy.release()

    def _run_batch(self, run_id: Optional[str]) -> Dict[str, Any]:
        if True:
            unfinished = store.unfinished_scan_run()
            if run_id is None:
                run_id = unfinished["run_id"] if unfinished else uuid.uuid4().hex[:12]
                cursor = unfinished["cursor"] if unfinished else 0
                queue = unfinished["stats"].get("queue") if unfinished and unfinished["stats"].get("queue") else self._queue()
            else:
                cursor, queue = 0, self._queue()
            batch = queue[cursor: cursor + self.config.batch_size]
            results = []
            self.progress = {"state": "RUNNING", "run_id": run_id, "done": cursor, "total": len(queue)}
            backoff = None
            memory_stop = None
            latencies: List[float] = []
            started = _time.perf_counter()
            for sym in batch:
                if self._stop.is_set():
                    break
                rss = process_memory_mb()
                if self.config.max_memory_mb and rss is not None and rss > self.config.max_memory_mb:
                    memory_stop = {"class": "MEMORY_LIMIT", "message": f"working set {rss:.0f} MB > "
                                                                       f"{self.config.max_memory_mb:.0f} MB"}
                    alerts.emit(alerts.data_event("DATA_HEALTH", "warning", f"Scanner paused: {memory_stop['message']}.",
                                                  "Elliott scanner: memory limit", key_parts=("MEMORY_LIMIT",)))
                    break
                store.acquire_lease("scanner", self._owner, self.config.lease_ttl_seconds, _time.time())
                t0 = _time.perf_counter()
                try:
                    results.append(self.scan_symbol(sym))
                    latencies.append(_time.perf_counter() - t0)
                except TerminalBackoff as stop:
                    backoff = stop.error   # this symbol stays at the cursor and is retried next batch
                    alerts.emit(alerts.data_event(
                        "DATA_HEALTH", "warning",
                        f"MT5 access paused after {stop.error.get('class')}: {stop.error.get('message')}",
                        "Elliott scanner: MT5 access paused", key_parts=("BACKOFF", stop.error.get("class"))))
                    break
                cursor += 1
                self.progress["done"] = cursor
                if self.config.symbol_pause_seconds:
                    _time.sleep(self.config.symbol_pause_seconds)
            finished = cursor >= len(queue)
            store.record_scan_run(run_id, "FINISHED" if finished else "RUNNING", cursor,
                                  {"queue": None if finished else queue, "total": len(queue),
                                   "last_batch": [{"symbol": r["symbol"], "state": r["state"]} for r in results]},
                                  finished=finished)
            elapsed = _time.perf_counter() - started
            self.metrics = batch_metrics(latencies, elapsed, results)
            self.progress = {"state": "IDLE" if finished else ("BACKOFF" if backoff else
                                                               ("MEMORY_LIMIT" if memory_stop else "PAUSED")),
                             "run_id": run_id, "done": cursor, "total": len(queue), "backoff": backoff or memory_stop,
                             "last_batch": self.metrics}
            return {"run_id": run_id, "processed": len(results), "cursor": cursor, "total": len(queue),
                    "finished": finished, "results": results, "backoff": backoff, "busy": False,
                    "memory_limit": memory_stop, "metrics": self.metrics}

    def run_full(self, discover: bool = True) -> Dict[str, Any]:
        disc = self.discover() if discover else {"ok": True}
        if not disc.get("ok"):
            return {"ok": False, "discovery": disc}
        before = coverage()
        self._run_health = {"new_gaps": [], "no_history": []}
        batches = 0
        while True:
            r = self.run_batch()
            batches += 1
            if r["finished"] or self._stop.is_set() or r.get("busy") or r.get("backoff") or r.get("memory_limit"):
                break
        after = coverage()
        self._coverage_alert(before, after)
        self._data_health_alerts()
        alerts.expire_alerts()
        alerts.deliver_pending()
        return {"ok": True, "discovery": disc, "batches": batches, "coverage": after}

    def _data_health_alerts(self) -> None:
        """One aggregated alert per pass for missing history and newly appeared data gaps (no per-symbol flood)."""
        for kind, severity, title in (("no_history", "warning", "streams returned no history"),
                                      ("new_gaps", "info", "new data gaps")):
            items = sorted(set(self._run_health.get(kind) or []))
            if not items:
                continue
            shown = ", ".join(items[:10]) + (f" and {len(items) - 10} more" if len(items) > 10 else "")
            alerts.emit(alerts.data_event("DATA_HEALTH", severity, f"{len(items)} {title}: {shown}.",
                                          f"Elliott scanner: {len(items)} {title}",
                                          key_parts=(kind, hashlib.sha256("|".join(items).encode()).hexdigest()[:12])))

    def _coverage_alert(self, before: Dict[str, Any], after: Dict[str, Any]) -> None:
        b, a = before.get("coverage_pct"), after.get("coverage_pct")
        if b is None or a is None:
            return
        if a + 10 <= b:
            alerts.emit(alerts.data_event("COVERAGE", "warning", f"Coverage fell from {b:.1f}% to {a:.1f}%.",
                                          "Elliott scanner: coverage degraded", key_parts=(round(a),)))
        elif b + 10 <= a:
            alerts.emit(alerts.data_event("COVERAGE", "success", f"Coverage recovered from {b:.1f}% to {a:.1f}%.",
                                          "Elliott scanner: coverage recovered", key_parts=(round(a),)))

    # ---------------- background ----------------

    def start(self) -> bool:
        if not scanner_enabled() or (self._thread and self._thread.is_alive()):
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="elliott-wave-scanner", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.run_full(discover=True)
            except ForbiddenCallError:
                logger.error("Elliott scanner stopped: forbidden call attempted.")
                return
            except Exception:
                logger.exception("Elliott scanner pass failed; continuing")
            self._stop.wait(self.config.loop_interval_seconds)


def process_memory_mb() -> Optional[float]:
    """Working set (Windows) or max RSS (POSIX) of this process in MB; None if unavailable."""
    try:
        if os.name == "nt":
            import ctypes
            from ctypes import wintypes

            class _PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [
                    (n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                                                   "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
                                                   "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
            k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            psapi.GetProcessMemoryInfo.argtypes = (wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD)
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
                return None
            return pmc.WorkingSetSize / 1e6
        import resource
        return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0
    except Exception:
        return None


def batch_metrics(latencies: Sequence[float], elapsed: float, results: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    lat = sorted(latencies)

    def pct(q: float) -> Optional[float]:
        return None if not lat else round(lat[min(len(lat) - 1, int(q * (len(lat) - 1) + 0.5))], 4)
    errors = sum(1 for r in results if r.get("state") == "ERROR")
    return {"symbols": len(results), "elapsed_s": round(elapsed, 3),
            "symbols_per_s": round(len(results) / elapsed, 3) if elapsed > 0 else None,
            "p50_s": pct(0.5), "p95_s": pct(0.95), "max_s": round(lat[-1], 4) if lat else None,
            "errors": errors, "error_rate": round(errors / len(results), 4) if results else 0.0,
            "memory_mb": (lambda m: None if m is None else round(m, 1))(process_memory_mb())}


def coverage() -> Dict[str, Any]:
    items = store.list_instruments(limit=100_000)["items"]
    streams = store.list_streams(limit=1_000_000)["items"]
    counts = defaultdict(int)
    by_cat: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for it in items:
        counts[it["state"]] += 1
        by_cat[it["category"]][it["state"]] += 1
        by_cat[it["category"]]["total"] += 1
    by_tf: Dict[str, Dict[str, int]] = defaultdict(lambda: defaultdict(int))
    stale = 0
    for s in streams:
        by_tf[s["timeframe"]][s["state"]] += 1
        by_tf[s["timeframe"]]["total"] += 1
        if (s.get("quality") or {}).get("stale"):
            stale += 1
    total = len(items)
    excluded = counts["EXCLUDED"]
    analysed = counts["ANALYSED"] + counts["NO_LIVE_QUOTE"] + counts["MARKET_CLOSED"]
    denom = total - excluded
    pct = lambda n, d: (100.0 * n / d) if d else None  # noqa: E731
    return {
        "total_discovered": total, "eligible": counts["ELIGIBLE"], "analysed": analysed,
        "analysing": counts["ANALYSING"], "waiting": counts["WAITING_FOR_HISTORY"],
        "insufficient_history": counts["INSUFFICIENT_HISTORY"], "unavailable": counts["UNAVAILABLE"],
        "selection_required": counts["SELECTION_REQUIRED"], "ambiguous": counts["AMBIGUOUS"],
        "excluded": excluded, "failed": counts["ERROR"], "stale_streams": stale,
        "coverage_pct": pct(analysed, denom),
        "by_state": dict(counts),
        "by_category": {k: dict(v, coverage_pct=pct(v["ANALYSED"] + v["NO_LIVE_QUOTE"] + v["MARKET_CLOSED"],
                                                     v["total"] - v["EXCLUDED"]))
                        for k, v in by_cat.items()},
        "by_timeframe": {k: dict(v, coverage_pct=pct(v["ANALYSED"], v["total"])) for k, v in by_tf.items()},
        "alias_conflicts": store.get_setting("alias_conflicts", {}),
        "last_discovery": store.get_setting("last_discovery"),
    }


_scanner: Optional[Scanner] = None
_scanner_lock = threading.Lock()


def get_scanner() -> Scanner:
    global _scanner
    with _scanner_lock:
        if _scanner is None:
            _scanner = Scanner()
        return _scanner


def reset_scanner() -> None:
    global _scanner
    with _scanner_lock:
        if _scanner is not None:
            _scanner.stop()
        _scanner = None
    # Application shutdown: stop the isolated MT5 worker process (closes only its own connection).
    from .mt5_isolation import close_shared_gateway
    close_shared_gateway()
