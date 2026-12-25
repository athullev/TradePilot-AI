"""
Read-only Quote-derived Time-at-Price Profile endpoint.
"""

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from main import app
from schemas.market_data import MarketEvent
from services import market_data_store
from services.instruments import cfd_spec_registry, validate_cfd_symbol_info

client = TestClient(app)

# Wednesday 2026-03-04 (EST): RTH = 14:30-21:00 UTC
RTH_OPEN = datetime(2026, 3, 4, 14, 30, tzinfo=timezone.utc)
URL = "/market-profile/tpo/USTEC?session_date=2026-03-04"


def set_spec(symbol="USTEC", tick=0.01, point=0.01, digits=2, trade_mode=4):
    info = SimpleNamespace(trade_tick_size=tick, point=point, digits=digits, trade_mode=trade_mode)
    cfd_spec_registry.update(validate_cfd_symbol_info(symbol, info))


def store_quote(timestamp, bid, ask, broker="USTEC", canonical="NASDAQ_CFD",
                source=None, quality="broker"):
    market_data_store.save_market_event(MarketEvent(
        symbol=canonical, market_type="cfd", event_type="quote",
        bid=bid, ask=ask, source=source or f"mt5:{broker}",
        data_quality=quality, timestamp=timestamp,
    ))


def store_trade(timestamp, price):
    market_data_store.save_market_event(MarketEvent(
        symbol="NQ", market_type="futures", event_type="trade",
        last_price=price, volume=5, aggressor_side="buy",
        source="synthetic_generator", data_quality="unknown", timestamp=timestamp,
    ))


def database_digest():
    return hashlib.sha256(market_data_store.DATABASE_PATH.read_bytes()).hexdigest()


def seed_session():
    # Period A: mids 18000.00 .. 18012.00 ; period B: mids 18004.00 .. 18006.00
    store_quote(RTH_OPEN + timedelta(minutes=1), 17999.99, 18000.01)
    store_quote(RTH_OPEN + timedelta(minutes=2), 18011.99, 18012.01)
    store_quote(RTH_OPEN + timedelta(minutes=31), 18003.99, 18004.01)
    store_quote(RTH_OPEN + timedelta(minutes=32), 18005.99, 18006.01)


# --------------------------------------------------
# UNKNOWN SPEC: NO CALCULATION
# --------------------------------------------------

def test_unknown_tick_size_refuses_calculation():
    seed_session()

    data = client.get(URL).json()

    assert data["status"] == "unavailable"
    assert data["profile"] is None
    assert "tick size is unknown" in data["reason"]
    assert data["instrument_spec"]["status"] == "unknown"
    assert data["instrument_spec"]["tick_size"] is None


def test_invalid_broker_spec_refuses_calculation():
    set_spec(tick=0.015, point=0.01)   # not a multiple of point -> unknown
    seed_session()

    data = client.get(URL).json()

    assert data["status"] == "unavailable"
    assert "whole multiple" in data["reason"]


def test_row_size_not_multiple_of_tick_is_unavailable():
    set_spec(tick=3.0, point=1.0, digits=0)   # row 5 is not a multiple of 3
    seed_session()

    data = client.get(URL).json()

    assert data["status"] == "unavailable"
    assert "whole multiple of the tick size" in data["reason"]


# --------------------------------------------------
# PROFILE FROM GENUINE BROKER QUOTES ONLY
# --------------------------------------------------

def test_profile_built_from_broker_quotes():
    set_spec()
    seed_session()

    data = client.get(URL).json()
    profile = data["profile"]

    assert data["status"] == "ok"
    assert profile["coverage"]["quotes_used"] == 4
    # Row size 5 for USTEC: A marks 18000,18005,18010 ; B marks 18000,18005.
    rows = {row["price_low"]: row["tpo_count"] for row in profile["rows"]}
    assert rows == {18010.0: 1, 18005.0: 2, 18000.0: 2}
    # POC tie between 18000 and 18005: centre of range (18005) wins.
    assert profile["poc"]["price_low"] == 18005.0
    assert profile["initial_balance"] == {
        "low": 18000.0, "high": 18012.0, "periods": 2, "complete": True,
    }


def test_other_sources_and_broker_symbols_are_excluded():
    set_spec()
    seed_session()
    inside = RTH_OPEN + timedelta(minutes=5)
    store_quote(inside, 15000.0, 15000.02, broker="USTECH100M")         # other broker symbol
    store_quote(inside, 15000.0, 15000.02, source="manual_test")        # manual row
    store_quote(inside, 15000.0, 15000.02, quality="unknown",
                source="mt5:USTEC")                                       # not broker quality
    store_quote(inside, 15000.0, 15000.02, broker="US30", canonical="US30_CFD")
    store_trade(inside, 15000.0)                                          # synthetic trade

    profile = client.get(URL).json()["profile"]

    assert profile["coverage"]["quotes_used"] == 4
    assert min(row["price_low"] for row in profile["rows"]) == 18000.0


def test_quotes_outside_rth_are_excluded_but_in_analytical_day():
    set_spec()
    seed_session()
    store_quote(datetime(2026, 3, 4, 2, 0, tzinfo=timezone.utc), 17899.99, 17900.01)

    rth = client.get(URL).json()["profile"]
    day = client.get(URL + "&segment=analytical_day").json()

    assert rth["coverage"]["quotes_used"] == 4
    assert day["profile"]["coverage"]["quotes_used"] == 5
    assert day["profile"]["initial_balance"] is None
    assert day["analytical_session"]["start"] == "2026-03-03T23:00:00+00:00"


def test_rth_window_follows_dst():
    set_spec()
    # Monday 2026-03-09 is EDT: RTH opens 13:30 UTC.
    store_quote(datetime(2026, 3, 9, 13, 35, tzinfo=timezone.utc), 17999.99, 18000.01)

    data = client.get("/market-profile/tpo/USTEC?session_date=2026-03-09").json()

    assert data["analytical_session"]["start"] == "2026-03-09T13:30:00+00:00"
    assert data["profile"]["coverage"]["quotes_used"] == 1


def test_no_quotes_gives_no_data():
    set_spec()

    data = client.get(URL).json()

    assert data["status"] == "no_data"
    assert data["profile"]["poc"] is None


# --------------------------------------------------
# READ-ONLY
# --------------------------------------------------

def test_endpoint_does_not_modify_database():
    set_spec()
    seed_session()
    before = database_digest()

    for query in ["", "&segment=analytical_day"]:
        assert client.get(URL + query).status_code == 200

    assert database_digest() == before


def test_get_broker_quotes_filters_exactly():
    seed_session()
    store_quote(RTH_OPEN + timedelta(hours=6, minutes=30), 18000.0, 18000.02)  # at end: excluded

    quotes = market_data_store.get_broker_quotes(
        "USTEC", "NASDAQ_CFD", RTH_OPEN, RTH_OPEN + timedelta(hours=6, minutes=30)
    )

    assert len(quotes) == 4
    assert all(q["timestamp"].tzinfo is not None for q in quotes)


def test_get_broker_quotes_requires_aware_bounds():
    with pytest.raises(ValueError):
        market_data_store.get_broker_quotes(
            "USTEC", "NASDAQ_CFD", datetime(2026, 3, 4), datetime(2026, 3, 5)
        )


def test_endpoint_needs_no_api_key(monkeypatch):
    monkeypatch.setenv("TRADEPILOT_API_KEY", "x" * 32)

    assert client.get(URL).status_code == 200


# --------------------------------------------------
# LABELLING AND SEPARATION OF SESSIONS
# --------------------------------------------------

def test_response_is_labelled_and_separates_broker_availability():
    set_spec(trade_mode=4)

    data = client.get(URL).json()

    assert data["label"] == "Quote-derived Time-at-Price Profile"
    assert "not broker trading hours" in data["analytical_session"]["label"]
    assert data["broker_trading_availability"]["trading_hours"] == "unknown"
    assert data["broker_trading_availability"]["trade_mode"] == "full"
    assert any("not traded volume" in note for note in data["notes"])


def test_response_has_no_volume_cvd_or_aggressor_fields():
    set_spec()
    seed_session()

    def keys(value):
        if isinstance(value, dict):
            for key, inner in value.items():
                yield key
                yield from keys(inner)
        elif isinstance(value, list):
            for inner in value:
                yield from keys(inner)

    data = client.get(URL).json()

    for key in keys(data):
        assert not any(word in key.lower() for word in ("volume", "cvd", "delta", "aggressor"))


# --------------------------------------------------
# INPUT VALIDATION
# --------------------------------------------------

@pytest.mark.parametrize(
    "url",
    [
        "/market-profile/tpo/NQ?session_date=2026-03-04",           # futures symbol
        "/market-profile/tpo/NASDAQ_CFD?session_date=2026-03-04",   # canonical, not broker
        "/market-profile/tpo/EURUSD?session_date=2026-03-04",
        "/market-profile/tpo/USTEC?session_date=2026-03-07",        # Saturday RTH
        "/market-profile/tpo/USTEC?session_date=2026-03-04&segment=globex",
        "/market-profile/tpo/USTEC?session_date=not-a-date",
    ],
)
def test_invalid_requests_return_422(url):
    assert client.get(url).status_code == 422


def test_lowercase_broker_symbol_accepted():
    set_spec()

    assert client.get("/market-profile/tpo/ustec?session_date=2026-03-04").json()["broker_symbol"] == "USTEC"


def test_mt5_status_reports_symbol_specs():
    set_spec()

    specs = client.get("/mt5/status").json()["symbol_specs"]

    assert specs["USTEC"]["status"] == "known"
    assert specs["US30"]["status"] == "unknown"
