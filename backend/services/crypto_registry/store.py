"""
Persistent store of the crypto instrument registry: its own SQLite file, independent of the Elliott
Wave scan-state store (``ew_instruments``) and of the platform database.

Path: ``TRADEPILOT_CRYPTO_REGISTRY_DB_PATH``, else ``crypto_registry.db`` next to the platform
database. Demo execution is stored only as a column that the schema itself forces to 0
(``CHECK (demo_execution_enabled = 0)``): no code path in this slice can enable it.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

DB_ENV_VAR = "TRADEPILOT_CRYPTO_REGISTRY_DB_PATH"
SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS cr_schema (version INTEGER NOT NULL, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cr_instruments (
    instrument_id TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    symbol TEXT NOT NULL,
    description TEXT,
    classification TEXT NOT NULL,
    classification_reason TEXT,
    evidence TEXT NOT NULL,
    assets TEXT NOT NULL,
    contract TEXT NOT NULL,
    contract_hash TEXT NOT NULL,
    provenance TEXT NOT NULL,
    sessions TEXT NOT NULL,
    timeframes TEXT NOT NULL,
    data_availability TEXT NOT NULL,
    data_quality TEXT NOT NULL,
    selection_status TEXT NOT NULL,
    symbol_trade_mode TEXT,
    active INTEGER NOT NULL,
    status_reason TEXT,
    analysis_enabled INTEGER NOT NULL DEFAULT 0,
    analysis_source TEXT NOT NULL DEFAULT 'DEFAULT',
    paper_enabled INTEGER NOT NULL DEFAULT 0,
    paper_source TEXT NOT NULL DEFAULT 'DEFAULT',
    demo_execution_enabled INTEGER NOT NULL DEFAULT 0 CHECK (demo_execution_enabled = 0),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT,
    last_metadata_update TEXT NOT NULL,
    removed_at TEXT,
    UNIQUE (namespace, symbol)
);
CREATE TABLE IF NOT EXISTS cr_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    instrument_id TEXT NOT NULL,
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL,
    sync_id TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cr_events_instr ON cr_events(instrument_id, id);
CREATE TABLE IF NOT EXISTS cr_syncs (
    sync_id TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    at TEXT NOT NULL,
    summary TEXT NOT NULL
);
"""

JSON_COLUMNS = ("evidence", "assets", "contract", "provenance", "sessions", "timeframes", "data_availability",
                "data_quality")
BOOL_COLUMNS = ("active", "analysis_enabled", "paper_enabled", "demo_execution_enabled")

_LOCK = threading.RLock()
_INITIALISED: Dict[str, bool] = {}


def db_path() -> Path:
    override = os.environ.get(DB_ENV_VAR)
    if override:
        return Path(override)
    from services import market_data_store

    return Path(market_data_store.DATABASE_PATH).parent / "crypto_registry.db"


def reset_cache() -> None:
    _INITIALISED.clear()


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = db_path()
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(path), timeout=30)
        conn.row_factory = sqlite3.Row
        try:
            if not _INITIALISED.get(str(path)):
                conn.executescript(SCHEMA)
                if conn.execute("SELECT COUNT(*) FROM cr_schema").fetchone()[0] == 0:
                    conn.execute("INSERT INTO cr_schema VALUES (?, datetime('now'))", (SCHEMA_VERSION,))
                conn.commit()
                _INITIALISED[str(path)] = True
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


@contextmanager
def read() -> Iterator[Optional[sqlite3.Connection]]:
    """Connection for READS only: yields None when the database file does not exist, so a read (for
    example an API GET before any collection) never creates the file."""
    if not db_path().exists():
        yield None
        return
    with connect() as conn:
        yield conn


def row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    out = dict(row)
    for c in JSON_COLUMNS:
        if out.get(c) is not None:
            out[c] = json.loads(out[c])
    for c in BOOL_COLUMNS:
        if c in out:
            out[c] = bool(out[c])
    return out


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def all_instruments(conn: sqlite3.Connection, namespace: str) -> Dict[str, Dict[str, Any]]:
    rows = conn.execute("SELECT * FROM cr_instruments WHERE namespace = ?", (namespace,)).fetchall()
    return {r["symbol"]: row_to_dict(r) for r in rows}


def add_event(conn: sqlite3.Connection, instrument_id: str, symbol: str, kind: str, detail: Dict[str, Any],
              sync_id: Optional[str], at: str) -> None:
    conn.execute("INSERT INTO cr_events (instrument_id, symbol, kind, detail, sync_id, at) VALUES (?,?,?,?,?,?)",
                 (instrument_id, symbol, kind, dumps(detail), sync_id, at))


def events(instrument_id: Optional[str] = None, limit: int = 200, kind: Optional[str] = None) -> List[Dict[str, Any]]:
    sql, args = "SELECT * FROM cr_events WHERE 1=1", []
    if instrument_id:
        sql += " AND instrument_id = ?"
        args.append(instrument_id)
    if kind:
        sql += " AND kind = ?"
        args.append(kind)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(max(1, min(int(limit), 5000)))
    with read() as conn:
        if conn is None:
            return []
        return [{**dict(r), "detail": json.loads(r["detail"])} for r in conn.execute(sql, args).fetchall()]
