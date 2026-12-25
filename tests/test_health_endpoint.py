"""
B4 tests: /health reports API, MT5 and market-data freshness separately
and never reports "healthy" when MT5 is down or data is stale.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from services.health import build_health_report
from services.mt5_poller import mt5_market_data_poller


client = TestClient(app)

NOW = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)
MAX_AGE = 60


def symbol(age_seconds=None, status="receiving"):
    tick_time = (
        None if age_seconds is None
        else (NOW - timedelta(seconds=age_seconds)).isoformat()
    )
    return {"status": status, "last_tick_time": tick_time}


def poller_status(running=True, connected=True, **symbols):
    return {
        "running": running,
        "connected": connected,
        "last_error": None if connected else "MT5 connection lost.",
        "last_connection_attempt": NOW.isoformat(),
        "symbols": symbols or {
            "USTEC": symbol(age_seconds=1),
            "US30": symbol(age_seconds=2),
        },
    }


def report(status):
    return build_health_report(status, MAX_AGE, now=NOW)


# --------------------------------------------------
# PURE REPORT LOGIC
# --------------------------------------------------

def test_all_good_is_healthy():
    result = report(poller_status())

    assert result["status"] == "healthy"
    assert result["api"] == "ok"
    assert result["mt5_connected"] is True
    assert result["mt5_poller"] == "running"
    assert result["market_data"]["status"] == "fresh"
    assert result["market_data"]["last_valid_tick_time"] == (
        NOW - timedelta(seconds=1)
    ).isoformat()
    assert result["issues"] == []


def test_disconnected_mt5_is_degraded():
    result = report(poller_status(connected=False))

    assert result["status"] == "degraded"
    assert result["mt5_connected"] is False
    assert result["mt5"]["last_error"] == "MT5 connection lost."
    assert any("not connected" in issue for issue in result["issues"])


def test_stopped_poller_is_degraded():
    result = report(poller_status(running=False, connected=False))

    assert result["status"] == "degraded"
    assert result["mt5_poller"] == "stopped"
    assert any("not running" in issue for issue in result["issues"])


def test_one_stale_symbol_is_degraded():
    result = report(poller_status(
        USTEC=symbol(age_seconds=1),
        US30=symbol(age_seconds=600, status="waiting_for_tick"),
    ))

    assert result["status"] == "degraded"
    assert result["market_data"]["status"] == "stale"
    assert result["market_data"]["symbols"]["US30"]["status"] == "stale"
    assert result["market_data"]["symbols"]["USTEC"]["status"] == "fresh"
    assert any("US30" in issue and "stale" in issue for issue in result["issues"])


def test_no_data_yet_is_degraded():
    result = report(poller_status(USTEC=symbol(), US30=symbol()))

    assert result["status"] == "degraded"
    assert result["market_data"]["status"] == "no_data"
    assert result["market_data"]["last_valid_tick_time"] is None


@pytest.mark.parametrize("age, expected", [(60, "fresh"), (61, "stale")])
def test_freshness_boundary(age, expected):
    result = report(poller_status(USTEC=symbol(age_seconds=age)))

    assert result["market_data"]["symbols"]["USTEC"]["status"] == expected


def test_connected_but_stale_is_not_healthy():
    """Connected to MT5 does not mean the data is usable."""
    result = report(poller_status(
        USTEC=symbol(age_seconds=3600),
        US30=symbol(age_seconds=3600),
    ))

    assert result["mt5_connected"] is True
    assert result["status"] == "degraded"


# --------------------------------------------------
# ENDPOINT
# --------------------------------------------------

@pytest.fixture
def poller_state(monkeypatch):
    """Set the real poller's status fields for one test."""

    def apply(running, connected, tick_age_seconds):
        now = datetime.now(timezone.utc)
        symbols = {
            name: {
                **details,
                "status": "receiving",
                "last_tick_time": (
                    None if tick_age_seconds is None
                    else (now - timedelta(seconds=tick_age_seconds)).isoformat()
                ),
            }
            for name, details in mt5_market_data_poller._symbol_status.items()
        }
        monkeypatch.setattr(mt5_market_data_poller, "_running", running)
        monkeypatch.setattr(mt5_market_data_poller, "_connected", connected)
        monkeypatch.setattr(mt5_market_data_poller, "_symbol_status", symbols)

    return apply


def test_health_endpoint_healthy(poller_state):
    poller_state(running=True, connected=True, tick_age_seconds=1)

    data = client.get("/health").json()

    assert data["status"] == "healthy"
    assert set(data["market_data"]["symbols"]) == {"USTEC", "US30"}


def test_health_endpoint_reports_disconnect(poller_state):
    poller_state(running=True, connected=False, tick_age_seconds=1)

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "degraded"
    assert response.json()["mt5_connected"] is False


def test_health_endpoint_reports_stale_data(poller_state):
    poller_state(running=True, connected=True, tick_age_seconds=900)

    data = client.get("/health").json()

    assert data["status"] == "degraded"
    assert data["market_data"]["status"] == "stale"


def test_health_endpoint_when_poller_not_started():
    """In tests the lifespan does not run, so the poller is stopped."""
    data = client.get("/health").json()

    assert data["status"] == "degraded"
    assert data["mt5_poller"] == "stopped"
    assert data["api"] == "ok"
