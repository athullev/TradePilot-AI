"""
Shared pytest safety configuration for TradePilot AI.

1. Database isolation
   Every test runs against a fresh temporary SQLite database.
   ``services.market_data_store.get_connection`` reads the module-level
   ``DATABASE_PATH`` at call time, so redirecting that attribute redirects
   every database access made by the application code.

2. Production database guard
   ``sqlite3.connect`` refuses the real ``data/tradepilot.db`` during
   tests, whether it is given as a plain path, bytes, a path object or
   an SQLite ``file:`` URI. In-memory and temporary databases are
   allowed. As a backstop, the run fails if that file changes between
   session start and session finish.

3. MT5 terminal guard
   MetaTrader 5 functions that connect to a terminal, log in or touch
   orders are blocked for the whole test session. Unit tests mock the
   read-only quote functions they need.
"""

import hashlib
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, unquote

import pytest

from services import market_data_store


# --------------------------------------------------
# PRODUCTION DATABASE PROTECTION
# --------------------------------------------------

# Captured at import time, before any fixture redirects it.
PRODUCTION_DATABASE_PATH = Path(market_data_store.DATABASE_PATH).resolve()

_original_sqlite_connect = sqlite3.connect
_production_fingerprint = None


_IN_MEMORY = object()
_WINDOWS_DRIVE_URI_PATH = re.compile(r"^/[A-Za-z]:")


def _canonical_path(path) -> str:
    """
    Absolute, symlink-resolved, case-normalised path.

    ``os.path.normcase`` makes the comparison case-insensitive and
    slash-agnostic on Windows, matching how the filesystem behaves.
    """
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


_PRODUCTION_CANONICAL = _canonical_path(PRODUCTION_DATABASE_PATH)
_PRODUCTION_NAME = os.path.normcase(PRODUCTION_DATABASE_PATH.name)
_DATA_DIR_NAME = os.path.normcase("data")


def _sqlite_uri_target(text: str):
    """
    Return the filesystem path an SQLite ``file:`` URI refers to,
    or ``_IN_MEMORY`` for in-memory databases.

    Handles ``file:path``, ``file:/path``, ``file:///C:/path``,
    ``file://localhost/path``, percent-encoding, query strings
    and fragments, following https://sqlite.org/uri.html.
    """
    rest = text[len("file:"):].split("#", 1)[0]
    path_part, _, query = rest.partition("?")
    params = parse_qs(query)

    if (
        "memory" in params.get("mode", [])
        or "memdb" in params.get("vfs", [])
    ):
        return _IN_MEMORY

    if path_part.startswith("//"):
        authority_end = path_part.find("/", 2)
        path_part = "" if authority_end == -1 else path_part[authority_end:]

    path = unquote(path_part)

    if _WINDOWS_DRIVE_URI_PATH.match(path):
        path = path[1:]

    if path in ("", ":memory:"):
        return _IN_MEMORY

    return path


def _matches_production(path) -> bool:
    try:
        canonical = _canonical_path(path)
    except (OSError, ValueError):
        # Fail closed: refuse anything that cannot be resolved.
        return True

    if canonical == _PRODUCTION_CANONICAL:
        return True

    # Also refuse any other checkout's data/tradepilot.db
    # (for example the main repository when running in a worktree).
    return (
        os.path.basename(canonical) == _PRODUCTION_NAME
        and os.path.basename(os.path.dirname(canonical)) == _DATA_DIR_NAME
    )


def _is_production_database(database) -> bool:
    """
    True if ``database`` (str, bytes or path-like, plain path or SQLite
    ``file:`` URI) refers to the production database.
    """
    try:
        text = os.fsdecode(os.fspath(database))
    except TypeError:
        # sqlite3.connect rejects these types itself.
        return False

    if text in ("", ":memory:"):
        # Private temporary or in-memory database.
        return False

    candidates = [text]

    if text[:5].lower() == "file:":
        target = _sqlite_uri_target(text)

        if target is _IN_MEMORY:
            return False

        # Check both readings: as a URI (uri=True) and as a literal
        # filename (uri=False).
        candidates.append(target)

    return any(_matches_production(candidate) for candidate in candidates)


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
def no_api_key_from_environment(monkeypatch):
    """
    Start every test with write protection disabled, whatever the
    developer's shell has set. Security tests set the key explicitly.
    """
    monkeypatch.delenv("TRADEPILOT_API_KEY", raising=False)


@pytest.fixture(autouse=True)
def empty_cfd_spec_registry():
    """No broker CFD spec is known unless a test sets one."""
    from services.instruments import cfd_spec_registry

    cfd_spec_registry.clear()
    yield
    cfd_spec_registry.clear()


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
