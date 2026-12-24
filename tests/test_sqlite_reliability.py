"""
SQLite connection lifecycle, transaction and locking tests.

All tests run against the temporary database supplied by the autouse
``isolated_database`` fixture in tests/conftest.py.
"""

import sqlite3
import time

import pytest

from schemas.market_data import MarketEvent
from services import market_data_store
from services.market_data_store import (
    get_connection,
    get_market_events,
    save_market_event,
    save_market_events,
)


def trade(price=21500.0, source="test"):
    return MarketEvent(
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=price,
        volume=1,
        aggressor_side="buy",
        source=source,
        data_quality="exchange",
    )


def count_events():
    with get_connection() as connection:
        return connection.execute(
            "SELECT COUNT(*) FROM market_events"
        ).fetchone()[0]


def test_connection_is_closed_after_use():
    with get_connection() as connection:
        connection.execute("SELECT 1")

    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_connection_is_closed_after_error():
    with pytest.raises(RuntimeError):
        with get_connection() as connection:
            raise RuntimeError("boom")

    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


def test_changes_are_committed_on_success():
    with get_connection() as connection:
        connection.execute(
            "INSERT INTO market_events (timestamp, symbol, market_type, "
            "event_type, aggressor_side, source, data_quality) "
            "VALUES ('2026-01-01T00:00:00+00:00', 'NQ', 'futures', "
            "'trade', 'buy', 'test', 'exchange')"
        )

    assert count_events() == 1


def test_changes_are_rolled_back_on_error():
    with pytest.raises(RuntimeError):
        with get_connection() as connection:
            connection.execute(
                "INSERT INTO market_events (timestamp, symbol, market_type, "
                "event_type, aggressor_side, source, data_quality) "
                "VALUES ('2026-01-01T00:00:00+00:00', 'NQ', 'futures', "
                "'trade', 'buy', 'test', 'exchange')"
            )
            raise RuntimeError("fail after insert")

    assert count_events() == 0


def test_save_market_events_stores_all_events_in_order():
    events = [trade(21500.0 + index) for index in range(3)]

    event_ids = save_market_events(events)

    assert len(event_ids) == 3
    assert event_ids == sorted(event_ids)

    stored = get_market_events(limit=10)
    assert [row["last_price"] for row in reversed(stored)] == [
        21500.0, 21501.0, 21502.0,
    ]


@pytest.mark.parametrize("bad_index", [0, 1, 2])
def test_save_market_events_is_all_or_nothing(bad_index):
    events = [trade(21500.0 + index) for index in range(3)]
    # A broken event (no timestamp) makes its insert fail.
    events[bad_index] = MarketEvent.model_construct(
        **{**trade().model_dump(), "timestamp": None}
    )

    with pytest.raises(AttributeError):
        save_market_events(events)

    assert count_events() == 0


def test_busy_timeout_waits_then_raises_while_another_writer_holds_lock(
    monkeypatch,
):
    monkeypatch.setattr(
        market_data_store, "SQLITE_BUSY_TIMEOUT_SECONDS", 0.3
    )

    blocker = sqlite3.connect(market_data_store.DATABASE_PATH, timeout=0)

    try:
        blocker.execute("BEGIN IMMEDIATE")

        started = time.monotonic()

        with pytest.raises(sqlite3.OperationalError, match="locked"):
            save_market_event(trade())

        waited = time.monotonic() - started
        assert waited >= 0.25

    finally:
        blocker.rollback()
        blocker.close()

    # Once the other writer has finished, writes succeed again.
    assert save_market_event(trade()) is not None
    assert count_events() == 1


def test_default_busy_timeout_is_configured():
    assert market_data_store.SQLITE_BUSY_TIMEOUT_SECONDS >= 5
