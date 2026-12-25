"""
Phase 4: read-only endpoints for the Vite dashboard, and contract tests
that pin every backend field the frontend reads (see
frontend-vite/src/lib/api/backendTypes.ts).
"""

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import main
from main import app, cors_origins_from_env
from schemas.market_data import MarketEvent
from services import market_data_store
from services.instruments import cfd_spec_registry, validate_cfd_symbol_info
from services.quote_bars import bar_window, build_quote_bars

client = TestClient(app)
UTC = timezone.utc


def quote(ts, bid, ask, qid=0):
    return {"timestamp": ts, "bid": bid, "ask": ask, "id": qid}


def store_quote(timestamp, bid, ask, broker="USTEC", canonical="NASDAQ_CFD", source=None):
    market_data_store.save_market_event(MarketEvent(
        symbol=canonical, market_type="cfd", event_type="quote", bid=bid, ask=ask,
        source=source or f"mt5:{broker}", data_quality="broker", timestamp=timestamp,
    ))


def keys(value):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from keys(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from keys(inner)


# --------------------------------------------------
# QUOTE BARS: PURE MATHS
# --------------------------------------------------

def test_bars_are_midpoint_ohlc():
    t0 = datetime(2026, 3, 4, 15, 0, tzinfo=UTC)
    quotes = [
        quote(t0 + timedelta(seconds=1), 100.0, 100.2),    # mid 100.1 open
        quote(t0 + timedelta(seconds=20), 100.4, 100.6),   # mid 100.5 high
        quote(t0 + timedelta(seconds=30), 99.8, 100.0),    # mid 99.9 low
        quote(t0 + timedelta(seconds=59), 100.1, 100.3),   # mid 100.2 close
        quote(t0 + timedelta(seconds=61), 101.0, 101.0),   # next bar
    ]

    bars = build_quote_bars(quotes, "1m")

    assert bars == [
        {"time": t0.isoformat(), "open": 100.1, "high": 100.5, "low": 99.9, "close": 100.2, "sample_count": 4},
        {"time": (t0 + timedelta(minutes=1)).isoformat(), "open": 101.0, "high": 101.0,
         "low": 101.0, "close": 101.0, "sample_count": 1},
    ]


def test_bars_keep_half_tick_midpoints_exactly():
    t0 = datetime(2026, 3, 4, 15, 0, tzinfo=UTC)

    bars = build_quote_bars([quote(t0, 49715.9, 49717.0)], "1m")

    assert bars[0]["open"] == 49716.45


def test_bars_skip_invalid_and_crossed_quotes():
    t0 = datetime(2026, 3, 4, 15, 0, tzinfo=UTC)
    quotes = [
        quote(t0, 101.0, 100.0),
        quote(t0, float("nan"), 100.0),
        quote(datetime(2026, 3, 4, 15), 100.0, 100.0),
        quote(t0, 100.0, 100.0),
    ]

    assert build_quote_bars(quotes, "1m")[0]["sample_count"] == 1


def test_empty_periods_are_not_filled():
    t0 = datetime(2026, 3, 4, 15, 0, tzinfo=UTC)
    bars = build_quote_bars([quote(t0, 100, 100), quote(t0 + timedelta(minutes=5), 100, 100)], "1m")

    assert len(bars) == 2


def test_bars_are_order_independent():
    t0 = datetime(2026, 3, 4, 15, 0, tzinfo=UTC)
    quotes = [quote(t0 + timedelta(seconds=i), 100 + i, 100 + i, qid=i) for i in range(10)]

    assert build_quote_bars(list(reversed(quotes)), "1m") == build_quote_bars(quotes, "1m")


def test_4h_bars_align_to_utc_boundaries():
    bars = build_quote_bars([quote(datetime(2026, 3, 4, 15, 7, tzinfo=UTC), 100, 100)], "4H")

    assert bars[0]["time"] == "2026-03-04T12:00:00+00:00"


def test_bar_window_includes_current_bar():
    start, end = bar_window("1m", 3, datetime(2026, 3, 4, 15, 0, 30, tzinfo=UTC))

    assert end == datetime(2026, 3, 4, 15, 1, tzinfo=UTC)
    assert start == datetime(2026, 3, 4, 14, 58, tzinfo=UTC)


@pytest.mark.parametrize("timeframe, limit", [("2m", 10), ("1m", 0), ("1m", 501), ("1m", True)])
def test_bar_window_validation(timeframe, limit):
    with pytest.raises(ValueError):
        bar_window(timeframe, limit, datetime(2026, 3, 4, tzinfo=UTC))


# --------------------------------------------------
# QUOTE BARS: ENDPOINT
# --------------------------------------------------

def test_quote_bars_endpoint_uses_only_this_broker_symbol():
    now = datetime.now(UTC).replace(microsecond=0)
    store_quote(now - timedelta(seconds=5), 18000.0, 18000.5)
    store_quote(now - timedelta(seconds=5), 15000.0, 15000.5, broker="USTECH100M")
    store_quote(now - timedelta(seconds=5), 15000.0, 15000.5, source="manual_test")

    data = client.get("/market-data/quote-bars/USTEC?timeframe=1m&limit=5").json()

    assert data["status"] == "success"
    assert data["label"] == "Quote-derived midpoint OHLC"
    assert sum(bar["sample_count"] for bar in data["bars"]) == 1
    assert data["bars"][-1]["close"] == 18000.25


def test_quote_bars_endpoint_no_data():
    data = client.get("/market-data/quote-bars/US30?timeframe=5m").json()

    assert data["status"] == "no_data"
    assert data["bars"] == []


def test_quote_bars_have_no_volume_fields():
    store_quote(datetime.now(UTC) - timedelta(seconds=5), 18000.0, 18000.5)

    data = client.get("/market-data/quote-bars/USTEC").json()

    assert not any("volume" in key.lower() or "delta" in key.lower() for key in keys(data))
    assert any("not traded or tick volume" in note for note in data["notes"])


@pytest.mark.parametrize(
    "url",
    [
        "/market-data/quote-bars/NQ",
        "/market-data/quote-bars/NASDAQ_CFD",
        "/market-data/quote-bars/USTEC?timeframe=2m",
        "/market-data/quote-bars/USTEC?limit=0",
        "/market-data/quote-bars/USTEC?limit=501",
    ],
)
def test_quote_bars_invalid_requests(url):
    assert client.get(url).status_code == 422


def test_quote_bars_and_catalog_are_read_only():
    store_quote(datetime.now(UTC) - timedelta(seconds=5), 18000.0, 18000.5)
    before = hashlib.sha256(market_data_store.DATABASE_PATH.read_bytes()).hexdigest()

    client.get("/market-data/quote-bars/USTEC")
    client.get("/strategy/catalog")

    assert hashlib.sha256(market_data_store.DATABASE_PATH.read_bytes()).hexdigest() == before


# --------------------------------------------------
# STRATEGY CATALOG
# --------------------------------------------------

def test_catalog_lists_the_engine_strategies():
    data = client.get("/strategy/catalog").json()

    assert [s["id"] for s in data["strategies"]] == [
        "mean_reversion", "trend_following", "momentum_squeeze",
    ]
    assert data["count"] == 3


def test_catalog_has_no_performance_figures():
    data = client.get("/strategy/catalog").json()

    for strategy in data["strategies"]:
        assert strategy["performance"] is None
        assert "No backtest or live performance" in strategy["performance_note"]

    banned = ("win", "profit_factor", "expectancy", "drawdown", "net_r")
    assert not any(any(word in key.lower() for word in banned) for key in keys(data))


def test_catalog_marks_cfds_unavailable():
    for strategy in client.get("/strategy/catalog").json()["strategies"]:
        for symbol in ("NASDAQ_CFD", "US30_CFD"):
            assert strategy["availability"][symbol]["available"] is False
            assert "quotes only" in strategy["availability"][symbol]["reason"]


# --------------------------------------------------
# CORS CONFIGURATION
# --------------------------------------------------

def test_cors_defaults():
    assert cors_origins_from_env(None) == list(main.DEFAULT_CORS_ORIGINS)
    assert cors_origins_from_env("  ") == list(main.DEFAULT_CORS_ORIGINS)


def test_cors_custom_list():
    assert cors_origins_from_env("http://localhost:5173, https://example.test/") == [
        "http://localhost:5173", "https://example.test",
    ]


@pytest.mark.parametrize("value", ["*", "http://a.test,*", "localhost:3000"])
def test_cors_rejects_wildcard_and_invalid(value):
    with pytest.raises(ValueError):
        cors_origins_from_env(value)


def test_cors_allows_vite_dev_origin():
    response = client.options(
        "/health",
        headers={"Origin": "http://localhost:3000", "Access-Control-Request-Method": "GET"},
    )

    assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"


# --------------------------------------------------
# CONTRACT: FIELDS THE FRONTEND READS
# --------------------------------------------------

def test_contract_health():
    data = client.get("/health").json()

    assert data["status"] in ("healthy", "degraded")
    assert isinstance(data["mt5_connected"], bool)
    assert set(data["mt5"]) >= {"poller_running", "connected", "last_error"}
    assert set(data["market_data"]) >= {"status", "max_tick_age_seconds", "last_valid_tick_time", "symbols"}
    assert isinstance(data["issues"], list)
    assert "checked_at" in data
    assert data["security"]["write_protection"] in ("enabled", "disabled")


def test_contract_health_symbol_report(monkeypatch):
    status = {
        "running": True, "connected": True, "last_error": None, "last_connection_attempt": None,
        "symbols": {"USTEC": {"status": "receiving",
                              "last_tick_time": datetime.now(UTC).isoformat()}},
    }
    monkeypatch.setattr(type(main.mt5_market_data_poller), "status", property(lambda self: status))

    report = client.get("/health").json()["market_data"]["symbols"]["USTEC"]

    assert set(report) >= {"status", "last_tick_time", "age_seconds", "poller_status"}
    assert report["status"] == "fresh"


def test_contract_mt5_status(monkeypatch):
    symbol_status = {
        "status": "receiving", "last_tick_at": "2026-03-04T15:00:01+00:00",
        "last_tick_time": "2026-03-04T15:00:00+00:00", "last_bid": 18000.0,
        "last_ask": 18000.5, "last_event_id": 1, "error": None,
    }
    status = {"running": True, "connected": True, "last_error": None,
              "last_connection_attempt": None, "symbols": {"USTEC": symbol_status}}
    monkeypatch.setattr(type(main.mt5_market_data_poller), "status", property(lambda self: status))
    cfd_spec_registry.update(validate_cfd_symbol_info(
        "USTEC", SimpleNamespace(trade_tick_size=0.01, point=0.01, digits=2, trade_mode=4)))

    data = client.get("/mt5/status").json()

    assert set(data) >= {"poller_running", "connected", "last_error", "symbols", "symbol_specs", "checked_at"}
    assert set(data["symbols"]["USTEC"]) >= {"status", "last_tick_time", "last_bid", "last_ask", "error"}
    spec = data["symbol_specs"]["USTEC"]
    assert set(spec) >= {"status", "tick_size", "digits", "trade_mode_name", "reason"}


def test_contract_poller_status_has_frontend_fields():
    from services.mt5_poller import MT5MarketDataPoller

    status = MT5MarketDataPoller().status

    assert set(status) >= {"running", "connected", "last_error", "symbols"}
    for details in status["symbols"].values():
        assert set(details) >= {"status", "last_tick_time", "last_bid", "last_ask", "error"}


def test_contract_alerts():
    client.post("/alerts/test")

    data = client.get("/alerts?limit=5").json()
    alert = data["alerts"][0]

    assert data["status"] == "success"
    assert set(alert) >= {
        "id", "created_at", "symbol", "market_type", "strategy", "direction",
        "score", "setup_quality", "status", "message", "acknowledged_at", "payload",
    }


def test_contract_tpo_unavailable_shape():
    data = client.get("/market-profile/tpo/US30?session_date=2026-03-04").json()

    assert set(data) >= {
        "label", "status", "broker_symbol", "canonical_symbol", "analytical_session",
        "broker_trading_availability", "instrument_spec", "notes", "profile",
    }
    assert data["status"] == "unavailable"
    assert "reason" in data


def test_contract_order_flow_summary_cfd():
    data = client.get("/order-flow/summary/US30_CFD?market_type=cfd").json()

    assert set(data) >= {"order_flow_available", "order_flow_note", "summary"}
    assert data["order_flow_available"] is False
