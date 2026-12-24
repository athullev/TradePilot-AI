
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from schemas.market_data import MarketEvent


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_PATH = DATA_DIR / "tradepilot.db"

# How long a connection waits for another writer (for example the MT5
# poller thread) to release the database before raising
# "database is locked".
SQLITE_BUSY_TIMEOUT_SECONDS = 10.0


@contextmanager
def get_connection():
    """
    Open a SQLite connection for one unit of work.

    Use as ``with get_connection() as connection:``. On success the
    transaction is committed; on any exception it is rolled back. The
    connection is always closed afterwards.

    Journal mode is deliberately left unchanged: enabling WAL would
    permanently rewrite the existing database file's header.
    """
    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=SQLITE_BUSY_TIMEOUT_SECONDS,
    )

    try:
        yield connection
        connection.commit()

    except BaseException:
        connection.rollback()
        raise

    finally:
        connection.close()


def initialize_database():
    """Create all TradePilot AI database tables."""
    with get_connection() as connection:

        # Market events
        connection.execute("""
            CREATE TABLE IF NOT EXISTS market_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                symbol TEXT NOT NULL,
                market_type TEXT NOT NULL,
                event_type TEXT NOT NULL,
                bid REAL,
                ask REAL,
                last_price REAL,
                volume REAL,
                aggressor_side TEXT NOT NULL,
                source TEXT NOT NULL,
                data_quality TEXT NOT NULL
            )
        """)

        # Strategy alerts
        connection.execute("""
            CREATE TABLE IF NOT EXISTS strategy_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                symbol TEXT NOT NULL,
                market_type TEXT NOT NULL,
                strategy TEXT NOT NULL,
                direction TEXT,
                score INTEGER,
                setup_quality TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                message TEXT,
                dedupe_key TEXT NOT NULL UNIQUE,
                payload_json TEXT NOT NULL,
                acknowledged_at TEXT
            )
        """)

        connection.commit()


def get_value(value):
    """Convert enum values into database-compatible values."""
    return value.value if hasattr(value, "value") else value


# --------------------------------------------------
# MARKET EVENT STORAGE
# --------------------------------------------------

_INSERT_MARKET_EVENT_SQL = """
    INSERT INTO market_events (
        timestamp, symbol, market_type, event_type,
        bid, ask, last_price, volume,
        aggressor_side, source, data_quality
    )
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _market_event_row(event: MarketEvent) -> tuple:
    return (
        event.timestamp.isoformat(),
        get_value(event.symbol),
        get_value(event.market_type),
        get_value(event.event_type),
        event.bid,
        event.ask,
        event.last_price,
        event.volume,
        get_value(event.aggressor_side),
        event.source,
        get_value(event.data_quality)
    )


def save_market_event(event: MarketEvent):
    """Save a market event into the SQLite database."""
    with get_connection() as connection:
        cursor = connection.execute(
            _INSERT_MARKET_EVENT_SQL,
            _market_event_row(event),
        )

        return cursor.lastrowid


def save_market_events(events: list[MarketEvent]) -> list[int]:
    """
    Save several market events in a single transaction.

    Either every event is stored, or (if any insert fails) none are.
    Returns the new row IDs in the same order as ``events``.
    """
    event_ids = []

    with get_connection() as connection:
        for event in events:
            cursor = connection.execute(
                _INSERT_MARKET_EVENT_SQL,
                _market_event_row(event),
            )
            event_ids.append(cursor.lastrowid)

    return event_ids


def get_market_events(symbol: str | None = None, limit: int = 100):
    """Retrieve the latest saved market events."""
    query = """
        SELECT id, timestamp, symbol, market_type, event_type,
               bid, ask, last_price, volume,
               aggressor_side, source, data_quality
        FROM market_events
    """

    parameters = []

    if symbol:
        query += " WHERE symbol = ?"
        parameters.append(symbol.upper())

    query += " ORDER BY id DESC LIMIT ?"
    parameters.append(limit)

    with get_connection() as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, parameters).fetchall()

    return [dict(row) for row in rows]


# --------------------------------------------------
# STRATEGY ALERT STORAGE
# --------------------------------------------------

def save_strategy_alert(
    symbol: str,
    market_type: str,
    strategy: str,
    direction: str | None,
    score: int | None,
    setup_quality: str | None,
    message: str,
    payload: dict,
    dedupe_key: str
):
    """
    Save a strategy alert.

    The dedupe_key prevents the same alert from being
    inserted more than once.
    """

    if not dedupe_key or not dedupe_key.strip():
        raise ValueError("A non-empty dedupe_key is required.")

    if not isinstance(payload, dict):
        raise ValueError("Alert payload must be a dictionary.")

    payload_json = json.dumps(payload, default=str)

    with get_connection() as connection:
        cursor = connection.execute("""
            INSERT OR IGNORE INTO strategy_alerts (
                created_at,
                symbol,
                market_type,
                strategy,
                direction,
                score,
                setup_quality,
                status,
                message,
                dedupe_key,
                payload_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, ?, ?)
        """, (
            datetime.now(timezone.utc).isoformat(),
            symbol.upper(),
            market_type.lower(),
            strategy,
            direction,
            score,
            setup_quality,
            message,
            dedupe_key,
            payload_json
        ))

        connection.commit()

        if cursor.rowcount == 1:
            return {
                "status": "created",
                "alert_id": cursor.lastrowid,
                "duplicate": False
            }

        existing = connection.execute("""
            SELECT id
            FROM strategy_alerts
            WHERE dedupe_key = ?
        """, (dedupe_key,)).fetchone()

        return {
            "status": "duplicate",
            "alert_id": existing[0] if existing else None,
            "duplicate": True
        }


def get_strategy_alerts(
    symbol: str | None = None,
    status: str | None = None,
    limit: int = 100
):
    """Retrieve strategy alerts with optional filters."""

    if not isinstance(limit, int) or isinstance(limit, bool):
        raise ValueError("Limit must be an integer.")

    if limit < 1 or limit > 1000:
        raise ValueError("Limit must be between 1 and 1000.")

    query = """
        SELECT *
        FROM strategy_alerts
        WHERE 1 = 1
    """

    parameters = []

    if symbol:
        query += " AND symbol = ?"
        parameters.append(symbol.upper())

    if status:
        query += " AND status = ?"
        parameters.append(status.lower())

    query += " ORDER BY id DESC LIMIT ?"
    parameters.append(limit)

    with get_connection() as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, parameters).fetchall()

    alerts = []

    for row in rows:
        alert = dict(row)
        alert["payload"] = json.loads(alert.pop("payload_json"))
        alerts.append(alert)

    return alerts


def acknowledge_strategy_alert(alert_id: int):
    """Mark a strategy alert as acknowledged."""

    with get_connection() as connection:
        cursor = connection.execute("""
            UPDATE strategy_alerts
            SET status = 'acknowledged',
                acknowledged_at = ?
            WHERE id = ?
        """, (
            datetime.now(timezone.utc).isoformat(),
            alert_id
        ))

        connection.commit()

        if cursor.rowcount == 0:
            return {
                "status": "not_found",
                "alert_id": alert_id
            }

        return {
            "status": "success",
            "alert_id": alert_id,
            "message": "Alert acknowledged successfully."
        }


if __name__ == "__main__":
    initialize_database()
    print("TradePilot AI database initialized successfully!")


def get_broker_quotes(
    broker_symbol: str,
    canonical_symbol: str,
    start: datetime,
    end: datetime,
) -> list[dict]:
    """
    Read genuine MT5 broker quotes for one broker symbol in [start, end).

    Read-only: a single SELECT. Only rows written by the MT5 adapter are
    returned (source "mt5:<broker symbol>", data_quality "broker",
    event_type "quote", market_type "cfd"), so test, synthetic and manual
    rows are never included, and broker symbols that share a canonical
    symbol (for example USTEC and USTECH100M) are never mixed.
    """

    if start.tzinfo is None or end.tzinfo is None:
        raise ValueError("Quote window bounds must be timezone-aware.")

    start = start.astimezone(timezone.utc)
    end = end.astimezone(timezone.utc)

    # Coarse text bounds widened by a minute; the exact [start, end)
    # filter is applied after parsing each timestamp.
    lower = (start - timedelta(minutes=1)).isoformat()
    upper = (end + timedelta(minutes=1)).isoformat()

    with get_connection() as connection:
        rows = connection.execute(
            """
            SELECT id, timestamp, bid, ask
            FROM market_events
            WHERE source = ?
              AND symbol = ?
              AND market_type = 'cfd'
              AND event_type = 'quote'
              AND data_quality = 'broker'
              AND timestamp >= ?
              AND timestamp < ?
            ORDER BY timestamp, id
            """,
            (f"mt5:{broker_symbol}", canonical_symbol, lower, upper),
        ).fetchall()

    quotes = []

    for event_id, timestamp_text, bid, ask in rows:
        try:
            timestamp = datetime.fromisoformat(timestamp_text)
        except (TypeError, ValueError):
            continue

        if timestamp.tzinfo is None:
            continue

        if start <= timestamp < end:
            quotes.append({
                "id": event_id,
                "timestamp": timestamp,
                "bid": bid,
                "ask": ask,
            })

    return quotes
