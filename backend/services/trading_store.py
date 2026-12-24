"""
Trading-platform persistence: a SQLite file separate from the market
database.

    <market database folder>/trading.db   (default)
    TRADEPILOT_TRADING_DB_PATH            (override)

It holds the watchlist, settings (risk limits, strategy switches, kill
switch), signals, orders and notifications. The existing market database
(``tradepilot.db``) is never written by this module, and the module
refuses to open it.
"""

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


TRADING_DB_ENV_VAR = "TRADEPILOT_TRADING_DB_PATH"

_lock = threading.RLock()
_initialised_paths = set()

SCHEMA = """
CREATE TABLE IF NOT EXISTS watchlist (
    symbol TEXT PRIMARY KEY,
    favourite INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    added_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key TEXT NOT NULL UNIQUE,
    strategy TEXT NOT NULL,
    symbol TEXT NOT NULL,
    direction TEXT,
    regime TEXT,
    model TEXT,
    status TEXT NOT NULL,
    entry REAL,
    stop_loss REAL,
    take_profit REAL,
    volume REAL,
    risk_percent REAL,
    reward_risk REAL,
    data_source TEXT,
    confirmations TEXT,
    invalidation TEXT,
    reasons TEXT,
    history TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol, created_at);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_ref TEXT NOT NULL UNIQUE,
    signal_id INTEGER,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL,
    volume REAL NOT NULL,
    requested_price REAL,
    stop_loss REAL NOT NULL,
    take_profit REAL,
    status TEXT NOT NULL,
    retcode INTEGER,
    message TEXT,
    order_ticket INTEGER,
    deal_ticket INTEGER,
    position_ticket INTEGER,
    fill_price REAL,
    filled_volume REAL,
    account_server TEXT,
    account_login_hash TEXT,
    close_reason TEXT,
    close_price REAL,
    profit REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dedupe_key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    severity TEXT NOT NULL,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    data TEXT,
    created_at TEXT NOT NULL,
    read INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications(created_at);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def trading_db_path() -> Path:
    override = os.environ.get(TRADING_DB_ENV_VAR, "").strip()
    if override:
        return Path(override)

    from services import market_data_store

    return Path(market_data_store.DATABASE_PATH).parent / "trading.db"


def _assert_not_market_database(path: Path) -> None:
    from services import market_data_store

    market = Path(market_data_store.DATABASE_PATH).resolve()
    if path.resolve() == market or path.name.lower() == "tradepilot.db":
        raise RuntimeError(
            "The trading store must not use the market database "
            f"({path}). Choose a different TRADEPILOT_TRADING_DB_PATH."
        )


@contextmanager
def connect():
    path = trading_db_path()
    _assert_not_market_database(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _lock:
        connection = sqlite3.connect(path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            key = str(path.resolve())
            if key not in _initialised_paths:
                connection.executescript(SCHEMA)
                _initialised_paths.add(key)
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


def reset_initialisation_cache() -> None:
    """For tests that point the store at a fresh temporary file."""
    _initialised_paths.clear()


def row_to_dict(row, json_fields=()) -> dict:
    data = dict(row)
    for field in json_fields:
        if data.get(field) is not None:
            data[field] = json.loads(data[field])
    return data


# ---------------- settings ----------------

def get_setting(key: str, default=None):
    with connect() as db:
        row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return default if row is None else json.loads(row["value"])


def set_setting(key: str, value) -> None:
    with connect() as db:
        db.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, json.dumps(value), utc_now()),
        )
