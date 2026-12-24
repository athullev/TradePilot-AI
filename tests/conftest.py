"""
Shared pytest safety configuration for TradePilot AI.

1. Database isolation
   Every test runs against a fresh temporary SQLite database.
   ``services.market_data_store.get_connection`` reads the module-level
   ``DATABASE_PATH`` at call time, so redirecting that attribute redirects
   every database access made by the application code.

2. Production database guard
   ``sqlite3.connect`` refuses the real ``data/tradepilot.db`` during
   tests, and the run fails if that file changes between session start
   and session finish.

3. MT5 terminal guard
   MetaTrader 5 functions that connect to a terminal, log in or touch
   orders are blocked for the whole test session. Unit tests mock the
   read-only quote functions they need.
"""

import hashlib
import sqlite3
from pathlib import Path

import pytest

from services import market_data_store


# --------------------------------------------------
# PRODUCTION DATABASE PROTECTION
# --------------------------------------------------

# Captured at import time, before any fixture redirects it.
PRODUCTION_DATABASE_PATH = Path(market_data_store.DATABASE_PATH).resolve()

_original_sqlite_connect = sqlite3.connect
_production_fingerprint = None


def _is_production_database(database) -> bool:
    if not isinstance(database, (str, Path)):
        return False

    text = str(database)

    if text == ":memory:" or text.startswith("file:"):
        return False

    path = Path(text).resolve()

    return path == PRODUCTION_DATABASE_PATH or (
        path.name == PRODUCTION_DATABASE_PATH.name
        and path.parent.name == "data"
    )


def _guarded_sqlite_connect(database, *args, **kwargs):
    if _is_production_database(database):
        raise RuntimeError(
            f"Tests must not open the production database: {database}"
        )

    return _original_sqlite_connect(database, *args, **kwargs)


def _fingerprint(path: Path):
    if not path.exists():
        return {"exists": False}

    stat = path.stat()

    return {
        "exists": True,
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }


# --------------------------------------------------
# MT5 TERMINAL PROTECTION
# --------------------------------------------------

_BLOCKED_MT5_FUNCTIONS = (
    "initialize",
    "login",
    "order_send",
    "order_check",
)

_original_mt5_functions = {}


def _blocked_mt5_call(name):
    def blocked(*args, **kwargs):
        raise RuntimeError(
            f"MetaTrader5.{name}() is blocked during tests."
        )

    return blocked


# --------------------------------------------------
# PYTEST HOOKS
# --------------------------------------------------

def pytest_configure(config):
    try:
        import MetaTrader5 as mt5
    except ImportError:
        return

    for name in _BLOCKED_MT5_FUNCTIONS:
        if hasattr(mt5, name):
            _original_mt5_functions[name] = getattr(mt5, name)
            setattr(mt5, name, _blocked_mt5_call(name))


def pytest_unconfigure(config):
    if not _original_mt5_functions:
        return

    import MetaTrader5 as mt5

    for name, function in _original_mt5_functions.items():
        setattr(mt5, name, function)

    _original_mt5_functions.clear()


def pytest_sessionstart(session):
    global _production_fingerprint
    _production_fingerprint = _fingerprint(PRODUCTION_DATABASE_PATH)


def pytest_sessionfinish(session, exitstatus):
    if _production_fingerprint is None:
        return

    if _fingerprint(PRODUCTION_DATABASE_PATH) != _production_fingerprint:
        session.exitstatus = pytest.ExitCode.TESTS_FAILED

        reporter = session.config.pluginmanager.get_plugin(
            "terminalreporter"
        )

        if reporter is not None:
            reporter.write_line(
                "ERROR: production database changed during the test run: "
                f"{PRODUCTION_DATABASE_PATH}",
                red=True,
            )


# --------------------------------------------------
# FIXTURES
# --------------------------------------------------

@pytest.fixture(autouse=True)
def isolated_database(tmp_path, monkeypatch):
    """
    Point the application at a fresh temporary SQLite database.

    Tests that define their own temporary database fixture can still
    override DATABASE_PATH; this fixture runs first.
    """

    monkeypatch.setattr(sqlite3, "connect", _guarded_sqlite_connect)

    database_path = tmp_path / "tradepilot_test.db"

    monkeypatch.setattr(
        market_data_store,
        "DATABASE_PATH",
        database_path,
    )

    market_data_store.initialize_database()

    return database_path
