"""
Order-flow analyzers use their own futures contract specification, and
CFD order flow stays unavailable (MT5 supplies CFD quotes only).
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from schemas.market_data import MarketEvent
from services import market_data_store
from services.order_flow_manager import (
    CFD_ORDER_FLOW_UNAVAILABLE,
    OrderFlowManager,
    OrderFlowUnavailableError,
    order_flow_manager,
)

client = TestClient(app)


@pytest.fixture(autouse=True)
def clean_manager():
    order_flow_manager.analyzers.clear()
    yield
    order_flow_manager.analyzers.clear()


def stored_event_count():
    with market_data_store.get_connection() as connection:
        return connection.execute("SELECT COUNT(*) FROM market_events").fetchone()[0]


def trade(symbol="NQ", market_type="futures", price=21500.0, **extra):
    payload = {
        "symbol": symbol,
        "market_type": market_type,
        "event_type": "trade",
        "last_price": price,
        "volume": 3,
        "aggressor_side": "buy",
        "source": "test",
        "data_quality": "unknown",
        "timestamp": "2026-03-04T15:00:00+00:00",
    }
    payload.update(extra)
    return payload


# --------------------------------------------------
# FUTURES ANALYZERS USE FUTURES SPECS
# --------------------------------------------------

@pytest.mark.parametrize("symbol, tick, buffer", [("NQ", 0.25, 10.0), ("YM", 1.0, 30.0)])
def test_futures_analyzer_built_from_contract_spec(symbol, tick, buffer):
    analyzer = OrderFlowManager().get_analyzer(symbol, "futures")

    assert analyzer.volume_profile.tick_size == tick
    assert analyzer.footprint_engine.tick_size == tick
    assert analyzer.session_value_area_manager.tick_size == tick
    assert analyzer.session_value_area_manager.session_rule == "cme_equity_index"
    assert analyzer.regime_classifier.transition_buffer == buffer


def test_nq_profile_uses_quarter_point_ticks():
    manager = OrderFlowManager()
    event = MarketEvent(
        symbol="NQ", market_type="futures", event_type="trade",
        last_price=21500.25, volume=2, aggressor_side="buy",
        source="test", data_quality="unknown",
        timestamp=datetime(2026, 3, 4, 15, tzinfo=timezone.utc),
    )

    analysis = manager.process_trade(event)

    assert analysis["volume_profile"]["poc"] == 21500.25


def test_futures_session_rolls_on_cme_day_through_api():
    client.post("/order-flow/analyze", json=trade(timestamp="2026-03-02T15:00:00+00:00"))
    # 23:30 UTC Monday = 18:30 EST -> Tuesday's CME trading day.
    client.post("/order-flow/analyze", json=trade(timestamp="2026-03-02T23:30:00+00:00"))

    session = client.get("/order-flow/summary/NQ").json()["summary"]["session_reference"]

    assert session["current_session_date"] == "2026-03-03"
    assert session["reference_session_date"] == "2026-03-02"
    assert session["session_rule"] == "cme_equity_index"


# --------------------------------------------------
# CFD ORDER FLOW STAYS UNAVAILABLE
# --------------------------------------------------

@pytest.mark.parametrize("symbol", ["NASDAQ_CFD", "US30_CFD"])
def test_manager_refuses_cfd_analyzer(symbol):
    manager = OrderFlowManager()

    with pytest.raises(OrderFlowUnavailableError):
        manager.get_analyzer(symbol, "cfd")

    assert manager.analyzers == {}


def test_cfd_trade_is_rejected_and_not_stored():
    before = stored_event_count()

    response = client.post(
        "/order-flow/analyze", json=trade("NASDAQ_CFD", "cfd", 18000.0)
    )

    assert response.status_code == 422
    assert "unavailable for CFD" in response.json()["detail"]
    assert stored_event_count() == before
    assert order_flow_manager.analyzers == {}


def test_cfd_trade_in_batch_rejects_whole_batch():
    before = stored_event_count()

    response = client.post(
        "/order-flow/analyze/batch",
        json=[trade(), trade("US30_CFD", "cfd", 44000.0)],
    )

    assert response.status_code == 422
    assert "index 1" in response.json()["detail"]
    assert stored_event_count() == before
    assert order_flow_manager.analyzers == {}


def test_invalid_symbol_market_type_pair_keeps_specific_message():
    response = client.post("/order-flow/analyze", json=trade("NQ", "cfd"))

    assert response.status_code == 422
    assert CFD_ORDER_FLOW_UNAVAILABLE not in response.json()["detail"]


@pytest.mark.parametrize("symbol", ["NASDAQ_CFD", "US30_CFD"])
def test_cfd_summary_and_reset_do_not_create_analyzers(symbol):
    summary = client.get(f"/order-flow/summary/{symbol}?market_type=cfd").json()
    reset = client.post(f"/order-flow/reset/{symbol}?market_type=cfd")

    assert summary["order_flow_available"] is False
    assert summary["summary"] is None
    assert reset.status_code == 200
    assert order_flow_manager.analyzers == {}


def test_cfd_summary_never_reports_volume_or_cvd():
    data = client.get("/order-flow/summary/NASDAQ_CFD?market_type=cfd").json()
    text = str(data).lower()

    assert "cumulative_delta" not in text
    assert "total_volume" not in text
