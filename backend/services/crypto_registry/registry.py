"""
Crypto instrument registry: builds and maintains the crypto universe from ONE discovery result.

``sync_discovery(result)`` takes the dict returned by the existing ``ReadOnlyMT5Port.discover()``
(the Elliott scanner passes its own result through; nothing here enumerates symbols, contacts MT5
or calls ``symbol_select``). Every symbol that shows crypto evidence is classified
(``classification``), stored under its EXACT broker name with a stable instrument ID, and compared
with the previous state so additions, removals, reappearances, contract changes, classification
changes and Market Watch selection changes are recorded as events.

Flags
-----
* analysis: defaults ON only for active CONFIRMED instruments; the operator may enable it for
  active CONFIRMED or PROBABLE instruments, never for CONFLICT / UNSUPPORTED / removed ones.
* paper trading: defaults OFF; the operator may enable it only for active CONFIRMED instruments.
* demo execution: LOCKED OFF. There is no setter; the store's schema forces it to 0.
An operator choice is kept across syncs but forced off (with an event) when the instrument stops
being eligible; it is not switched back on automatically when it becomes eligible again.

Hidden symbols (not in Market Watch) are recorded with ``selection_status = DISCOVERED_NOT_SELECTED``.
"""

from __future__ import annotations

import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from . import store
from .classification import (CONFIRMED, PROBABLE, STATUSES, TRADE_MODE_NAMES, assets, classify)

NAMESPACE_ENV_VAR = "TRADEPILOT_CRYPTO_REGISTRY_NAMESPACE"
TARGET_TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")
IN_MARKET_WATCH, DISCOVERED_NOT_SELECTED, VISIBILITY_UNKNOWN = (
    "IN_MARKET_WATCH", "DISCOVERED_NOT_SELECTED", "VISIBILITY_UNKNOWN")
DEMO_LOCK = ("Locked off: demo execution does not exist in this phase, requires the separate demo account and "
             "explicit approval, and is never enabled by discovery.")
ACCOUNT_PERMISSION = ("NOT_CHECKED: account trading permission needs account_info on the separate demo account; "
                      "it is forbidden on the read-only analysis terminal.")
SESSIONS_UNVERIFIED = {"status": "UNVERIFIED", "source": None,
                       "note": "Trading session times are not exposed by the MetaTrader5 Python API; they are to be "
                               "inferred per symbol from its own bar data (later slice)."}

# Contract fields compared for SPEC_CHANGED. Quote-driven values (spread, tick values that follow the
# price when the profit currency differs from the deposit currency) are stored but not compared.
CONTRACT_FIELDS = ("path", "description", "currency_base", "currency_profit", "currency_margin", "trade_calc_mode",
                   "trade_mode", "trade_exemode", "digits", "point", "trade_tick_size", "trade_contract_size",
                   "volume_min", "volume_max", "volume_step", "trade_stops_level", "trade_freeze_level",
                   "expiration_time", "spread_float", "custom", "exchange", "isin", "basis")
VOLATILE_FIELDS = ("trade_tick_value", "trade_tick_value_profit", "trade_tick_value_loss", "spread")


class RegistryError(ValueError):
    """An operator request the registry refuses (unknown instrument, ineligible flag)."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def namespace() -> str:
    return (os.environ.get(NAMESPACE_ENV_VAR) or "default").strip() or "default"


def instrument_id(ns: str, symbol: str) -> str:
    """Stable ID from the namespace and the EXACT broker symbol (case and suffix significant)."""
    return "CRY-" + hashlib.sha256(f"{ns}\x00{symbol}".encode("utf-8")).hexdigest()[:16].upper()


def _contract(meta: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    contract = {f: meta.get(f) for f in CONTRACT_FIELDS}
    contract["trade_mode_name"] = TRADE_MODE_NAMES.get(meta.get("trade_mode"))
    digest = hashlib.sha256(store.dumps(contract).encode("utf-8")).hexdigest()
    contract["quote_driven"] = {f: meta.get(f) for f in VOLATILE_FIELDS}
    return contract, digest


def _selection(meta: Dict[str, Any]) -> str:
    visible = meta.get("visible")
    if visible is None:
        return VISIBILITY_UNKNOWN
    return IN_MARKET_WATCH if visible else DISCOVERED_NOT_SELECTED


def _eligible(classification: str, active: bool) -> Dict[str, bool]:
    return {"analysis": active and classification in (CONFIRMED, PROBABLE),
            "paper": active and classification == CONFIRMED, "demo_execution": False}


def _flags(classification: str, active: bool, prev: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    eligible = _eligible(classification, active)
    if prev is None or prev["analysis_source"] == "DEFAULT":
        analysis, a_src = active and classification == CONFIRMED, "DEFAULT"
    else:
        analysis, a_src = bool(prev["analysis_enabled"]) and eligible["analysis"], "USER"
    if prev is None or prev["paper_source"] == "DEFAULT":
        paper, p_src = False, "DEFAULT"
    else:
        paper, p_src = bool(prev["paper_enabled"]) and eligible["paper"], "USER"
    return {"analysis_enabled": analysis, "analysis_source": a_src, "paper_enabled": paper, "paper_source": p_src}


def _diff(old: Dict[str, Any], new: Dict[str, Any]) -> Dict[str, Any]:
    return {k: {"from": old.get(k), "to": new.get(k)} for k in sorted(set(old) | set(new))
            if k != "quote_driven" and old.get(k) != new.get(k)}


def sync_discovery(result: Dict[str, Any], ns: Optional[str] = None) -> Dict[str, Any]:
    """Apply one ``ReadOnlyMT5Port.discover()`` result to the registry (one transaction)."""
    ns = ns or namespace()
    if not result or not result.get("ok"):
        return {"ok": False, "reason": "Discovery failed; the registry was not changed.",
                "error": (result or {}).get("error")}
    symbols = result.get("symbols") or []
    at, sync_id = _now(), uuid.uuid4().hex[:12]
    complete = bool(result.get("complete", True)) and len(symbols) > 0
    seen_names = {s.get("name") for s in symbols if s.get("name")}
    counts = {"discovered": len(symbols), "candidates": 0, "added": 0, "reappeared": 0, "spec_changed": 0,
              "classification_changed": 0, "selection_changed": 0, "removed": 0, "flags_forced_off": 0,
              "by_classification": {s: 0 for s in STATUSES}}
    duplicates = sorted({n for n in seen_names if sum(1 for s in symbols if s.get("name") == n) > 1})

    with store.connect() as conn:
        existing = store.all_instruments(conn, ns)
        candidates = set()
        for meta in symbols:
            name = meta.get("name")
            if not name or name in duplicates:
                continue
            verdict = classify(meta)
            if verdict is None:
                continue
            candidates.add(name)
            counts["candidates"] += 1
            counts["by_classification"][verdict["status"]] += 1
            iid = instrument_id(ns, name)
            prev = existing.get(name)
            contract, digest = _contract(meta)
            fields = [f for f in CONTRACT_FIELDS + VOLATILE_FIELDS if meta.get(f) is not None]
            provenance = {"source": "MT5 symbols_get() via ReadOnlyMT5Port.discover()", "sync_id": sync_id,
                          "observed_at": at, "fields_reported": fields,
                          "fields_missing": [f for f in CONTRACT_FIELDS if meta.get(f) is None],
                          "classification_basis": "broker metadata (path, trade_calc_mode, expiration_time) "
                                                  "plus description/name hints"}
            selection = _selection(meta)
            flags = _flags(verdict["status"], True, prev)
            row = {
                "instrument_id": iid, "namespace": ns, "symbol": name, "description": meta.get("description"),
                "classification": verdict["status"], "classification_reason": verdict["reason"],
                "evidence": store.dumps(verdict["evidence"]), "assets": store.dumps(assets(meta)),
                "contract": store.dumps(contract), "contract_hash": digest, "provenance": store.dumps(provenance),
                "sessions": store.dumps(SESSIONS_UNVERIFIED if prev is None else prev["sessions"]),
                "timeframes": store.dumps({"target": list(TARGET_TIMEFRAMES), "verified": []} if prev is None
                                          else prev["timeframes"]),
                "data_availability": store.dumps({tf: "NOT_CHECKED" for tf in TARGET_TIMEFRAMES} if prev is None
                                                 else prev["data_availability"]),
                "data_quality": store.dumps({"status": "NOT_ASSESSED"} if prev is None else prev["data_quality"]),
                "selection_status": selection, "symbol_trade_mode": TRADE_MODE_NAMES.get(meta.get("trade_mode")),
                "active": 1, "status_reason": None, "analysis_enabled": int(flags["analysis_enabled"]),
                "analysis_source": flags["analysis_source"], "paper_enabled": int(flags["paper_enabled"]),
                "paper_source": flags["paper_source"], "last_seen_at": at, "removed_at": None,
            }
            if prev is None:
                row.update(first_seen_at=at, last_metadata_update=at)
                cols = ", ".join(row)
                conn.execute(f"INSERT INTO cr_instruments ({cols}) VALUES ({', '.join('?' * len(row))})",
                             tuple(row.values()))
                counts["added"] += 1
                store.add_event(conn, iid, name, "ADDED", {"classification": verdict["status"],
                                                           "reason": verdict["reason"], "selection": selection,
                                                           "analysis_enabled": flags["analysis_enabled"],
                                                           "paper_enabled": False, "demo_execution_enabled": False},
                                sync_id, at)
                continue
            changed_meta = False
            if not prev["active"]:
                counts["reappeared"] += 1
                store.add_event(conn, iid, name, "REAPPEARED", {"removed_at": prev["removed_at"]}, sync_id, at)
            if prev["contract_hash"] != digest:
                changed_meta = True
                counts["spec_changed"] += 1
                store.add_event(conn, iid, name, "SPEC_CHANGED", _diff(prev["contract"], contract), sync_id, at)
            if prev["classification"] != verdict["status"]:
                changed_meta = True
                counts["classification_changed"] += 1
                store.add_event(conn, iid, name, "CLASSIFICATION_CHANGED",
                                {"from": prev["classification"], "to": verdict["status"],
                                 "reason": verdict["reason"]}, sync_id, at)
            if prev["selection_status"] != selection:
                counts["selection_changed"] += 1
                store.add_event(conn, iid, name, "SELECTION_CHANGED",
                                {"from": prev["selection_status"], "to": selection}, sync_id, at)
            counts["flags_forced_off"] += _flag_events(conn, prev, flags, verdict["status"], True, sync_id, at)
            row["last_metadata_update"] = at if changed_meta else prev["last_metadata_update"]
            sets = ", ".join(f"{k} = ?" for k in row if k not in ("instrument_id",))
            conn.execute(f"UPDATE cr_instruments SET {sets} WHERE instrument_id = ?",
                         tuple(v for k, v in row.items() if k != "instrument_id") + (iid,))

        removals_skipped = None
        if not complete:
            removals_skipped = ("Discovery was empty or reported incomplete (symbols_total differs); instruments "
                                "not returned are NOT marked removed.")
        else:
            for name, prev in existing.items():
                if not prev["active"] or name in candidates:
                    continue
                still_listed = name in seen_names and name not in duplicates
                reason = ("Still listed by the broker but no longer shows crypto evidence." if still_listed
                          else "No longer returned by the broker's symbol list.")
                kind = "NO_LONGER_CRYPTO" if still_listed else "REMOVED"
                flags = _flags(prev["classification"], False, prev)
                counts["flags_forced_off"] += _flag_events(conn, prev, flags, prev["classification"], False,
                                                           sync_id, at)
                conn.execute("UPDATE cr_instruments SET active = 0, status_reason = ?, removed_at = ?, "
                             "analysis_enabled = ?, paper_enabled = ? WHERE instrument_id = ?",
                             (reason, at, int(flags["analysis_enabled"]), int(flags["paper_enabled"]),
                              prev["instrument_id"]))
                counts["removed"] += 1
                store.add_event(conn, prev["instrument_id"], name, kind, {"reason": reason}, sync_id, at)

        summary = {**counts, "complete": complete, "removals_skipped": removals_skipped,
                   "duplicate_names_ignored": duplicates, "namespace": ns}
        conn.execute("INSERT INTO cr_syncs (sync_id, namespace, at, summary) VALUES (?,?,?,?)",
                     (sync_id, ns, at, store.dumps(summary)))
    return {"ok": True, "sync_id": sync_id, "at": at, **summary}


def _flag_events(conn: Any, prev: Dict[str, Any], flags: Dict[str, Any], classification: str, active: bool,
                 sync_id: str, at: str) -> int:
    forced = 0
    for flag in ("analysis_enabled", "paper_enabled"):
        before, after = bool(prev[flag]), bool(flags[flag])
        if before == after:
            continue
        source = flags[flag.replace("_enabled", "_source")]
        kind = "FLAG_FORCED_OFF" if (source == "USER" and before and not after) else "FLAG_DEFAULT_CHANGED"
        forced += kind == "FLAG_FORCED_OFF"
        store.add_event(conn, prev["instrument_id"], prev["symbol"], kind,
                        {"flag": flag, "from": before, "to": after, "classification": classification,
                         "active": active}, sync_id, at)
    return forced


# ---------------- reads ----------------

def _present(row: Dict[str, Any]) -> Dict[str, Any]:
    eligible = _eligible(row["classification"], row["active"])
    mode = row.get("symbol_trade_mode")
    row["eligibility"] = {**eligible, "demo_execution_lock": DEMO_LOCK}
    row["symbol_tradeable"] = {"value": None if mode is None else mode == "FULL", "trade_mode": mode,
                               "source": "symbol_info.trade_mode (symbol level only)",
                               "account_permission": ACCOUNT_PERMISSION}
    return row


def list_instruments(classification: Optional[str] = None, selection_status: Optional[str] = None,
                     active: Optional[bool] = None, analysis_enabled: Optional[bool] = None,
                     paper_enabled: Optional[bool] = None, asset: Optional[str] = None,
                     search: Optional[str] = None, limit: int = 200, offset: int = 0,
                     ns: Optional[str] = None) -> Dict[str, Any]:
    with store.read() as conn:
        rows = [] if conn is None else list(store.all_instruments(conn, ns or namespace()).values())

    def keep(r: Dict[str, Any]) -> bool:
        if classification and r["classification"] != classification.upper():
            return False
        if selection_status and r["selection_status"] != selection_status.upper():
            return False
        for key, want in (("active", active), ("analysis_enabled", analysis_enabled),
                          ("paper_enabled", paper_enabled)):
            if want is not None and r[key] != want:
                return False
        if asset:
            values = {str(r["assets"]["base"].get("value") or "").lower(),
                      str(r["assets"]["quote"].get("value") or "").lower()}
            if asset.lower() not in values:
                return False
        if search:
            text = f"{r['symbol']} {r.get('description') or ''}".lower()
            if search.lower() not in text:
                return False
        return True

    matched = sorted((r for r in rows if keep(r)), key=lambda r: r["symbol"])
    limit = max(1, min(int(limit), 2000))
    offset = max(0, int(offset))
    return {"total": len(matched), "limit": limit, "offset": offset,
            "items": [_present(r) for r in matched[offset:offset + limit]]}


def get_instrument(iid: str) -> Optional[Dict[str, Any]]:
    with store.read() as conn:
        row = None if conn is None else conn.execute(
            "SELECT * FROM cr_instruments WHERE instrument_id = ?", (iid,)).fetchone()
    return _present(store.row_to_dict(row)) if row else None


def summary(ns: Optional[str] = None) -> Dict[str, Any]:
    ns = ns or namespace()
    with store.read() as conn:
        rows = [] if conn is None else list(store.all_instruments(conn, ns).values())
        last = None if conn is None else conn.execute("SELECT * FROM cr_syncs WHERE namespace = ? ORDER BY at DESC, rowid DESC LIMIT 1",
                            (ns,)).fetchone()
    by_cls: Dict[str, int] = {s: 0 for s in STATUSES}
    by_sel: Dict[str, int] = {}
    for r in rows:
        if r["active"]:
            by_cls[r["classification"]] += 1
            by_sel[r["selection_status"]] = by_sel.get(r["selection_status"], 0) + 1
    return {"namespace": ns, "instruments": len(rows), "active": sum(r["active"] for r in rows),
            "inactive": sum(not r["active"] for r in rows), "active_by_classification": by_cls,
            "active_by_selection": by_sel, "analysis_enabled": sum(r["analysis_enabled"] for r in rows),
            "paper_enabled": sum(r["paper_enabled"] for r in rows), "demo_execution_enabled": 0,
            "demo_execution_lock": DEMO_LOCK,
            "last_sync": None if last is None else {"sync_id": last["sync_id"], "at": last["at"],
                                                     **json.loads(last["summary"])}}


# ---------------- operator flags (analysis and paper only) ----------------

def set_flags(iid: str, analysis: Optional[bool] = None, paper: Optional[bool] = None,
              actor: str = "operator") -> Dict[str, Any]:
    """Set the analysis and/or paper flag. There is deliberately no demo-execution parameter."""
    if analysis is None and paper is None:
        raise RegistryError("Nothing to change: give analysis and/or paper.")
    at = _now()
    if not store.db_path().exists():
        raise RegistryError(f"Unknown instrument {iid}.")
    with store.connect() as conn:
        raw = conn.execute("SELECT * FROM cr_instruments WHERE instrument_id = ?", (iid,)).fetchone()
        if raw is None:
            raise RegistryError(f"Unknown instrument {iid}.")
        row = store.row_to_dict(raw)
        eligible = _eligible(row["classification"], row["active"])
        if analysis and not eligible["analysis"]:
            raise RegistryError(f"Analysis cannot be enabled for {row['symbol']}: classification "
                                f"{row['classification']}, {'active' if row['active'] else 'inactive'}. "
                                "Only active CONFIRMED or PROBABLE instruments are eligible.")
        if paper and not eligible["paper"]:
            raise RegistryError(f"Paper trading cannot be enabled for {row['symbol']}: only active CONFIRMED "
                                f"instruments are eligible (this one is {row['classification']}, "
                                f"{'active' if row['active'] else 'inactive'}).")
        for flag, value in (("analysis", analysis), ("paper", paper)):
            if value is None:
                continue
            conn.execute(f"UPDATE cr_instruments SET {flag}_enabled = ?, {flag}_source = 'USER' "
                         "WHERE instrument_id = ?", (int(value), iid))
            store.add_event(conn, iid, row["symbol"], "FLAG_SET",
                            {"flag": f"{flag}_enabled", "from": row[f"{flag}_enabled"], "to": bool(value),
                             "actor": actor}, None, at)
    return get_instrument(iid)  # type: ignore[return-value]


# ---------------- data status (written by the crypto data engine, Slice 2) ----------------

def record_data_status(iid: str, verified_timeframes: List[str], data_availability: Dict[str, Any],
                       data_quality: Dict[str, Any], sessions: Optional[Dict[str, Any]] = None) -> bool:
    """
    Store the data engine's view of one instrument: verified timeframes, per-timeframe availability,
    quality, and (when profiled) observed sessions. Never changes classification, contract, flags or
    lifecycle. Returns False for an unknown instrument.
    """
    if not store.db_path().exists():
        return False
    with store.connect() as conn:
        raw = conn.execute("SELECT timeframes, sessions FROM cr_instruments WHERE instrument_id = ?", (iid,)).fetchone()
        if raw is None:
            return False
        timeframes = json.loads(raw["timeframes"])
        timeframes["target"] = list(TARGET_TIMEFRAMES)
        timeframes["verified"] = [tf for tf in TARGET_TIMEFRAMES if tf in verified_timeframes]
        new_sessions = sessions if sessions is not None else json.loads(raw["sessions"])
        conn.execute("UPDATE cr_instruments SET timeframes = ?, data_availability = ?, data_quality = ?, sessions = ? "
                     "WHERE instrument_id = ?", (store.dumps(timeframes), store.dumps(data_availability),
                                                 store.dumps(data_quality), store.dumps(new_sessions), iid))
    return True
