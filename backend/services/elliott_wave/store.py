"""
Elliott-owned persistence (spec H6, C10). A separate SQLite file:

    <market database folder>/elliott_wave.db   (default)
    TRADEPILOT_ELLIOTT_DB_PATH                 (override)

Additive schema only (CREATE ... IF NOT EXISTS). Snapshots and scenario
revisions are immutable: database triggers reject UPDATE and DELETE.
The module refuses to open the market database (tradepilot.db) or the
trading database (trading.db). Nothing is purged automatically.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

DB_ENV_VAR = "TRADEPILOT_ELLIOTT_DB_PATH"
SCHEMA_VERSION = 3

# Additive migrations (never destructive): columns added to existing tables, applied once per file.
MIGRATIONS = (
    ("ew_alerts", "priority", "INTEGER NOT NULL DEFAULT 3"),
    ("ew_alerts", "expires_at", "TEXT"),
    ("ew_alerts", "baseline", "INTEGER NOT NULL DEFAULT 0"),
    # Schema 3 (crypto Slice 3): alerts derived from instrument-keyed crypto analysis carry the stable ID.
    ("ew_alerts", "instrument_id", "TEXT"),
)
AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS ew_alert_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id INTEGER NOT NULL,
    from_state TEXT,
    to_state TEXT NOT NULL,
    reason TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_ew_alert_audit_alert ON ew_alert_audit(alert_id);

-- Schema 3: multi-instrument crypto analysis (keyed by stable instrument ID, never by symbol alone).
CREATE TABLE IF NOT EXISTS ew_ci_streams (
    instrument_id TEXT NOT NULL, timeframe TEXT NOT NULL, symbol TEXT NOT NULL, category TEXT,
    status TEXT NOT NULL, reason TEXT, actionable INTEGER NOT NULL DEFAULT 0,
    last_bar_time INTEGER, knowledge_time INTEGER, window_start INTEGER,
    latest_snapshot_id TEXT, analysis_digest TEXT, data_status TEXT, data_score REAL,
    summary TEXT, updated_at TEXT NOT NULL,
    PRIMARY KEY (instrument_id, timeframe)
);
CREATE TABLE IF NOT EXISTS ew_ci_snapshots (
    snapshot_id TEXT PRIMARY KEY, instrument_id TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT NOT NULL,
    knowledge_time INTEGER, source_end INTEGER, analysis_digest TEXT NOT NULL, analysis_status TEXT NOT NULL,
    actionable INTEGER NOT NULL, output_hash TEXT NOT NULL, engine_version TEXT NOT NULL, source_kind TEXT NOT NULL,
    payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_ci_snap ON ew_ci_snapshots(instrument_id, timeframe, knowledge_time);
CREATE TABLE IF NOT EXISTS ew_ci_scenarios (
    revision_id TEXT PRIMARY KEY, instrument_id TEXT NOT NULL, scenario_id TEXT NOT NULL, snapshot_id TEXT NOT NULL,
    symbol TEXT NOT NULL, timeframe TEXT NOT NULL, profile TEXT NOT NULL, role TEXT NOT NULL, status TEXT NOT NULL,
    knowledge_time INTEGER, payload TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_ci_scen ON ew_ci_scenarios(instrument_id, timeframe, knowledge_time);
CREATE TABLE IF NOT EXISTS ew_ci_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, instrument_id TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT,
    kind TEXT NOT NULL, detail TEXT NOT NULL, at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_ci_events ON ew_ci_events(instrument_id, id);
"""

_lock = threading.RLock()
_initialised: set = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS ew_schema (version INTEGER NOT NULL, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ew_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ew_instruments (
    symbol TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    category_basis TEXT,
    metadata TEXT NOT NULL,
    metadata_hash TEXT NOT NULL,
    state TEXT NOT NULL,
    state_reason TEXT,
    present INTEGER NOT NULL DEFAULT 1,
    excluded INTEGER NOT NULL DEFAULT 0,
    priority INTEGER NOT NULL DEFAULT 0,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ew_instrument_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_instr_events ON ew_instrument_events(symbol, id);
CREATE TABLE IF NOT EXISTS ew_streams (
    stream_key TEXT PRIMARY KEY,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    state TEXT NOT NULL,
    reason TEXT,
    requested INTEGER,
    received INTEGER,
    first_bar INTEGER,
    last_bar INTEGER,
    quality TEXT,
    last_analysis_at TEXT,
    next_due_at REAL,
    retry_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    latest_snapshot_id TEXT,
    summary TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_streams_symbol ON ew_streams(symbol, timeframe);
CREATE TABLE IF NOT EXISTS ew_snapshots (
    snapshot_id TEXT PRIMARY KEY,
    stream_key TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    knowledge_time INTEGER,
    source_end INTEGER,
    output_hash TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_snap_stream ON ew_snapshots(stream_key, knowledge_time);
CREATE TABLE IF NOT EXISTS ew_scenarios (
    revision_id TEXT PRIMARY KEY,
    scenario_id TEXT NOT NULL,
    snapshot_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    timeframe TEXT NOT NULL,
    profile TEXT NOT NULL,
    role TEXT NOT NULL,
    status TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ew_scen ON ew_scenarios(scenario_id, created_at);
CREATE INDEX IF NOT EXISTS idx_ew_scen_symbol ON ew_scenarios(symbol, timeframe, created_at);
CREATE TABLE IF NOT EXISTS ew_alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_key TEXT NOT NULL UNIQUE,
    condition_key TEXT NOT NULL,
    category TEXT NOT NULL,
    severity TEXT NOT NULL,
    symbol TEXT,
    timeframe TEXT,
    profile TEXT,
    snapshot_id TEXT,
    scenario_id TEXT,
    evidence TEXT,
    condition TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    preview INTEGER NOT NULL DEFAULT 0,
    event_time INTEGER,
    knowledge_time INTEGER,
    created_at TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'NEW',
    snoozed_until TEXT,
    acknowledged_at TEXT,
    resolved_at TEXT,
    delivery_state TEXT NOT NULL DEFAULT 'PENDING',
    repeat_count INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_ew_alerts_cond ON ew_alerts(condition_key, created_at);
CREATE INDEX IF NOT EXISTS idx_ew_alerts_feed ON ew_alerts(created_at);
CREATE TABLE IF NOT EXISTS ew_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    alert_id INTEGER NOT NULL,
    channel TEXT NOT NULL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    next_attempt_at REAL,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    UNIQUE(alert_id, channel)
);
CREATE TABLE IF NOT EXISTS ew_alert_prefs (scope TEXT PRIMARY KEY, prefs TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ew_scan_runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    state TEXT NOT NULL,
    cursor INTEGER NOT NULL DEFAULT 0,
    stats TEXT
);
CREATE TRIGGER IF NOT EXISTS ew_snapshots_no_update BEFORE UPDATE ON ew_snapshots
BEGIN SELECT RAISE(ABORT, 'ew_snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS ew_snapshots_no_delete BEFORE DELETE ON ew_snapshots
BEGIN SELECT RAISE(ABORT, 'ew_snapshots are immutable'); END;
CREATE TRIGGER IF NOT EXISTS ew_scenarios_no_update BEFORE UPDATE ON ew_scenarios
BEGIN SELECT RAISE(ABORT, 'ew_scenarios revisions are immutable'); END;
CREATE TRIGGER IF NOT EXISTS ew_scenarios_no_delete BEFORE DELETE ON ew_scenarios
BEGIN SELECT RAISE(ABORT, 'ew_scenarios revisions are immutable'); END;
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def db_path() -> Path:
    override = os.environ.get(DB_ENV_VAR)
    if override:
        return Path(override)
    from services import market_data_store

    return Path(market_data_store.DATABASE_PATH).parent / "elliott_wave.db"


_ISOLATION_CHECKED: Dict[str, str] = {}


def _assert_isolated(path: Path) -> str:
    """Refuses the market database; returns the resolved path key. Cached per path (Phase 4 profile)."""
    raw = str(path)
    if raw in _ISOLATION_CHECKED:
        return _ISOLATION_CHECKED[raw]
    from services import market_data_store

    market = Path(market_data_store.DATABASE_PATH).resolve()
    name = path.name.lower()
    if path.resolve() == market or name in ("tradepilot.db", "trading.db"):
        raise RuntimeError(f"The Elliott store must use its own database, not {path.name}.")
    _ISOLATION_CHECKED[raw] = str(path.resolve())
    return _ISOLATION_CHECKED[raw]


@contextmanager
def connect():
    """Read-write connection. Writers are serialised in-process by ``_lock`` (and by SQLite across processes)."""
    path = db_path()
    key = _assert_isolated(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        conn = sqlite3.connect(str(path), timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            if key not in _initialised:
                # WAL (Phase 4): readers never wait for the scanner's write transactions.
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(SCHEMA)
                conn.executescript(AUDIT_SCHEMA)
                for table, column, ddl in MIGRATIONS:
                    cols = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
                    if column not in cols:
                        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
                if conn.execute("SELECT COUNT(*) FROM ew_schema").fetchone()[0] == 0:
                    conn.execute("INSERT INTO ew_schema VALUES (?, ?)", (SCHEMA_VERSION, utc_now()))
                elif conn.execute("SELECT MAX(version) FROM ew_schema").fetchone()[0] < SCHEMA_VERSION:
                    conn.execute("INSERT INTO ew_schema VALUES (?, ?)", (SCHEMA_VERSION, utc_now()))
                conn.commit()
                _initialised.add(key)
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


@contextmanager
def read():
    """
    Read-only connection without the in-process writer lock (Phase 4): API reads run concurrently
    with scanner writes under WAL. ``query_only`` makes any accidental write fail.
    """
    path = db_path()
    if _assert_isolated(path) not in _initialised:
        with connect():
            pass
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA query_only=ON")
        yield conn
    finally:
        conn.close()


def reset_cache() -> None:
    _initialised.clear()
    _ISOLATION_CHECKED.clear()


def _j(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str, separators=(",", ":"))


def _row(row: Optional[sqlite3.Row], json_fields: Sequence[str] = ()) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    d = dict(row)
    for f in json_fields:
        if d.get(f) is not None:
            d[f] = json.loads(d[f])
    return d


# ---------------------------------------------------------------- settings

def get_setting(key: str, default: Any = None) -> Any:
    with read() as c:
        r = c.execute("SELECT value FROM ew_settings WHERE key=?", (key,)).fetchone()
    return default if r is None else json.loads(r["value"])


def set_setting(key: str, value: Any) -> None:
    with connect() as c:
        c.execute("INSERT INTO ew_settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
                  "updated_at=excluded.updated_at", (key, _j(value), utc_now()))


def acquire_lease(name: str, owner: str, ttl_seconds: float, now: float) -> bool:
    """
    Atomic cross-process lease (one scanner job at a time, Phase 1). A lease held by another owner
    is honoured until it expires, so a crashed holder blocks for at most ``ttl_seconds``.
    """
    key = "lease:" + name
    path = db_path()
    _assert_isolated(path)
    with connect():          # ensures the schema exists
        pass
    with _lock:
        conn = sqlite3.connect(str(path), timeout=10, isolation_level=None)
        try:
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT value FROM ew_settings WHERE key=?", (key,)).fetchone()
            held = json.loads(row[0]) if row else None
            if held and held.get("owner") != owner and float(held.get("until", 0)) > now:
                conn.execute("ROLLBACK")
                return False
            conn.execute("INSERT INTO ew_settings VALUES (?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value, "
                         "updated_at=excluded.updated_at",
                         (key, _j({"owner": owner, "until": now + ttl_seconds}), utc_now()))
            conn.execute("COMMIT")
            return True
        except Exception:
            try:
                conn.execute("ROLLBACK")
            except Exception:
                pass
            raise
        finally:
            conn.close()


def release_lease(name: str, owner: str) -> None:
    key = "lease:" + name
    with connect() as c:
        row = c.execute("SELECT value FROM ew_settings WHERE key=?", (key,)).fetchone()
        if row and json.loads(row["value"]).get("owner") == owner:
            c.execute("DELETE FROM ew_settings WHERE key=?", (key,))


# ---------------------------------------------------------------- instruments

def upsert_instruments(symbols: Sequence[Dict[str, Any]], metadata_hash) -> Dict[str, List[str]]:
    """Reconcile the discovered universe. Returns new/changed/removed/returned symbol lists."""
    now = utc_now()
    out = {"new": [], "changed": [], "removed": [], "returned": []}
    with connect() as c:
        existing = {r["symbol"]: dict(r) for r in c.execute("SELECT symbol, metadata_hash, present FROM ew_instruments")}
        seen = set()
        for meta in symbols:
            sym = meta["name"]
            seen.add(sym)
            h = metadata_hash(meta)
            prev = existing.get(sym)
            if prev is None:
                c.execute("INSERT INTO ew_instruments (symbol, category, category_basis, metadata, metadata_hash, state, "
                          "state_reason, first_seen, last_seen, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (sym, meta.get("category", "UNKNOWN"), meta.get("category_basis"), _j(meta), h,
                           "DISCOVERED", "Newly discovered.", now, now, now))
                c.execute("INSERT INTO ew_instrument_events (symbol, event, detail, created_at) VALUES (?,?,?,?)",
                          (sym, "DISCOVERED", None, now))
                out["new"].append(sym)
                continue
            if not prev["present"]:
                out["returned"].append(sym)
                c.execute("INSERT INTO ew_instrument_events (symbol, event, detail, created_at) VALUES (?,?,?,?)",
                          (sym, "RETURNED", None, now))
            if prev["metadata_hash"] != h:
                out["changed"].append(sym)
                c.execute("INSERT INTO ew_instrument_events (symbol, event, detail, created_at) VALUES (?,?,?,?)",
                          (sym, "METADATA_CHANGED", _j({"from": prev["metadata_hash"], "to": h}), now))
            c.execute("UPDATE ew_instruments SET metadata=?, metadata_hash=?, category=?, category_basis=?, present=1, "
                      "last_seen=?, updated_at=? WHERE symbol=?",
                      (_j(meta), h, meta.get("category", "UNKNOWN"), meta.get("category_basis"), now, now, sym))
        for sym, prev in existing.items():
            if sym not in seen and prev["present"]:
                out["removed"].append(sym)
                c.execute("UPDATE ew_instruments SET present=0, state='UNAVAILABLE', state_reason=?, updated_at=? "
                          "WHERE symbol=?", ("No longer returned by the terminal (delisted, expired or renamed).",
                                             now, sym))
                c.execute("INSERT INTO ew_instrument_events (symbol, event, detail, created_at) VALUES (?,?,?,?)",
                          (sym, "REMOVED", None, now))
    return out


def set_instrument_state(symbol: str, state: str, reason: Optional[str] = None) -> None:
    with connect() as c:
        c.execute("UPDATE ew_instruments SET state=?, state_reason=?, updated_at=? WHERE symbol=?",
                  (state, reason, utc_now(), symbol))


def set_instrument_states(updates: Sequence[Tuple[str, str, Optional[str]]]) -> None:
    """Bulk (symbol, state, reason) in one transaction."""
    if not updates:
        return
    now = utc_now()
    with connect() as c:
        c.executemany("UPDATE ew_instruments SET state=?, state_reason=?, updated_at=? WHERE symbol=?",
                      [(st, reason, now, sym) for sym, st, reason in updates])


def set_instrument_flags(symbol: str, excluded: Optional[bool] = None, priority: Optional[int] = None) -> bool:
    with connect() as c:
        cur = c.execute("SELECT 1 FROM ew_instruments WHERE symbol=?", (symbol,)).fetchone()
        if cur is None:
            return False
        if excluded is not None:
            c.execute("UPDATE ew_instruments SET excluded=?, updated_at=? WHERE symbol=?", (int(excluded), utc_now(), symbol))
        if priority is not None:
            c.execute("UPDATE ew_instruments SET priority=?, updated_at=? WHERE symbol=?", (int(priority), utc_now(), symbol))
    return True


def list_instruments(search: Optional[str] = None, category: Optional[str] = None, state: Optional[str] = None,
                     limit: int = 100, offset: int = 0, include_absent: bool = True) -> Dict[str, Any]:
    where, args = [], []
    if search:
        where.append("(symbol LIKE ? OR metadata LIKE ?)")
        args += [f"%{search}%", f"%{search}%"]
    if category:
        where.append("category=?")
        args.append(category)
    if state:
        where.append("state=?")
        args.append(state)
    if not include_absent:
        where.append("present=1")
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with read() as c:
        total = c.execute(f"SELECT COUNT(*) FROM ew_instruments {clause}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM ew_instruments {clause} ORDER BY priority DESC, symbol LIMIT ? OFFSET ?",
                         args + [int(limit), int(offset)]).fetchall()
    return {"total": total, "items": [_row(r, ("metadata",)) for r in rows], "limit": limit, "offset": offset}


def get_instrument(symbol: str) -> Optional[Dict[str, Any]]:
    with read() as c:
        r = c.execute("SELECT * FROM ew_instruments WHERE symbol=?", (symbol,)).fetchone()
        events = c.execute("SELECT * FROM ew_instrument_events WHERE symbol=? ORDER BY id DESC LIMIT 50",
                           (symbol,)).fetchall()
    d = _row(r, ("metadata",))
    if d is not None:
        d["events"] = [dict(e) for e in events]
    return d


def instrument_events(limit: int = 100) -> List[Dict[str, Any]]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM ew_instrument_events ORDER BY id DESC LIMIT ?", (limit,))]


# ---------------------------------------------------------------- streams

def upsert_stream(stream_key: str, symbol: str, timeframe: str, **fields: Any) -> None:
    with connect() as c:
        _upsert_stream(c, stream_key, symbol, timeframe, **fields)


def mark_selection_required(symbol: str, streams: Sequence[Tuple[str, str]], reason: str, next_due_at: float) -> None:
    """Hidden symbol (Phase 4): its streams and instrument state in ONE transaction, no terminal call."""
    with connect() as c:
        for key, tf in streams:
            _upsert_stream(c, key, symbol, tf, state="SELECTION_REQUIRED", reason=reason, next_due_at=next_due_at)
        c.execute("UPDATE ew_instruments SET state=?, state_reason=?, updated_at=? WHERE symbol=?",
                  ("SELECTION_REQUIRED", reason, utc_now(), symbol))


def _upsert_stream(c, stream_key: str, symbol: str, timeframe: str, **fields: Any) -> None:
    fields = {k: (_j(v) if k in ("quality", "summary") and v is not None else v) for k, v in fields.items()}
    fields["updated_at"] = utc_now()
    if True:
        exists = c.execute("SELECT 1 FROM ew_streams WHERE stream_key=?", (stream_key,)).fetchone()
        if exists is None:
            cols = ["stream_key", "symbol", "timeframe"] + list(fields)
            vals = [stream_key, symbol, timeframe] + list(fields.values())
            if "state" not in fields:
                cols.append("state")
                vals.append("DISCOVERED")
            c.execute(f"INSERT INTO ew_streams ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})", vals)
        else:
            sets = ",".join(f"{k}=?" for k in fields)
            c.execute(f"UPDATE ew_streams SET {sets} WHERE stream_key=?", list(fields.values()) + [stream_key])


def get_stream(stream_key: str) -> Optional[Dict[str, Any]]:
    with read() as c:
        return _row(c.execute("SELECT * FROM ew_streams WHERE stream_key=?", (stream_key,)).fetchone(),
                    ("quality", "summary"))


def list_streams(symbol: Optional[str] = None, timeframe: Optional[str] = None, state: Optional[str] = None,
                 limit: int = 500, offset: int = 0) -> Dict[str, Any]:
    where, args = [], []
    for col, val in (("symbol", symbol), ("timeframe", timeframe), ("state", state)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with read() as c:
        total = c.execute(f"SELECT COUNT(*) FROM ew_streams {clause}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM ew_streams {clause} ORDER BY symbol, timeframe LIMIT ? OFFSET ?",
                         args + [int(limit), int(offset)]).fetchall()
    return {"total": total, "items": [_row(r, ("quality", "summary")) for r in rows]}


# ---------------------------------------------------------------- snapshots and scenarios

def save_snapshot(stream_key: str, snapshot: Dict[str, Any]) -> bool:
    """Idempotent by snapshot_id; returns True when a new row was written."""
    with connect() as c:
        cur = c.execute("INSERT OR IGNORE INTO ew_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (snapshot["snapshot_id"], stream_key, snapshot["stream"]["symbol"],
                         snapshot["stream"]["timeframe"], snapshot.get("knowledge_time"), snapshot.get("source_end"),
                         snapshot["output_hash"], snapshot["engine_version"], snapshot["source_kind"], _j(snapshot),
                         utc_now()))
        written = cur.rowcount == 1
        for pname, prof in snapshot["profiles"].items():
            for s in prof.get("scenarios", []):
                c.execute("INSERT OR IGNORE INTO ew_scenarios VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (f"{s['scenario_id']}:{s['revision_digest']}", s["scenario_id"], snapshot["snapshot_id"],
                           s["symbol"], s["timeframe"], pname, s["role"], s["status"], _j(s), utc_now()))
    return written


def get_snapshot(snapshot_id: str) -> Optional[Dict[str, Any]]:
    with read() as c:
        r = c.execute("SELECT payload FROM ew_snapshots WHERE snapshot_id=?", (snapshot_id,)).fetchone()
    return None if r is None else json.loads(r["payload"])


def latest_snapshot(symbol: str, timeframe: str, as_of: Optional[int] = None) -> Optional[Dict[str, Any]]:
    q = "SELECT payload FROM ew_snapshots WHERE symbol=? AND timeframe=?"
    args: List[Any] = [symbol, timeframe]
    if as_of is not None:
        q += " AND knowledge_time<=? AND source_end<=?"
        args += [as_of, as_of]
    q += " ORDER BY knowledge_time DESC, created_at DESC LIMIT 1"
    with read() as c:
        r = c.execute(q, args).fetchone()
    return None if r is None else json.loads(r["payload"])


def snapshot_history(symbol: str, timeframe: str, limit: int = 20) -> List[Dict[str, Any]]:
    with connect() as c:
        rows = c.execute("SELECT snapshot_id, knowledge_time, source_end, output_hash, engine_version, source_kind, "
                         "created_at FROM ew_snapshots WHERE symbol=? AND timeframe=? ORDER BY knowledge_time DESC, "
                         "created_at DESC LIMIT ?", (symbol, timeframe, limit)).fetchall()
    return [dict(r) for r in rows]


def scenario_revisions(scenario_id: str) -> List[Dict[str, Any]]:
    with connect() as c:
        rows = c.execute("SELECT * FROM ew_scenarios WHERE scenario_id=? ORDER BY created_at, revision_id",
                         (scenario_id,)).fetchall()
    return [_row(r, ("payload",)) for r in rows]


def list_scenarios(symbol: Optional[str] = None, timeframe: Optional[str] = None, profile: Optional[str] = None,
                   limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    where, args = [], []
    for col, val in (("symbol", symbol), ("timeframe", timeframe), ("profile", profile)):
        if val:
            where.append(f"{col}=?")
            args.append(val)
    clause = ("WHERE " + " AND ".join(where)) if where else ""
    with connect() as c:
        total = c.execute(f"SELECT COUNT(*) FROM ew_scenarios {clause}", args).fetchone()[0]
        rows = c.execute(f"SELECT * FROM ew_scenarios {clause} ORDER BY created_at DESC, revision_id LIMIT ? OFFSET ?",
                         args + [int(limit), int(offset)]).fetchall()
    return {"total": total, "items": [_row(r, ("payload",)) for r in rows]}


# ---------------------------------------------------------------- scan runs

def record_scan_run(run_id: str, state: str, cursor: int = 0, stats: Optional[Dict[str, Any]] = None,
                    finished: bool = False) -> None:
    with connect() as c:
        c.execute("INSERT INTO ew_scan_runs (run_id, started_at, state, cursor, stats) VALUES (?,?,?,?,?) "
                  "ON CONFLICT(run_id) DO UPDATE SET state=excluded.state, cursor=excluded.cursor, stats=excluded.stats",
                  (run_id, utc_now(), state, cursor, _j(stats or {})))
        if finished:
            c.execute("UPDATE ew_scan_runs SET finished_at=? WHERE run_id=?", (utc_now(), run_id))


def last_scan_runs(limit: int = 10) -> List[Dict[str, Any]]:
    with connect() as c:
        rows = c.execute("SELECT * FROM ew_scan_runs ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
    return [_row(r, ("stats",)) for r in rows]


def unfinished_scan_run() -> Optional[Dict[str, Any]]:
    with connect() as c:
        r = c.execute("SELECT * FROM ew_scan_runs WHERE finished_at IS NULL ORDER BY started_at DESC LIMIT 1").fetchone()
    return _row(r, ("stats",))
