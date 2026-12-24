"""
B3 regression tests: /order-flow/analyze/batch (and the single-event
endpoint) are all-or-nothing.

A failed request must leave no stored market events and no analyzer
changes, wherever in the batch the failure happens.
"""

import sqlite3
from collections import deque
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from main import app
from services import market_data_pipeline as pipeline_module
from services.market_data_store import get_connection
from services.order_flow_analyzer import OrderFlowAnalyzer
from services.order_flow_manager import order_flow_manager


client = TestClient(app)
crash_client = TestClient(app, raise_server_exceptions=False)

BASE_TIME = datetime(2026, 12, 21, 14, 30, tzinfo=timezone.utc)
BATCH_SIZE = 5
POSITIONS = {"beginning": 0, "middle": 2, "end": 4}


@pytest.fixture(autouse=True)
def clean_analyzers():
    order_flow_manager.analyzers.clear()
    yield
    order_flow_manager.analyzers.clear()


def trade_json(seconds, price=21500.0, volume=5, aggressor="buy", **overrides):
    data = {
        "timestamp": (BASE_TIME + timedelta(seconds=seconds)).isoformat(),
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "trade",
        "last_price": price,
        "volume": volume,
        "aggressor_side": aggressor,
        "source": "test",
        "data_quality": "exchange",
    }
    data.update(overrides)
    return data


def valid_batch(start_seconds=600):
    return [
        trade_json(
            start_seconds + index * 20,
            price=21500.0 + index,
            volume=5 + index,
            aggressor="buy" if index % 2 == 0 else "sell",
        )
        for index in range(BATCH_SIZE)
    ]


def state_of(value):
    if isinstance(value, dict):
        return {repr(key): state_of(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, deque)):
        return [state_of(item) for item in value]
    if hasattr(value, "__dict__"):
        return {key: state_of(item) for key, item in vars(value).items()}
    return value


def manager_state():
    return state_of(order_flow_manager.analyzers)


def stored_event_count():
    with get_connection() as connection:
        return connection.execute(
            "SELECT COUNT(*) FROM market_events"
        ).fetchone()[0]


def warm_up():
    """Store and analyse one trade so the analyzer has existing state."""
    response = client.post(
        "/order-flow/analyze", json=trade_json(300, price=21490.0)
    )
    assert response.status_code == 200


def assert_nothing_changed(before_state, before_count):
    assert stored_event_count() == before_count
    assert manager_state() == before_state


# --------------------------------------------------
# SUCCESS PATH IS UNCHANGED
# --------------------------------------------------

def test_successful_batch_stores_and_analyses_every_event():
    response = client.post("/order-flow/analyze/batch", json=valid_batch())

    assert response.status_code == 200
    data = response.json()
    assert data["processed_count"] == BATCH_SIZE
    assert stored_event_count() == BATCH_SIZE

    event_ids = [r["market_data"]["event_id"] for r in data["results"]]
    assert event_ids == sorted(event_ids)

    # Each result keeps the analysis as it was after its own event.
    counts = [r["analysis"]["processed_trade_count"] for r in data["results"]]
    assert counts == [1, 2, 3, 4, 5]

    # buy 5, sell 6, buy 7, sell 8, buy 9  ->  +7
    assert data["summaries"]["NQ:futures"]["cvd"]["cumulative_delta"] == 7


def test_batch_results_match_one_by_one_processing():
    batch_response = client.post(
        "/order-flow/analyze/batch", json=valid_batch()
    ).json()

    order_flow_manager.analyzers.clear()

    single_results = [
        client.post("/order-flow/analyze", json=event).json()
        for event in valid_batch()
    ]

    for batch_result, single_result in zip(
        batch_response["results"], single_results
    ):
        assert batch_result["analysis"] == single_result["analysis"]
        assert (
            batch_result["strategy_evaluation"]
            == single_result["strategy_evaluation"]
        )


# --------------------------------------------------
# PIPELINE REJECTION AT BEGINNING / MIDDLE / END
# --------------------------------------------------

@pytest.mark.parametrize("position", POSITIONS)
def test_pipeline_rejection_leaves_nothing_behind(position):
    warm_up()
    before_state, before_count = manager_state(), stored_event_count()

    index = POSITIONS[position]
    batch = valid_batch()
    # A futures symbol with the CFD market type breaks a market rule.
    batch[index]["market_type"] = "cfd"

    response = client.post("/order-flow/analyze/batch", json=batch)

    assert response.status_code == 422
    assert f"index {index}" in response.json()["detail"]
    assert_nothing_changed(before_state, before_count)


# --------------------------------------------------
# ANALYZER REJECTION AT BEGINNING / MIDDLE / END
# --------------------------------------------------

@pytest.mark.parametrize("position", POSITIONS)
def test_out_of_order_rejection_leaves_nothing_behind(position):
    warm_up()  # analyzer's current bar starts at BASE_TIME + 300s
    before_state, before_count = manager_state(), stored_event_count()

    index = POSITIONS[position]
    batch = valid_batch()
    # Two minutes before the warm-up trade: an earlier bar.
    batch[index]["timestamp"] = (
        BASE_TIME + timedelta(seconds=120)
    ).isoformat()

    response = client.post("/order-flow/analyze/batch", json=batch)

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert f"index {index}" in detail
    assert "Out-of-order" in detail
    assert_nothing_changed(before_state, before_count)


def test_failed_batch_does_not_create_new_analyzers():
    batch = valid_batch()
    batch[-1]["market_type"] = "cfd"

    response = client.post("/order-flow/analyze/batch", json=batch)

    assert response.status_code == 422
    assert order_flow_manager.analyzers == {}
    assert stored_event_count() == 0


# --------------------------------------------------
# STORAGE FAILURE
# --------------------------------------------------

def test_storage_failure_rolls_back_analysis(monkeypatch):
    warm_up()
    before_state, before_count = manager_state(), stored_event_count()

    def failing_save(events):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(pipeline_module, "save_market_events", failing_save)

    response = client.post("/order-flow/analyze/batch", json=valid_batch())

    assert response.status_code == 503
    assert "No events were stored" in response.json()["detail"]
    assert_nothing_changed(before_state, before_count)


def test_partial_insert_failure_stores_nothing(monkeypatch):
    """A real insert fails part-way through the transaction."""
    warm_up()
    before_state, before_count = manager_state(), stored_event_count()

    from services import market_data_store

    original_row = market_data_store._market_event_row
    calls = {"count": 0}

    def row_failing_on_third(event):
        calls["count"] += 1
        if calls["count"] == 3:
            raise sqlite3.IntegrityError("simulated insert failure")
        return original_row(event)

    monkeypatch.setattr(
        market_data_store, "_market_event_row", row_failing_on_third
    )

    response = client.post("/order-flow/analyze/batch", json=valid_batch())

    assert response.status_code == 503
    assert_nothing_changed(before_state, before_count)


# --------------------------------------------------
# UNEXPECTED ANALYSIS CRASH AT BEGINNING / MIDDLE / END
# --------------------------------------------------

@pytest.mark.parametrize("position", POSITIONS)
def test_unexpected_analysis_crash_rolls_back(monkeypatch, position):
    warm_up()
    before_state, before_count = manager_state(), stored_event_count()

    crash_on_call = POSITIONS[position] + 1
    original = OrderFlowAnalyzer.process_trade
    calls = {"count": 0}

    def crashing_process_trade(self, event):
        calls["count"] += 1
        if calls["count"] == crash_on_call:
            raise RuntimeError("simulated engine crash")
        return original(self, event)

    monkeypatch.setattr(
        OrderFlowAnalyzer, "process_trade", crashing_process_trade
    )

    response = crash_client.post(
        "/order-flow/analyze/batch", json=valid_batch()
    )

    assert response.status_code == 500
    assert_nothing_changed(before_state, before_count)


# --------------------------------------------------
# SINGLE-EVENT ENDPOINT
# --------------------------------------------------

def test_single_rejected_event_is_not_stored():
    warm_up()
    before_state, before_count = manager_state(), stored_event_count()

    response = client.post(
        "/order-flow/analyze", json=trade_json(60)  # earlier bar
    )

    assert response.status_code == 422
    assert "Out-of-order" in response.json()["detail"]
    assert_nothing_changed(before_state, before_count)
