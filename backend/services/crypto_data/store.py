"""
Store of the multi-crypto data engine: its own SQLite file, separate from the crypto registry, the
Elliott Wave store and the platform database.

Path: ``TRADEPILOT_CRYPTO_DATA_DB_PATH``, else ``crypto_market_data.db`` next to the platform
database. Every candle, stream state, spread sample and health record is keyed by the stable
instrument ID, so one instrument's data can never overwrite another's.
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Sequence, Tuple

DB_ENV_VAR = "TRADEPILOT_CRYPTO_DATA_DB_PATH"
PRICE_FIELDS = ("open", "high", "low", "close")

SCHEMA = """
CREATE TABLE IF NOT EXISTS cd_schema (version INTEGER NOT NULL, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cd_candles (
    instrument_id TEXT NOT NULL, timeframe TEXT NOT NULL, time INTEGER NOT NULL, symbol TEXT NOT NULL,
    open REAL NOT NULL, high REAL NOT NULL, low REAL NOT NULL, close REAL NOT NULL,
    tick_volume INTEGER NOT NULL DEFAULT 0, spread INTEGER, real_volume INTEGER, stored_at TEXT NOT NULL,
    PRIMARY KEY (instrument_id, timeframe, time)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cd_streams (
    instrument_id TEXT NOT NULL, timeframe TEXT NOT NULL, symbol TEXT NOT NULL, status TEXT NOT NULL,
    score REAL, reasons TEXT NOT NULL, metrics TEXT NOT NULL, last_bar_time INTEGER, last_good_at REAL,
    interrupted_since REAL, updated_at REAL NOT NULL, PRIMARY KEY (instrument_id, timeframe)
);
CREATE TABLE IF NOT EXISTS cd_health (
    instrument_id TEXT PRIMARY KEY, symbol TEXT NOT NULL, status TEXT NOT NULL, score REAL,
    reasons TEXT NOT NULL, detail TEXT NOT NULL, updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS cd_spreads (
    id INTEGER PRIMARY KEY AUTOINCREMENT, instrument_id TEXT NOT NULL, symbol TEXT NOT NULL, at REAL NOT NULL,
    bid REAL, ask REAL, spread_points REAL, status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cd_spreads ON cd_spreads(instrument_id, id);
CREATE TABLE IF NOT EXISTS cd_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, instrument_id TEXT NOT NULL, symbol TEXT NOT NULL, timeframe TEXT,
    kind TEXT NOT NULL, detail TEXT NOT NULL, at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cd_events ON cd_events(instrument_id, id);
"""

_LOCK = threading.RLock()
_INITIALISED: Dict[str, bool] = {}


def db_path() -> Path:
    override = os.environ.get(DB_ENV_VAR)
    if override:
        return Path(override)
    from services import market_data_store

    return Path(market_data_store.DATABASE_PATH).parent / "crypto_market_data.db"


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
                if conn.execute("SELECT COUNT(*) FROM cd_schema").fetchone()[0] == 0:
                    conn.execute("INSERT INTO cd_schema VALUES (1, datetime('now'))")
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


def _dumps(v: Any) -> str:
    return json.dumps(v, sort_keys=True, default=str)


# ---------------- candles ----------------

def upsert_candles(instrument_id: str, symbol: str, timeframe: str, bars: Sequence[Dict[str, Any]],
                   stored_at: str) -> Tuple[int, int]:
    """Insert new bars and replace revised ones. Returns (inserted, revised)."""
    if not bars:
        return 0, 0
    inserted = revised = 0
    with connect() as conn:
        times = [b["time"] for b in bars]
        existing = {r["time"]: r for r in conn.execute(
            "SELECT time, open, high, low, close FROM cd_candles WHERE instrument_id = ? AND timeframe = ? "
            "AND time BETWEEN ? AND ?", (instrument_id, timeframe, min(times), max(times)))}
        rows = []
        for b in bars:
            old = existing.get(b["time"])
            if old is None:
                inserted += 1
            elif any(old[f] != b[f] for f in PRICE_FIELDS):
                revised += 1
            else:
                continue
            rows.append((instrument_id, timeframe, b["time"], symbol, b["open"], b["high"], b["low"], b["close"],
                         b.get("tick_volume") or 0, b.get("spread"), b.get("real_volume"), stored_at))
        conn.executemany("INSERT OR REPLACE INTO cd_candles VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    return inserted, revised


def candle_times(instrument_id: str, timeframe: str, limit: int) -> List[int]:
    with read() as conn:
        if conn is None:
            return []
        rows = conn.execute("SELECT time FROM cd_candles WHERE instrument_id = ? AND timeframe = ? "
                            "ORDER BY time DESC LIMIT ?", (instrument_id, timeframe, int(limit))).fetchall()
    return [r[0] for r in reversed(rows)]


def candles(instrument_id: str, timeframe: str, limit: int = 500) -> List[Dict[str, Any]]:
    with read() as conn:
        if conn is None:
            return []
        rows = conn.execute("SELECT * FROM cd_candles WHERE instrument_id = ? AND timeframe = ? "
                            "ORDER BY time DESC LIMIT ?", (instrument_id, timeframe, int(limit))).fetchall()
    return [dict(r) for r in reversed(rows)]


def recent_bar_spreads(instrument_id: str, timeframe: str, limit: int) -> List[int]:
    with read() as conn:
        if conn is None:
            return []
        rows = conn.execute("SELECT spread FROM cd_candles WHERE instrument_id = ? AND timeframe = ? "
                            "AND spread IS NOT NULL ORDER BY time DESC LIMIT ?",
                            (instrument_id, timeframe, int(limit))).fetchall()
    return [r[0] for r in rows]


def last_bar_time(instrument_id: str, timeframe: str) -> Optional[int]:
    with read() as conn:
        if conn is None:
            return None
        row = conn.execute("SELECT MAX(time) FROM cd_candles WHERE instrument_id = ? AND timeframe = ?",
                           (instrument_id, timeframe)).fetchone()
    return row[0]


def prune(instrument_id: str, timeframe: str, keep: int) -> int:
    with connect() as conn:
        cur = conn.execute(
            "DELETE FROM cd_candles WHERE instrument_id = ? AND timeframe = ? AND time < COALESCE(("
            "SELECT time FROM cd_candles WHERE instrument_id = ? AND timeframe = ? ORDER BY time DESC "
            "LIMIT 1 OFFSET ?), -1)", (instrument_id, timeframe, instrument_id, timeframe, int(keep) - 1))
        return cur.rowcount


# ---------------- streams / health / spreads / events ----------------

def get_stream(instrument_id: str, timeframe: str) -> Optional[Dict[str, Any]]:
    with read() as conn:
        if conn is None:
            return None
        row = conn.execute("SELECT * FROM cd_streams WHERE instrument_id = ? AND timeframe = ?",
                           (instrument_id, timeframe)).fetchone()
    return _stream(row) if row else None


def _stream(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["reasons"], d["metrics"] = json.loads(d["reasons"]), json.loads(d["metrics"])
    return d


def streams(instrument_id: str) -> List[Dict[str, Any]]:
    with read() as conn:
        if conn is None:
            return []
        rows = conn.execute("SELECT * FROM cd_streams WHERE instrument_id = ? ORDER BY timeframe",
                            (instrument_id,)).fetchall()
    return [_stream(r) for r in rows]


def save_stream(s: Dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO cd_streams VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                     (s["instrument_id"], s["timeframe"], s["symbol"], s["status"], s.get("score"),
                      _dumps(s["reasons"]), _dumps(s["metrics"]), s.get("last_bar_time"), s.get("last_good_at"),
                      s.get("interrupted_since"), s["updated_at"]))


def save_health(h: Dict[str, Any]) -> None:
    with connect() as conn:
        conn.execute("INSERT OR REPLACE INTO cd_health VALUES (?,?,?,?,?,?,?)",
                     (h["instrument_id"], h["symbol"], h["status"], h.get("score"), _dumps(h["reasons"]),
                      _dumps(h["detail"]), h["updated_at"]))


def _health(row: sqlite3.Row) -> Dict[str, Any]:
    d = dict(row)
    d["reasons"], d["detail"] = json.loads(d["reasons"]), json.loads(d["detail"])
    return d


def get_health(instrument_id: str) -> Optional[Dict[str, Any]]:
    with read() as conn:
        if conn is None:
            return None
        row = conn.execute("SELECT * FROM cd_health WHERE instrument_id = ?", (instrument_id,)).fetchone()
    return _health(row) if row else None


def all_health() -> List[Dict[str, Any]]:
    with read() as conn:
        if conn is None:
            return []
        return [_health(r) for r in conn.execute("SELECT * FROM cd_health ORDER BY symbol").fetchall()]


def add_spread(instrument_id: str, symbol: str, at: float, bid: Optional[float], ask: Optional[float],
               spread_points: Optional[float], status: str, keep: int = 2000) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO cd_spreads (instrument_id, symbol, at, bid, ask, spread_points, status) "
                     "VALUES (?,?,?,?,?,?,?)", (instrument_id, symbol, at, bid, ask, spread_points, status))
        conn.execute("DELETE FROM cd_spreads WHERE instrument_id = ? AND id <= COALESCE((SELECT id FROM cd_spreads "
                     "WHERE instrument_id = ? ORDER BY id DESC LIMIT 1 OFFSET ?), -1)",
                     (instrument_id, instrument_id, int(keep)))


def spreads(instrument_id: str, limit: int = 200, status: Optional[str] = None) -> List[Dict[str, Any]]:
    sql, args = "SELECT * FROM cd_spreads WHERE instrument_id = ?", [instrument_id]
    if status:
        sql += " AND status = ?"
        args.append(status)
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(int(limit))
    with read() as conn:
        if conn is None:
            return []
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def add_event(instrument_id: str, symbol: str, timeframe: Optional[str], kind: str, detail: Dict[str, Any],
              at: float) -> None:
    with connect() as conn:
        conn.execute("INSERT INTO cd_events (instrument_id, symbol, timeframe, kind, detail, at) VALUES (?,?,?,?,?,?)",
                     (instrument_id, symbol, timeframe, kind, _dumps(detail), at))


def events(instrument_id: Optional[str] = None, kind: Optional[str] = None, limit: int = 200) -> List[Dict[str, Any]]:
    sql, args = "SELECT * FROM cd_events WHERE 1=1", []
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
