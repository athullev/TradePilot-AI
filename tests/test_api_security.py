"""
API security and input-validation tests.

- Optional API-key protection on every state-changing endpoint.
- S3: unsupported symbols cannot allocate order-flow analyzers.
- /strategy/evaluate is a dry run and cannot create persistent alerts.
- Typed request validation for /strategy/* and market events.
"""

import copy
import logging

import pytest
from fastapi.testclient import TestClient

from main import app
from services import market_data_store
from services.order_flow_manager import order_flow_manager
from services.security import API_KEY_ENV_VAR, log_write_protection_status


client = TestClient(app)

TEST_KEY = "unit-test-key-0123456789abcdef"


@pytest.fixture(autouse=True)
def clean_analyzers():
    order_flow_manager.analyzers.clear()
    yield
    order_flow_manager.analyzers.clear()


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setenv(API_KEY_ENV_VAR, TEST_KEY)
    return TEST_KEY


def trade_json(**overrides):
    data = {
        "timestamp": "2026-12-21T14:30:00+00:00",
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "trade",
        "last_price": 21500.0,
        "volume": 5,
        "aggressor_side": "buy",
        "source": "test",
        "data_quality": "exchange",
    }
    data.update(overrides)
    return data


def eligible_analysis():
    return {
        "symbol": "NQ",
        "market_type": "futures",
        "current_price": 21490.0,
        "timestamp": "2026-12-20T10:00:00+00:00",
        "volume_profile": {"poc": 21500.0, "vah": 21510.0, "val": 21490.0},
        "session_reference": {
            "reference_levels": {"poc": 21500.0, "vah": 21510.0, "val": 21490.0}
        },
        "cvd": {"cumulative_delta": 50.0, "processed_trades": 10},
        "footprint": {"total_delta": 30.0, "processed_trades": 10},
        "absorption": {"signals": [{"type": "buying_absorption"}]},
        "tape_speed": {"trades_per_second": 5.0},
        "big_order": {"is_large_order": True, "aggressor_side": "buy"},
        "bar_divergence_result": {
            "status": "divergence_detected",
            "divergence": {"type": "bullish_divergence"},
        },
        "risk_parameters": {
            "side": "long",
            "entry_price": 21490.0,
            "stop_loss": 21480.0,
            "take_profit": 21505.0,
            "risk_percent": 0.5,
            "account_balance": 100000.0,
            "point_value": 1.0,
            "quantity_step": 1.0,
            "min_quantity": 1.0,
        },
    }


def stored_alert_count():
    return len(market_data_store.get_strategy_alerts(limit=1000))


# Every endpoint that changes stored data or in-memory state.
WRITE_ENDPOINTS = [
    ("post", "/market-data/events", lambda: trade_json()),
    ("get", "/market-data/simulate/NQ", None),
    ("post", "/market-data/simulate/NQ/batch?count=2", None),
    ("post", "/order-flow/analyze", lambda: trade_json()),
    ("post", "/order-flow/analyze/batch", lambda: [trade_json()]),
    ("post", "/order-flow/reset/NQ", None),
    ("post", "/alerts/1/acknowledge", None),
    ("post", "/alerts/test", None),
]

WRITE_IDS = [f"{method.upper()} {path}" for method, path, _ in WRITE_ENDPOINTS]

READ_ENDPOINTS = [
    ("get", "/", None),
    ("get", "/health", None),
    ("get", "/mt5/status", None),
    ("get", "/market-data/events", None),
    ("get", "/alerts", None),
    ("get", "/order-flow/summary/NQ", None),
    ("post", "/strategy/evaluate", lambda: {"current_price": 21500.0}),
    ("post", "/strategy/score", lambda: {"status": "insufficient_data"}),
]


def call(method, path, make_body, headers=None):
    kwargs = {"headers": headers or {}}
    if make_body is not None:
        kwargs["json"] = make_body()
    return getattr(client, method)(path, **kwargs)


# --------------------------------------------------
# API-KEY PROTECTION
# --------------------------------------------------

@pytest.mark.parametrize("method, path, body", WRITE_ENDPOINTS, ids=WRITE_IDS)
def test_write_endpoints_are_open_when_no_key_is_configured(method, path, body):
    response = call(method, path, body)
    assert response.status_code != 401


@pytest.mark.parametrize("method, path, body", WRITE_ENDPOINTS, ids=WRITE_IDS)
def test_write_endpoints_reject_missing_key(api_key, method, path, body):
    response = call(method, path, body)

    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "ApiKey"
    assert TEST_KEY not in response.text


@pytest.mark.parametrize("method, path, body", WRITE_ENDPOINTS, ids=WRITE_IDS)
def test_write_endpoints_reject_wrong_key(api_key, method, path, body):
    response = call(method, path, body, headers={"X-API-Key": "wrong-key"})

    assert response.status_code == 401
    assert TEST_KEY not in response.text


@pytest.mark.parametrize("method, path, body", WRITE_ENDPOINTS, ids=WRITE_IDS)
def test_write_endpoints_accept_correct_key(api_key, method, path, body):
    response = call(method, path, body, headers={"X-API-Key": TEST_KEY})

    # 404 is expected for acknowledging an alert that does not exist.
    assert response.status_code in (200, 404)


def test_rejected_write_has_no_side_effects(api_key):
    before = stored_alert_count()

    assert client.post("/alerts/test").status_code == 401
    assert stored_alert_count() == before

    assert client.post(
        "/order-flow/analyze", json=trade_json()
    ).status_code == 401
    assert order_flow_manager.analyzers == {}


@pytest.mark.parametrize(
    "method, path, body",
    READ_ENDPOINTS,
    ids=[f"{m.upper()} {p}" for m, p, _ in READ_ENDPOINTS],
)
def test_read_endpoints_do_not_require_key(api_key, method, path, body):
    response = call(method, path, body)
    assert response.status_code == 200


def test_health_reports_write_protection_state(monkeypatch):
    assert client.get("/health").json()["security"] == {
        "write_protection": "disabled"
    }

    monkeypatch.setenv(API_KEY_ENV_VAR, TEST_KEY)

    data = client.get("/health").json()
    assert data["security"] == {"write_protection": "enabled"}
    assert TEST_KEY not in client.get("/health").text


def test_key_is_never_logged(api_key, caplog):
    with caplog.at_level(logging.DEBUG):
        log_write_protection_status()

    assert "enabled" in caplog.text
    assert TEST_KEY not in caplog.text


def test_missing_key_logs_warning(caplog):
    with caplog.at_level(logging.WARNING):
        log_write_protection_status()

    assert "NOT protected" in caplog.text


def test_whitespace_only_key_counts_as_not_configured(monkeypatch):
    monkeypatch.setenv(API_KEY_ENV_VAR, "   ")
    assert client.post("/alerts/test").status_code == 200


# --------------------------------------------------
# S3: UNSUPPORTED SYMBOLS
# --------------------------------------------------

@pytest.mark.parametrize(
    "path",
    [
        "/order-flow/summary/FAKE",
        "/order-flow/summary/BTCUSD?market_type=crypto",
        "/order-flow/summary/NQ?market_type=cfd",
        "/order-flow/summary/NASDAQ_CFD?market_type=futures",
    ],
)
def test_unsupported_summary_is_rejected_without_allocation(path):
    response = client.get(path)

    assert response.status_code == 422
    assert "Unsupported instrument" in response.json()["detail"]
    assert order_flow_manager.analyzers == {}


def test_many_random_symbols_do_not_grow_analyzers():
    for index in range(200):
        assert client.get(f"/order-flow/summary/RANDOM{index}").status_code == 422

    assert order_flow_manager.analyzers == {}


def test_unsupported_reset_is_rejected():
    response = client.post("/order-flow/reset/FAKE")

    assert response.status_code == 422
    assert order_flow_manager.analyzers == {}


def test_manager_refuses_unsupported_instruments():
    with pytest.raises(ValueError, match="Unsupported instrument"):
        order_flow_manager.get_analyzer("EVIL", "futures")

    assert order_flow_manager.analyzers == {}


@pytest.mark.parametrize(
    "path, symbol, market_type",
    [
        ("/order-flow/summary/nq", "NQ", "futures"),
        ("/order-flow/summary/YM?market_type=FUTURES", "YM", "futures"),
        ("/order-flow/summary/NASDAQ_CFD?market_type=cfd", "NASDAQ_CFD", "cfd"),
        ("/order-flow/summary/US30_CFD?market_type=cfd", "US30_CFD", "cfd"),
    ],
)
def test_supported_instruments_are_accepted(path, symbol, market_type):
    response = client.get(path)

    assert response.status_code == 200
    data = response.json()
    assert data["symbol"] == symbol
    assert data["market_type"] == market_type


def test_cfd_summary_reports_order_flow_unavailable():
    data = client.get(
        "/order-flow/summary/NASDAQ_CFD?market_type=cfd"
    ).json()

    assert data["order_flow_available"] is False
    assert "quotes" in data["order_flow_note"]
    # Phase 3: no analyzer (and so no zero-filled CVD) exists for CFDs.
    assert data["summary"] is None

    from services.order_flow_manager import order_flow_manager
    assert ("NASDAQ_CFD", "cfd") not in order_flow_manager.analyzers


def test_futures_summary_reports_availability_after_trades():
    before = client.get("/order-flow/summary/NQ").json()
    assert before["order_flow_available"] is False

    client.post("/order-flow/analyze", json=trade_json())

    after = client.get("/order-flow/summary/NQ").json()
    assert after["order_flow_available"] is True
    assert after["order_flow_note"] is None


# --------------------------------------------------
# /strategy/evaluate IS A DRY RUN
# --------------------------------------------------

def test_strategy_evaluate_never_persists_alerts():
    before = stored_alert_count()

    response = client.post("/strategy/evaluate", json=eligible_analysis())

    assert response.status_code == 200
    data = response.json()
    assert data["alerts_persisted"] is False
    assert data["signal_score"]["eligible"] is True
    assert data["alerts"], "an eligible setup should produce preview alerts"
    assert all(alert["status"] == "preview" for alert in data["alerts"])
    assert stored_alert_count() == before


def test_strategy_evaluate_with_event_ids_still_persists_nothing():
    for event_id in range(5):
        payload = eligible_analysis()
        payload["event_id"] = event_id
        client.post("/strategy/evaluate", json=payload)

    assert stored_alert_count() == 0


def test_live_pipeline_still_persists_alerts():
    """The internal default (persist_alerts=True) is unchanged."""
    from services.strategy_integration import StrategyIntegration

    result = StrategyIntegration().evaluate(eligible_analysis())

    assert result["alerts_persisted"] is True
    assert all(alert["status"] == "created" for alert in result["alerts"])
    assert stored_alert_count() == len(result["alerts"])


# --------------------------------------------------
# REQUEST VALIDATION
# --------------------------------------------------

def invalid_payload(mutator):
    payload = copy.deepcopy(eligible_analysis())
    mutator(payload)
    return payload


@pytest.mark.parametrize(
    "mutator",
    [
        pytest.param(lambda p: p.update(current_price="abc"), id="price-text"),
        pytest.param(lambda p: p.update(current_price=-5), id="price-negative"),
        pytest.param(lambda p: p.update(volume_profile=[1, 2]), id="profile-list"),
        pytest.param(lambda p: p.update(cvd="bullish"), id="cvd-text"),
        pytest.param(lambda p: p.update(symbol="DOGE"), id="unknown-symbol"),
        pytest.param(
            lambda p: p["risk_parameters"].update(side="sideways"),
            id="risk-side",
        ),
        pytest.param(
            lambda p: p["risk_parameters"].update(entry_price=0),
            id="risk-entry-zero",
        ),
        pytest.param(
            lambda p: p["risk_parameters"].update(risk_percent=150),
            id="risk-percent-over-100",
        ),
        pytest.param(
            lambda p: p["risk_parameters"].update(leverage=500),
            id="risk-unknown-field",
        ),
        pytest.param(
            lambda p: p["risk_parameters"].pop("stop_loss"),
            id="risk-missing-stop",
        ),
    ],
)
def test_strategy_evaluate_rejects_invalid_payloads(mutator):
    response = client.post(
        "/strategy/evaluate", json=invalid_payload(mutator)
    )

    assert response.status_code == 422


def test_strategy_evaluate_rejects_non_object_body():
    assert client.post("/strategy/evaluate", json=[1, 2]).status_code == 422


@pytest.mark.parametrize("literal", ["Infinity", "-Infinity", "NaN"])
def test_strategy_evaluate_rejects_non_finite_numbers(literal):
    response = client.post(
        "/strategy/evaluate",
        content=f'{{"current_price": {literal}}}',
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422


def test_strategy_evaluate_accepts_analyzer_extra_fields():
    payload = eligible_analysis()
    payload["market_regime"] = {"regime": "balance"}
    payload["processed_trade_count"] = 10

    assert client.post("/strategy/evaluate", json=payload).status_code == 200


def test_strategy_score_requires_status():
    assert client.post("/strategy/score", json={}).status_code == 422


def test_strategy_score_accepts_evaluation_result():
    evaluation = client.post(
        "/strategy/evaluate", json=eligible_analysis()
    ).json()

    response = client.post("/strategy/score", json=evaluation)

    assert response.status_code == 200
    assert "not win probability" in " ".join(response.json()["data_notes"])


@pytest.mark.parametrize("field", ["last_price", "volume"])
@pytest.mark.parametrize("literal", ["Infinity", "NaN"])
def test_market_events_reject_non_finite_numbers(field, literal):
    body = trade_json()
    body[field] = "__VALUE__"
    raw = __import__("json").dumps(body).replace('"__VALUE__"', literal)

    response = client.post(
        "/market-data/events",
        content=raw,
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 422
