"""
Elliott alert subsystem (spec H4).

Consumes immutable snapshots and market events; never changes eligibility
or ranking. Events are derived by diffing consecutive snapshots of one
stream, plus quote checks for zones (preview). Each alert carries a stable
condition key; the alert key adds the snapshot/revision so delivery is
idempotent. A cooldown per condition folds repeats into ``repeat_count``.
Delivery uses a durable outbox drained into the application's existing
notification service (kind ``elliott_wave``); failures are recorded and
retried with backoff and never stop analysis or scanning.

Alert quality (Phase 2):

* **Baseline initialisation.** Events derived from a stream's FIRST snapshot (no previous
  snapshot) describe conditions that already existed when scanning started, not changes. They are
  stored with state ``BASELINE`` (auditable, queryable) and are not delivered or counted as unread.
  Invalidation, data-health and coverage alerts are never baselined.
* **Priority** 1 (act now: warnings and critical alerts on invalidation and data integrity),
  2 (structural change: confirmation, completion, sustained channel break, scenario status,
  research setup) or 3 (informational).
* **Per-category cooldown**, folding repeats into ``repeat_count``, with escalation after repeats.
* **Expiry.** Informational alerts expire after a timeframe-scaled lifetime (``EXPIRED``).
  Invalidation and warning-level data alerts never expire automatically.
* **Superseding.** When a count is invalidated, or a scenario is invalidated or expires, its earlier
  active alerts become ``SUPERSEDED``.
* **Audit.** Every state change is recorded in ``ew_alert_audit``. Alerts are never deleted.
"""

from __future__ import annotations

import hashlib
import json
import threading
import time as _time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from . import store
from .mt5_port import TIMEFRAME_SECONDS

CATEGORIES = ("PATTERN_FORMATION", "WAVE_CONFIRMATION", "INVALIDATION", "FIBONACCI_ZONE", "CHANNEL", "SCENARIO",
              "RESEARCH_SETUP", "DATA_HEALTH", "COVERAGE")
SEVERITY_ORDER = {"info": 0, "success": 0, "warning": 1, "critical": 2}
STATES = ("NEW", "READ", "ACKNOWLEDGED", "SNOOZED", "RESOLVED", "BASELINE", "EXPIRED", "SUPERSEDED")
ACTIVE_STATES = ("NEW", "READ", "ACKNOWLEDGED", "SNOOZED")
NEVER_BASELINED = frozenset({"INVALIDATION", "DATA_HEALTH", "COVERAGE"})
DEFAULT_PREFS = {"enabled": True, "min_severity": "info", "preview_enabled": True, "cooldown_seconds": 900,
                 "escalate_after_repeats": 3, "quiet_hours_utc": None, "categories": list(CATEGORIES),
                 "zone_approach_fraction": 0.5, "baseline_first_scan": True,
                 "category_cooldown_seconds": {"PATTERN_FORMATION": 86400, "SCENARIO": 86400,
                                               "FIBONACCI_ZONE": 3600, "CHANNEL": 3600}}
# Informational lifetime in bars of the alert's timeframe; data alerts without a timeframe use hours.
TTL_BARS = {"PATTERN_FORMATION": 20, "WAVE_CONFIRMATION": 20, "SCENARIO": 20, "RESEARCH_SETUP": 20, "CHANNEL": 10,
            "FIBONACCI_ZONE": 5}
DATA_TTL_HOURS = 24
MAX_ATTEMPTS = 5
CHANNEL_EVENT_TEXT = {"WICK_EXCURSION": ("wick excursion", "Wick excursion"),
                      "SUSTAINED_BREAK": ("broken", "Sustained break"), "RE_ENTRY": ("re-entry", "Re-entry after break")}
SETUP_END_TEXT = {"REJECT": "rejected", "CANCELLED": "cancelled", "EXPIRED": "expired"}


def priority(event: Dict[str, Any]) -> int:
    sev, cat = event["severity"], event["category"]
    if sev == "critical" or (sev == "warning" and cat in ("INVALIDATION", "DATA_HEALTH", "COVERAGE", "SCENARIO")):
        return 1
    if cat in ("WAVE_CONFIRMATION", "RESEARCH_SETUP", "INVALIDATION") or sev == "warning" or \
            (cat == "CHANNEL" and "broken" in event.get("title", "")) or \
            (cat == "SCENARIO" and "status" in event.get("condition", "")):
        return 2
    return 3


def expires_at(event: Dict[str, Any], now: datetime) -> Optional[str]:
    cat, sev = event["category"], event["severity"]
    if cat == "INVALIDATION" or sev in ("warning", "critical"):
        return None                       # important alerts never expire automatically
    seconds = TIMEFRAME_SECONDS.get(event.get("timeframe") or "", 0)
    if event.get("preview") and seconds:
        return (now + timedelta(seconds=seconds)).isoformat()
    if cat in TTL_BARS and seconds:
        return (now + timedelta(seconds=TTL_BARS[cat] * seconds)).isoformat()
    return (now + timedelta(hours=DATA_TTL_HOURS)).isoformat()


def _audit(c: Any, alert_id: int, from_state: Optional[str], to_state: str, reason: Optional[str] = None) -> None:
    c.execute("INSERT INTO ew_alert_audit (alert_id, from_state, to_state, reason, at) VALUES (?,?,?,?,?)",
              (alert_id, from_state, to_state, reason, store.utc_now()))


def _h(*parts: Any) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:24]


def _now_dt() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- preferences

def get_prefs(scope: str = "global") -> Dict[str, Any]:
    with store.connect() as c:
        r = c.execute("SELECT prefs FROM ew_alert_prefs WHERE scope=?", (scope,)).fetchone()
    base = dict(DEFAULT_PREFS)
    if r is not None:
        base.update(json.loads(r["prefs"]))
    return base


def set_prefs(scope: str, prefs: Dict[str, Any]) -> Dict[str, Any]:
    unknown = set(prefs) - set(DEFAULT_PREFS)
    if unknown:
        raise ValueError(f"Unknown preference keys: {sorted(unknown)}")
    if "min_severity" in prefs and prefs["min_severity"] not in SEVERITY_ORDER:
        raise ValueError("min_severity must be info, warning or critical.")
    if "categories" in prefs and not set(prefs["categories"]) <= set(CATEGORIES):
        raise ValueError("Unknown alert category.")
    if not (scope == "global" or scope.split(":", 1)[0] in ("symbol", "category", "timeframe", "profile")):
        raise ValueError("Scope must be global, symbol:<name>, category:<name>, timeframe:<tf> or profile:<name>.")
    current = {}
    with store.connect() as c:
        r = c.execute("SELECT prefs FROM ew_alert_prefs WHERE scope=?", (scope,)).fetchone()
        if r is not None:
            current = json.loads(r["prefs"])
        current.update(prefs)
        c.execute("INSERT INTO ew_alert_prefs VALUES (?,?,?) ON CONFLICT(scope) DO UPDATE SET prefs=excluded.prefs, "
                  "updated_at=excluded.updated_at", (scope, json.dumps(current, sort_keys=True), store.utc_now()))
    return get_prefs(scope)


def list_prefs() -> Dict[str, Any]:
    with store.connect() as c:
        rows = c.execute("SELECT scope, prefs FROM ew_alert_prefs ORDER BY scope").fetchall()
    return {"defaults": DEFAULT_PREFS, "scopes": {r["scope"]: json.loads(r["prefs"]) for r in rows}}


def effective_prefs(event: Dict[str, Any]) -> Dict[str, Any]:
    """global < category < timeframe < profile < symbol (most specific wins)."""
    merged = dict(DEFAULT_PREFS)
    scopes = ["global"]
    if event.get("instrument_category"):
        scopes.append(f"category:{event['instrument_category']}")
    if event.get("timeframe"):
        scopes.append(f"timeframe:{event['timeframe']}")
    if event.get("profile"):
        scopes.append(f"profile:{event['profile']}")
    if event.get("symbol"):
        scopes.append(f"symbol:{event['symbol']}")
    with store.connect() as c:
        for s in scopes:
            r = c.execute("SELECT prefs FROM ew_alert_prefs WHERE scope=?", (s,)).fetchone()
            if r is not None:
                merged.update(json.loads(r["prefs"]))
    return merged


def _in_quiet(prefs: Dict[str, Any], now: datetime) -> bool:
    q = prefs.get("quiet_hours_utc")
    if not q:
        return False
    start, end = int(q[0]), int(q[1])
    h = now.hour
    return (start <= h < end) if start <= end else (h >= start or h < end)


# ---------------------------------------------------------------- event derivation

def _candidates(prof: Dict[str, Any]) -> List[Dict[str, Any]]:
    return ([prof["primary"]] if prof.get("primary") else []) + list(prof.get("alternates", []))


def derive_events(prev: Optional[Dict[str, Any]], new: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Deterministic diff of two snapshots of one stream (confirmed-bar events)."""
    events: List[Dict[str, Any]] = []
    sym, tf = new["stream"]["symbol"], new["stream"]["timeframe"]
    category = new["stream"].get("category")
    base = {"symbol": sym, "timeframe": tf, "snapshot_id": new["snapshot_id"], "instrument_category": category,
            "event_time": new.get("source_end"), "knowledge_time": new.get("knowledge_time"), "preview": False}
    for pname, prof in new["profiles"].items():
        old_prof = (prev or {}).get("profiles", {}).get(pname, {}) if prev else {}
        old_ids = {c["id"]: c for c in _candidates(old_prof)} if old_prof else {}
        for c in _candidates(prof):
            label = f"{c['template']} {c['name']} ({c['scale']})"
            if c["id"] not in old_ids:
                events.append(dict(base, category="PATTERN_FORMATION", severity="info", profile=pname,
                                   condition_key=_h("FORM", sym, tf, pname, c["id"]),
                                   condition=f"New eligible count {c['template']} stage {c['stage']}/{c['expected_legs']}",
                                   title=f"{sym} {tf}: new {label}", evidence=[c["id"]]))
            else:
                old = old_ids[c["id"]]
                if old["lifecycle"] != "COMPLETED" and c["lifecycle"] == "COMPLETED":
                    events.append(dict(base, category="WAVE_CONFIRMATION", severity="success", profile=pname,
                                       condition_key=_h("DONE", sym, tf, pname, c["id"]),
                                       condition="All boundaries confirmed", title=f"{sym} {tf}: {label} completed",
                                       evidence=[c["id"]]))
                elif c["stage"] > old["stage"]:
                    events.append(dict(base, category="WAVE_CONFIRMATION", severity="info", profile=pname,
                                       condition_key=_h("STAGE", sym, tf, pname, c["id"], c["stage"]),
                                       condition=f"Boundary {c['labels'][-1]['label']} confirmed",
                                       title=f"{sym} {tf}: {label} wave {c['labels'][-1]['label']} confirmed",
                                       evidence=[c["id"]]))
            old = old_ids.get(c["id"], {})
            # CHANNEL (spec D4): new sustained (two-close) breaks of a prospective channel.
            # CHANNEL (spec D4): wick excursion, sustained (two-close) break and re-entry of a
            # prospective channel, each only when it occurs on the latest completed bar.
            seen_breaks = {(cb["channel_id"], e["type"], e["index"]) for cb in old.get("channel_breaks", []) or []
                           for e in cb["events"]}
            for cb in c.get("channel_breaks", []) or []:
                for e in cb["events"]:
                    if e["type"] not in CHANNEL_EVENT_TEXT or (cb["channel_id"], e["type"], e["index"]) in seen_breaks:
                        continue
                    if e["index"] != new.get("watermark_index"):
                        continue  # only events on the latest completed bar (no backlog flood)
                    what, phrase = CHANNEL_EVENT_TEXT[e["type"]]
                    key = ("CHAN", sym, tf, pname, c["id"], cb["channel_id"], e["index"]) if e["type"] == \
                        "SUSTAINED_BREAK" else ("CHAN", e["type"], sym, tf, pname, c["id"], cb["channel_id"], e["index"])
                    events.append(dict(base, category="CHANNEL", severity="info", profile=pname,
                                       condition_key=_h(*key),
                                       condition=f"{phrase} {e['side']} {cb['construction']} "
                                                 f"({cb['channel_id']}, p{cb['pages']})",
                                       title=f"{sym} {tf}: {label} channel {cb['construction']} {what} {e['side']}",
                                       evidence=[c["id"], cb["channel_id"]]))
            # RESEARCH_SETUP (spec D7): newly qualified third-leg research simulation.
            rs = c.get("research_setup") or {}
            old_rs = old.get("research_setup") or {}
            if rs.get("outcome") == "SIMULATED_QUALIFIED" and old_rs.get("dedupe_key") != rs.get("dedupe_key"):
                events.append(dict(base, category="RESEARCH_SETUP", severity="info", profile=pname,
                                   condition_key=_h("SETUP", rs["dedupe_key"]),
                                   condition=f"Third-leg research setup qualified ({rs.get('branch')})",
                                   title=f"{sym} {tf}: {label} research setup (simulation only)",
                                   evidence=[c["id"], rs["dedupe_key"]]))
            # A tracked setup (previously WATCH or qualified) that is rejected, cancelled or expires.
            if old_rs.get("outcome") in ("WATCH", "SIMULATED_QUALIFIED") and \
                    rs.get("outcome") in SETUP_END_TEXT and old_rs.get("dedupe_key") != rs.get("dedupe_key"):
                events.append(dict(base, category="RESEARCH_SETUP", severity="info", profile=pname,
                                   condition_key=_h("SETUPEND", rs["dedupe_key"]),
                                   condition=f"Research setup {SETUP_END_TEXT[rs['outcome']]}: {rs.get('reason')}",
                                   title=f"{sym} {tf}: {label} research setup {SETUP_END_TEXT[rs['outcome']]} "
                                         f"(simulation only)",
                                   evidence=[c["id"], rs["dedupe_key"]]))
            if c["id"] in old_ids:
                if old["certainty"] != "DISPUTED" and c["certainty"] == "DISPUTED":
                    events.append(dict(base, category="INVALIDATION", severity="warning", profile=pname,
                                       condition_key=_h("DISP", sym, tf, pname, c["id"]),
                                       condition="Transitioned to DISPUTED", title=f"{sym} {tf}: {label} disputed",
                                       evidence=[c["id"]]))
        new_ids = {c["id"] for c in _candidates(prof)}
        invalid_now = {c["id"]: c for c in prof.get("invalidated", [])}
        for oid, old in old_ids.items():
            if oid not in new_ids and oid in invalid_now:
                inv = invalid_now[oid].get("invalidated_by") or {}
                events.append(dict(base, category="INVALIDATION", severity="warning", profile=pname,
                                   supersedes={"evidence": oid},
                                   condition_key=_h("INV", sym, tf, pname, oid),
                                   condition=f"Mandatory rule {inv.get('rule_id', '?')} breached",
                                   title=f"{sym} {tf}: {old['template']} {old['name']} invalidated",
                                   evidence=[oid, inv.get("rule_id")]))
        old_scen = {s["scenario_id"]: s for s in (old_prof.get("scenarios", []) if old_prof else [])}
        for s in prof.get("scenarios", []):
            o = old_scen.get(s["scenario_id"])
            if o is None:
                events.append(dict(base, category="SCENARIO", severity="info", profile=pname,
                                   scenario_id=s["scenario_id"],
                                   condition_key=_h("SCN", s["scenario_id"], s["revision_digest"]),
                                   condition=f"Scenario {s['role']} created ({s['bias']})",
                                   title=f"{sym} {tf}: {s['role'].lower()} scenario {s['bias'].lower()}",
                                   evidence=[s["count_id"]]))
            elif o["status"] != s["status"]:
                sev = "warning" if s["status"] in ("INVALIDATED", "EXPIRED") else "info"
                events.append(dict(base, category="SCENARIO", severity=sev, profile=pname, scenario_id=s["scenario_id"],
                                   supersedes={"scenario": s["scenario_id"]} if sev == "warning" else None,
                                   condition_key=_h("SCNST", s["scenario_id"], s["status"]),
                                   condition=f"Scenario status {o['status']} -> {s['status']}",
                                   title=f"{sym} {tf}: scenario {s['status'].lower()}", evidence=[s["count_id"]]))
            elif o["revision_digest"] != s["revision_digest"]:
                events.append(dict(base, category="SCENARIO", severity="info", profile=pname, scenario_id=s["scenario_id"],
                                   condition_key=_h("SCNREV", s["scenario_id"], s["revision_digest"]),
                                   condition="Scenario materially revised",
                                   title=f"{sym} {tf}: scenario revised", evidence=[s["count_id"]]))
        # Zone touch / rejection on the latest completed bar.
        bars = new.get("chart", {}).get("bars", [])
        if bars:
            last = bars[-1]
            for s in prof.get("scenarios", []):
                for step in s.get("path", []):
                    for z in step.get("zones", []):
                        lo, hi = float(z["low"]), float(z["high"])
                        if last["l"] <= hi and last["h"] >= lo:
                            inside = lo <= last["c"] <= hi
                            kind = "touch" if inside else "rejection"
                            events.append(dict(base, category="FIBONACCI_ZONE", severity="info", profile=pname,
                                               scenario_id=s["scenario_id"],
                                               condition_key=_h("ZONE", s["scenario_id"], z["evidence_id"], kind),
                                               condition=f"Zone {z['evidence_id']} {kind} [{lo:g}, {hi:g}]",
                                               title=f"{sym} {tf}: Fibonacci zone {kind}",
                                               evidence=[z["evidence_id"]]))
    for e in events:
        e.setdefault("message", e["condition"] + ". Analysis only; no order is implied.")
        # Baseline: the stream's first snapshot describes pre-existing conditions, not changes.
        e["baseline"] = prev is None and e["category"] not in NEVER_BASELINED
    return events


def zone_approach_events(snapshot: Dict[str, Any], quote: Dict[str, Any], fraction: float = 0.5) -> List[Dict[str, Any]]:
    """Preview alerts from a live quote approaching a target zone (never confirmed-bar evidence)."""
    if not quote or not quote.get("available"):
        return []
    price = quote.get("bid")
    if price is None:
        return []
    sym, tf = snapshot["stream"]["symbol"], snapshot["stream"]["timeframe"]
    out = []
    for pname, prof in snapshot["profiles"].items():
        for s in prof.get("scenarios", []):
            for step in s.get("path", []):
                for z in step.get("zones", []):
                    lo, hi = float(z["low"]), float(z["high"])
                    width = hi - lo
                    near = (lo - fraction * width <= price < lo) or (hi < price <= hi + fraction * width)
                    if near:
                        out.append({"category": "FIBONACCI_ZONE", "severity": "info", "symbol": sym, "timeframe": tf,
                                    "profile": pname, "snapshot_id": snapshot["snapshot_id"],
                                    "scenario_id": s["scenario_id"], "preview": True,
                                    "instrument_category": snapshot["stream"].get("category"),
                                    "condition_key": _h("APPROACH", s["scenario_id"], z["evidence_id"]),
                                    "condition": f"PREVIEW: quote {price:g} approaching zone {z['evidence_id']}",
                                    "title": f"{sym} {tf}: approaching Fibonacci zone (preview)",
                                    "message": "Provisional quote-based alert; not confirmed by a completed bar.",
                                    "evidence": [z["evidence_id"]], "event_time": quote.get("time"),
                                    "knowledge_time": quote.get("time")})
    return out


def data_event(category: str, severity: str, condition: str, title: str, symbol: Optional[str] = None,
               timeframe: Optional[str] = None, key_parts: Sequence[Any] = ()) -> Dict[str, Any]:
    if category not in ("DATA_HEALTH", "COVERAGE", "RESEARCH_SETUP", "CHANNEL"):
        raise ValueError("data_event is for operational, setup or channel categories.")
    return {"category": category, "severity": severity, "symbol": symbol, "timeframe": timeframe, "profile": None,
            "snapshot_id": None, "preview": False, "condition": condition, "title": title,
            "message": condition, "condition_key": _h(category, symbol, timeframe, *key_parts),
            "evidence": [], "event_time": int(_time.time()), "knowledge_time": int(_time.time())}


# ---------------------------------------------------------------- emission

def emit(event: Dict[str, Any], now: Optional[datetime] = None) -> Dict[str, Any]:
    """Apply preferences, dedupe and cooldown; write alert and outbox row atomically."""
    if event["category"] not in CATEGORIES:
        raise ValueError(f"Unknown category {event['category']}")
    now = now or _now_dt()
    prefs = effective_prefs(event)
    if not prefs["enabled"] or event["category"] not in prefs["categories"]:
        return {"emitted": False, "reason": "Disabled by preferences."}
    if SEVERITY_ORDER[event["severity"]] < SEVERITY_ORDER[prefs["min_severity"]]:
        return {"emitted": False, "reason": "Below minimum severity."}
    if event.get("preview") and not prefs["preview_enabled"]:
        return {"emitted": False, "reason": "Preview alerts disabled."}
    if _in_quiet(prefs, now) and event["severity"] != "critical":
        return {"emitted": False, "reason": "Quiet period."}
    alert_key = _h(event["condition_key"], event.get("snapshot_id"), int(bool(event.get("preview"))))
    cooldown = (prefs.get("category_cooldown_seconds") or {}).get(event["category"], prefs["cooldown_seconds"])
    cutoff = (now - timedelta(seconds=int(cooldown))).isoformat()
    baseline = bool(event.get("baseline")) and bool(prefs.get("baseline_first_scan", True)) and \
        event["category"] not in NEVER_BASELINED
    state = "BASELINE" if baseline else "NEW"
    with store.connect() as c:
        if c.execute("SELECT 1 FROM ew_alerts WHERE alert_key=?", (alert_key,)).fetchone():
            return {"emitted": False, "reason": "Duplicate (same condition and snapshot)."}
        recent = c.execute("SELECT id, repeat_count, severity FROM ew_alerts WHERE condition_key=? AND created_at>=? "
                           "ORDER BY id DESC LIMIT 1", (event["condition_key"], cutoff)).fetchone()
        if recent is not None:
            repeats = recent["repeat_count"] + 1
            severity = recent["severity"]
            if repeats >= int(prefs["escalate_after_repeats"]) and SEVERITY_ORDER[severity] < 1:
                severity = "warning"
            c.execute("UPDATE ew_alerts SET repeat_count=?, severity=? WHERE id=?", (repeats, severity, recent["id"]))
            return {"emitted": False, "reason": "Cooldown: folded into existing alert.", "alert_id": recent["id"],
                    "repeat_count": repeats}
        cur = c.execute(
            "INSERT INTO ew_alerts (alert_key, condition_key, category, severity, symbol, timeframe, profile, snapshot_id, "
            "scenario_id, evidence, condition, title, message, preview, event_time, knowledge_time, created_at, state, "
            "priority, expires_at, baseline, instrument_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (alert_key, event["condition_key"], event["category"], event["severity"], event.get("symbol"),
             event.get("timeframe"), event.get("profile"), event.get("snapshot_id"), event.get("scenario_id"),
             json.dumps(event.get("evidence", [])), event["condition"], event["title"], event["message"],
             int(bool(event.get("preview"))), event.get("event_time"), event.get("knowledge_time"), now.isoformat(),
             state, priority(event), expires_at(event, now), int(baseline), event.get("instrument_id")))
        alert_id = cur.lastrowid
        _audit(c, alert_id, None, state, "first snapshot of stream (pre-existing condition)" if baseline else None)
        if baseline:
            c.execute("UPDATE ew_alerts SET delivery_state='BASELINE_NOT_SENT' WHERE id=?", (alert_id,))
        else:
            c.execute("INSERT OR IGNORE INTO ew_outbox (alert_id, channel, state, created_at, next_attempt_at) "
                      "VALUES (?,?,?,?,?)", (alert_id, "in_app", "PENDING", now.isoformat(), 0))
        superseded = _supersede(c, event, alert_id)
    return {"emitted": True, "alert_id": alert_id, "alert_key": alert_key, "baseline": baseline,
            "superseded": superseded}


def _supersede(c: Any, event: Dict[str, Any], alert_id: int) -> int:
    hint = event.get("supersedes") or {}
    if not hint:
        return 0
    marks = ",".join("?" * len(ACTIVE_STATES)) + ",?"
    if hint.get("scenario"):
        rows = c.execute(f"SELECT id, state FROM ew_alerts WHERE scenario_id=? AND id!=? AND state IN ({marks})",
                         (hint["scenario"], alert_id, *ACTIVE_STATES, "BASELINE")).fetchall()
    else:
        rows = c.execute(f"SELECT id, state FROM ew_alerts WHERE symbol=? AND timeframe=? AND evidence LIKE ? AND id!=? "
                         f"AND category!='INVALIDATION' AND state IN ({marks})",
                         (event.get("symbol"), event.get("timeframe"), f'%"{hint["evidence"]}"%', alert_id,
                          *ACTIVE_STATES, "BASELINE")).fetchall()
    for r in rows:
        c.execute("UPDATE ew_alerts SET state='SUPERSEDED' WHERE id=?", (r["id"],))
        _audit(c, r["id"], r["state"], "SUPERSEDED", f"superseded by alert {alert_id}: {event['title']}")
    return len(rows)


def expire_alerts(now: Optional[datetime] = None) -> int:
    """Informational alerts past their lifetime become EXPIRED (auditable; never deleted)."""
    now_iso = (now or _now_dt()).isoformat()
    with store.connect() as c:
        rows = c.execute("SELECT id, state FROM ew_alerts WHERE expires_at IS NOT NULL AND expires_at<=? AND state IN "
                         "('NEW','READ','SNOOZED','BASELINE')", (now_iso,)).fetchall()
        for r in rows:
            c.execute("UPDATE ew_alerts SET state='EXPIRED' WHERE id=?", (r["id"],))
            _audit(c, r["id"], r["state"], "EXPIRED", "lifetime elapsed")
    return len(rows)


_EXPIRY = {"last": 0.0, "lock": threading.Lock()}
EXPIRY_INTERVAL_SECONDS = 30.0


def _maybe_expire() -> None:
    """Expiry write from the read path at most every 30 s, and never waiting behind another writer."""
    now = _time.monotonic()
    if now - _EXPIRY["last"] < EXPIRY_INTERVAL_SECONDS or not _EXPIRY["lock"].acquire(blocking=False):
        return
    try:
        if not store._lock.acquire(blocking=False):
            return                      # the scanner is writing; its own pass runs expire_alerts()
        try:
            expire_alerts()
            _EXPIRY["last"] = now
        finally:
            store._lock.release()
    finally:
        _EXPIRY["lock"].release()


def audit_trail(alert_id: int) -> List[Dict[str, Any]]:
    with store.read() as c:
        return [dict(r) for r in c.execute("SELECT from_state, to_state, reason, at FROM ew_alert_audit WHERE alert_id=? "
                                           "ORDER BY id", (alert_id,))]


def emit_all(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [emit(e) for e in events]


# ---------------------------------------------------------------- delivery

def _default_publisher(alert: Dict[str, Any]) -> None:
    from services import notification_service

    severity = alert["severity"] if alert["severity"] in notification_service.SEVERITIES else "info"
    notification_service.publish(
        "elliott_wave", alert["title"], alert["message"], severity=severity,
        dedupe_key=f"elliott_wave:{alert['alert_key']}",
        data={"alert_id": alert["id"], "category": alert["category"], "symbol": alert["symbol"],
              "timeframe": alert["timeframe"], "profile": alert["profile"], "snapshot_id": alert["snapshot_id"],
              "scenario_id": alert["scenario_id"], "preview": bool(alert["preview"]),
              "link": f"/elliott-wave?symbol={alert['symbol'] or ''}&timeframe={alert['timeframe'] or ''}"
                      f"&snapshot={alert['snapshot_id'] or ''}"})


def deliver_pending(publisher: Optional[Callable[[Dict[str, Any]], None]] = None, now: Optional[float] = None,
                    limit: int = 200) -> Dict[str, int]:
    """Drain the outbox. Idempotent: the notification dedupe key is the alert key."""
    publisher = publisher or _default_publisher
    now = _time.time() if now is None else now
    stats = {"delivered": 0, "failed": 0, "retry": 0}
    with store.connect() as c:
        rows = c.execute("SELECT o.id AS outbox_id, o.attempts, a.* FROM ew_outbox o JOIN ew_alerts a ON a.id=o.alert_id "
                         "WHERE o.state='PENDING' AND (o.next_attempt_at IS NULL OR o.next_attempt_at<=?) "
                         "ORDER BY o.id LIMIT ?", (now, limit)).fetchall()
    for r in rows:
        alert = dict(r)
        try:
            publisher(alert)
        except Exception as error:  # delivery failure never stops analysis
            attempts = r["attempts"] + 1
            state = "FAILED" if attempts >= MAX_ATTEMPTS else "PENDING"
            with store.connect() as c:
                c.execute("UPDATE ew_outbox SET attempts=?, state=?, last_error=?, next_attempt_at=? WHERE id=?",
                          (attempts, state, type(error).__name__ + ": " + str(error)[:200], now + 2 ** attempts * 5,
                           r["outbox_id"]))
                c.execute("UPDATE ew_alerts SET delivery_state=? WHERE id=?",
                          ("FAILED" if state == "FAILED" else "RETRYING", r["id"]))
            stats["failed" if state == "FAILED" else "retry"] += 1
            continue
        with store.connect() as c:
            c.execute("UPDATE ew_outbox SET attempts=attempts+1, state='DELIVERED', delivered_at=? WHERE id=?",
                      (store.utc_now(), r["outbox_id"]))
            c.execute("UPDATE ew_alerts SET delivery_state='DELIVERED' WHERE id=?", (r["id"],))
        stats["delivered"] += 1
    return stats


def delivery_diagnostics() -> Dict[str, Any]:
    with store.connect() as c:
        counts = {r["state"]: r["n"] for r in c.execute("SELECT state, COUNT(*) AS n FROM ew_outbox GROUP BY state")}
        failures = [dict(r) for r in c.execute("SELECT id, alert_id, channel, attempts, last_error, created_at FROM "
                                               "ew_outbox WHERE state!='DELIVERED' ORDER BY id DESC LIMIT 20")]
    return {"outbox": counts, "recent_problems": failures,
            "channels": {"in_app": "configured (existing notification service)",
                         "email": "not configured", "telegram": "not configured", "push": "not configured"}}


# ---------------------------------------------------------------- feed and actions

def feed(category: Optional[str] = None, symbol: Optional[str] = None, timeframe: Optional[str] = None,
         state: Optional[str] = None, unread_only: bool = False, include_preview: bool = True,
         limit: int = 100, offset: int = 0, active_only: bool = True, priority_max: Optional[int] = None,
         instrument_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Default view: active alerts (NEW, READ, ACKNOWLEDGED, due SNOOZED). Baseline, expired, superseded
    and resolved alerts remain queryable with ``state=`` or ``active_only=False``.
    """
    _maybe_expire()
    where, args = [], []
    if active_only and not state:
        where.append("state IN ('NEW','READ','ACKNOWLEDGED','SNOOZED')")
        # Past-lifetime alerts are hidden even before the (throttled) expiry write marks them.
        where.append("(expires_at IS NULL OR expires_at>? OR state='ACKNOWLEDGED')")
        args.append(_now_dt().isoformat())
    if priority_max is not None:
        where.append("priority<=?")
        args.append(int(priority_max))
    for col, val in (("category", category), ("symbol", symbol), ("timeframe", timeframe), ("state", state),
                     ("instrument_id", instrument_id)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    if unread_only:
        where.append("state='NEW'")
    if not include_preview:
        where.append("preview=0")
    now = store.utc_now()
    where.append("(snoozed_until IS NULL OR snoozed_until<=? OR state!='SNOOZED')")
    args.append(now)
    clause = "WHERE " + " AND ".join(where)
    with store.read() as c:
        total = c.execute(f"SELECT COUNT(*) FROM ew_alerts {clause}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM ew_alerts {clause} ORDER BY id DESC LIMIT ? OFFSET ?",
                         args + [int(limit), int(offset)]).fetchall()
        unread = c.execute("SELECT COUNT(*) FROM ew_alerts WHERE state='NEW'").fetchone()[0]
        by_state = {r["state"]: r["n"] for r in c.execute("SELECT state, COUNT(*) AS n FROM ew_alerts GROUP BY state")}
    items = []
    for r in rows:
        d = dict(r)
        d["evidence"] = json.loads(d["evidence"] or "[]")
        d["preview"] = bool(d["preview"])
        items.append(d)
    return {"total": total, "unread": unread, "items": items, "by_state": by_state}


def _set_state(ids: Sequence[int], state: str, only_from: Optional[Sequence[str]] = None, **extra: Any) -> int:
    if not ids:
        return 0
    sets = ["state=?"] + [f"{k}=?" for k in extra]
    vals = [state] + list(extra.values())
    with store.connect() as c:
        rows = c.execute(f"SELECT id, state FROM ew_alerts WHERE id IN ({','.join('?' * len(ids))})", list(ids)).fetchall()
        changed = 0
        for r in rows:
            if only_from is not None and r["state"] not in only_from:
                continue
            c.execute(f"UPDATE ew_alerts SET {','.join(sets)} WHERE id=?", vals + [r["id"]])
            _audit(c, r["id"], r["state"], state, "operator action")
            changed += 1
        return changed


def mark_read(ids: Sequence[int]) -> int:
    return _set_state(ids, "READ", only_from=("NEW",))


def acknowledge(ids: Sequence[int]) -> int:
    return _set_state(ids, "ACKNOWLEDGED", acknowledged_at=store.utc_now())


def snooze(ids: Sequence[int], minutes: int) -> int:
    if minutes <= 0 or minutes > 7 * 24 * 60:
        raise ValueError("Snooze must be between 1 minute and 7 days.")
    until = (_now_dt() + timedelta(minutes=minutes)).isoformat()
    return _set_state(ids, "SNOOZED", snoozed_until=until)


def resolve(ids: Sequence[int]) -> int:
    return _set_state(ids, "RESOLVED", resolved_at=store.utc_now())
