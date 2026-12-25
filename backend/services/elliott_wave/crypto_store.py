"""
Instrument-keyed storage of multi-instrument crypto Elliott analysis (Slice 3), in the existing Elliott
store (``elliott_wave.db``; tables ``ew_ci_*`` created by the store's additive schema, version 3).

Every row is keyed by the stable crypto instrument ID (plus timeframe), never by the display symbol
alone, so two instruments, even with the same symbol in different namespaces or identical prices, can
never share a snapshot, scenario, stream state or event. The legacy symbol-keyed tables of the Elliott
scanner (``ew_streams``, ``ew_snapshots``, ``ew_scenarios``) are not touched.

Reads never create the database: when the file does not exist they return empty results.
"""

from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from . import store

STREAM_JSON = ("summary",)


def _exists() -> bool:
    return store.db_path().exists()


def _j(v: Any) -> str:
    return json.dumps(v, sort_keys=True, default=str)


# ---------------- streams ----------------

def get_stream(instrument_id: str, timeframe: str) -> Optional[Dict[str, Any]]:
    if not _exists():
        return None
    with store.read() as c:
        r = c.execute("SELECT * FROM ew_ci_streams WHERE instrument_id=? AND timeframe=?",
                      (instrument_id, timeframe)).fetchone()
    return _stream(r) if r else None


def _stream(r: Any) -> Dict[str, Any]:
    d = dict(r)
    d["summary"] = json.loads(d["summary"]) if d.get("summary") else None
    d["actionable"] = bool(d["actionable"])
    return d


def upsert_stream(instrument_id: str, timeframe: str, symbol: str, **fields: Any) -> None:
    fields = dict(fields)
    if "summary" in fields:
        fields["summary"] = None if fields["summary"] is None else _j(fields["summary"])
    if "actionable" in fields:
        fields["actionable"] = int(bool(fields["actionable"]))
    fields["updated_at"] = store.utc_now()
    with store.connect() as c:
        exists = c.execute("SELECT 1 FROM ew_ci_streams WHERE instrument_id=? AND timeframe=?",
                           (instrument_id, timeframe)).fetchone()
        if exists:
            sets = ", ".join(f"{k}=?" for k in fields)
            c.execute(f"UPDATE ew_ci_streams SET symbol=?, {sets} WHERE instrument_id=? AND timeframe=?",
                      (symbol, *fields.values(), instrument_id, timeframe))
        else:
            fields.setdefault("status", "PENDING")
            cols = ["instrument_id", "timeframe", "symbol", *fields]
            c.execute(f"INSERT INTO ew_ci_streams ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                      (instrument_id, timeframe, symbol, *fields.values()))


def list_streams(instrument_id: Optional[str] = None, timeframe: Optional[str] = None,
                 status: Optional[str] = None) -> List[Dict[str, Any]]:
    if not _exists():
        return []
    where, args = [], []
    for col, val in (("instrument_id", instrument_id), ("timeframe", timeframe), ("status", status)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with store.read() as c:
        rows = c.execute(f"SELECT * FROM ew_ci_streams {clause} ORDER BY symbol, instrument_id, timeframe",
                         args).fetchall()
    return [_stream(r) for r in rows]


# ---------------- snapshots and scenarios ----------------

def save_snapshot(snapshot: Dict[str, Any], analysis_digest: str, analysis_status: str, actionable: bool) -> bool:
    """Idempotent by snapshot_id. Scenarios are stored as revisions keyed by instrument and digest."""
    iid = snapshot["stream"]["instrument_id"]
    sym, tf = snapshot["stream"]["symbol"], snapshot["stream"]["timeframe"]
    now = store.utc_now()
    with store.connect() as c:
        cur = c.execute("INSERT OR IGNORE INTO ew_ci_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (snapshot["snapshot_id"], iid, sym, tf, snapshot.get("knowledge_time"),
                         snapshot.get("source_end"), analysis_digest, analysis_status, int(bool(actionable)),
                         snapshot["output_hash"], snapshot["engine_version"], snapshot["source_kind"], _j(snapshot),
                         now))
        for pname, prof in snapshot["profiles"].items():
            for s in prof.get("scenarios", []):
                c.execute("INSERT OR IGNORE INTO ew_ci_scenarios VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                          (f"{iid}:{s['scenario_id']}:{s['revision_digest']}:{s['status']}", iid, s["scenario_id"],
                           snapshot["snapshot_id"], sym, tf, pname, s["role"], s["status"],
                           snapshot.get("knowledge_time"), _j(s), now))
    return cur.rowcount == 1


def get_snapshot(snapshot_id: str, instrument_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if not _exists():
        return None
    q, args = "SELECT payload FROM ew_ci_snapshots WHERE snapshot_id=?", [snapshot_id]
    if instrument_id:
        q += " AND instrument_id=?"
        args.append(instrument_id)
    with store.read() as c:
        r = c.execute(q, args).fetchone()
    return None if r is None else json.loads(r["payload"])


def latest_snapshot(instrument_id: str, timeframe: str, as_of: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Latest snapshot of ONE instrument/timeframe; with ``as_of`` only those known by then (no look-ahead)."""
    if not _exists():
        return None
    q = "SELECT payload FROM ew_ci_snapshots WHERE instrument_id=? AND timeframe=?"
    args: List[Any] = [instrument_id, timeframe]
    if as_of is not None:
        q += " AND knowledge_time<=? AND source_end<=?"
        args += [as_of, as_of]
    q += " ORDER BY knowledge_time DESC, created_at DESC LIMIT 1"
    with store.read() as c:
        r = c.execute(q, args).fetchone()
    return None if r is None else json.loads(r["payload"])


def snapshot_history(instrument_id: str, timeframe: str, limit: int = 50) -> List[Dict[str, Any]]:
    if not _exists():
        return []
    with store.read() as c:
        rows = c.execute("SELECT snapshot_id, instrument_id, symbol, timeframe, knowledge_time, source_end, "
                         "analysis_digest, analysis_status, actionable, output_hash, engine_version, source_kind, "
                         "json_extract(payload, '$.crypto') AS record, created_at FROM ew_ci_snapshots "
                         "WHERE instrument_id=? AND timeframe=? ORDER BY knowledge_time DESC, created_at DESC LIMIT ?",
                         (instrument_id, timeframe, int(limit))).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        d["actionable"] = bool(d["actionable"])
        d["record"] = json.loads(d["record"]) if d["record"] else None
        out.append(d)
    return out


def scenarios(instrument_id: str, timeframe: Optional[str] = None, scenario_id: Optional[str] = None,
              limit: int = 200) -> List[Dict[str, Any]]:
    if not _exists():
        return []
    q, args = "SELECT * FROM ew_ci_scenarios WHERE instrument_id=?", [instrument_id]
    if timeframe:
        q += " AND timeframe=?"
        args.append(timeframe)
    if scenario_id:
        q += " AND scenario_id=?"
        args.append(scenario_id)
    q += " ORDER BY knowledge_time DESC, created_at DESC LIMIT ?"
    args.append(int(limit))
    with store.read() as c:
        rows = c.execute(q, args).fetchall()
    return [{**dict(r), "payload": json.loads(r["payload"])} for r in rows]


# ---------------- events ----------------

def add_event(instrument_id: str, symbol: str, timeframe: Optional[str], kind: str, detail: Dict[str, Any]) -> None:
    with store.connect() as c:
        c.execute("INSERT INTO ew_ci_events (instrument_id, symbol, timeframe, kind, detail, at) VALUES (?,?,?,?,?,?)",
                  (instrument_id, symbol, timeframe, kind, _j(detail), store.utc_now()))


def events(instrument_id: Optional[str] = None, kind: Optional[str] = None, timeframe: Optional[str] = None,
           limit: int = 200) -> List[Dict[str, Any]]:
    if not _exists():
        return []
    where, args = [], []
    for col, val in (("instrument_id", instrument_id), ("kind", kind), ("timeframe", timeframe)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with store.read() as c:
        rows = c.execute(f"SELECT * FROM ew_ci_events {clause} ORDER BY id DESC LIMIT ?",
                         args + [max(1, min(int(limit), 5000))]).fetchall()
    return [{**dict(r), "detail": json.loads(r["detail"])} for r in rows]
