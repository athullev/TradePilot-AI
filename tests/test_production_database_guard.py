"""
Prove that the test-suite guard in tests/conftest.py blocks every way of
opening the production database through sqlite3.connect, while in-memory
and temporary databases keep working.

Blocked cases must raise before SQLite opens anything, so these tests
never read or write the production database.
"""

import os
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

import pytest

from services import market_data_store


# DATA_DIR is not redirected by the isolation fixture, so this is the
# real production location for this checkout.
PRODUCTION_DB = Path(market_data_store.DATA_DIR) / "tradepilot.db"
POSIX = PRODUCTION_DB.as_posix()


def assert_blocked(database, **kwargs):
    with pytest.raises(RuntimeError, match="production database"):
        connection = sqlite3.connect(database, **kwargs)
        # Only reached if the guard failed.
        connection.close()


def assert_usable(database, **kwargs):
    connection = sqlite3.connect(database, **kwargs)
    try:
        connection.execute("CREATE TABLE IF NOT EXISTS probe (x INTEGER)")
        connection.execute("INSERT INTO probe VALUES (1)")
        assert connection.execute("SELECT COUNT(*) FROM probe").fetchone()[0] >= 1
    finally:
        connection.close()


# --------------------------------------------------
# NORMAL PATH ACCESS: BLOCKED
# --------------------------------------------------

def _relative_production_path():
    try:
        return os.path.relpath(PRODUCTION_DB)
    except ValueError:
        pytest.skip("Working directory is on a different drive.")


@pytest.mark.parametrize(
    "make_path",
    [
        pytest.param(lambda: str(PRODUCTION_DB), id="str"),
        pytest.param(lambda: PRODUCTION_DB, id="pathlib"),
        pytest.param(lambda: os.fsencode(str(PRODUCTION_DB)), id="bytes"),
        pytest.param(lambda: POSIX, id="forward-slashes"),
        pytest.param(lambda: str(PRODUCTION_DB).replace("/", "\\"), id="backslashes"),
        pytest.param(
            lambda: str(PRODUCTION_DB.parent / ".." / "data" / PRODUCTION_DB.name),
            id="dot-dot-segments",
        ),
        pytest.param(_relative_production_path, id="relative"),
    ],
)
def test_plain_path_to_production_database_is_blocked(make_path):
    assert_blocked(make_path())


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths are case-insensitive")
@pytest.mark.parametrize("transform", [str.upper, str.lower, str.swapcase])
def test_windows_path_case_variants_are_blocked(transform):
    assert_blocked(transform(str(PRODUCTION_DB)))


def test_other_checkout_data_database_is_blocked(tmp_path):
    # For example the main repository's data/tradepilot.db when the
    # suite runs inside a git worktree.
    assert_blocked(tmp_path / "data" / "tradepilot.db")


# --------------------------------------------------
# SQLITE URI ACCESS: BLOCKED
# --------------------------------------------------

PRODUCTION_URIS = [
    pytest.param(lambda: f"file:{POSIX}", id="file:path"),
    pytest.param(lambda: f"file:{POSIX}?mode=ro", id="file:path?mode=ro"),
    pytest.param(lambda: f"file:{POSIX}?mode=rw#fragment", id="query-and-fragment"),
    pytest.param(lambda: f"file:/{POSIX}", id="file:/path"),
    pytest.param(lambda: f"file:///{POSIX}", id="file:///path"),
    pytest.param(lambda: f"file://localhost/{POSIX}", id="localhost-authority"),
    pytest.param(lambda: PRODUCTION_DB.as_uri(), id="pathlib-as_uri"),
    pytest.param(lambda: f"file:{quote(POSIX)}", id="percent-encoded"),
    pytest.param(lambda: f"file:///{quote(POSIX, safe='/:')}", id="percent-encoded-spaces"),
    pytest.param(lambda: f"FILE:{POSIX}", id="uppercase-scheme"),
    pytest.param(lambda: f"file:{_relative_production_path()}", id="relative-uri"),
]


@pytest.mark.parametrize("make_uri", PRODUCTION_URIS)
@pytest.mark.parametrize("uri_flag", [True, False], ids=["uri=True", "uri=False"])
def test_uri_to_production_database_is_blocked(make_uri, uri_flag):
    assert_blocked(make_uri(), uri=uri_flag)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows paths are case-insensitive")
def test_uri_case_variant_is_blocked():
    assert_blocked(f"file:///{POSIX.upper()}?mode=ro", uri=True)


# --------------------------------------------------
# IN-MEMORY AND TEMPORARY DATABASES: ALLOWED
# --------------------------------------------------

@pytest.mark.parametrize(
    "database, kwargs",
    [
        pytest.param(":memory:", {}, id=":memory:"),
        pytest.param("", {}, id="empty-temporary"),
        pytest.param("file::memory:", {"uri": True}, id="file::memory:"),
        pytest.param(
            "file:guard_memdb?mode=memory&cache=shared",
            {"uri": True},
            id="named-shared-memory",
        ),
    ],
)
def test_in_memory_databases_are_allowed(database, kwargs):
    assert_usable(database, **kwargs)


def test_temporary_database_paths_are_allowed(tmp_path):
    assert_usable(str(tmp_path / "plain.db"))
    assert_usable(tmp_path / "pathlib.db")
    assert_usable(os.fsencode(str(tmp_path / "bytes.db")))
    # Same file name as production, but not in a data/ folder.
    assert_usable(tmp_path / "tradepilot.db")


def test_temporary_database_uri_is_allowed(tmp_path):
    database = tmp_path / "uri.db"
    assert_usable(database.as_uri() + "?mode=rwc", uri=True)
    assert database.exists()


def test_application_uses_isolated_temporary_database(isolated_database, tmp_path):
    assert market_data_store.DATABASE_PATH == isolated_database
    assert Path(isolated_database).parent == tmp_path

    with market_data_store.get_connection() as connection:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

    assert {"market_events", "strategy_alerts"} <= tables
