
import pytest
from fastapi.testclient import TestClient

from main import app
from services.order_flow_manager import order_flow_manager


client = TestClient(app)


def create_trade(price=21500, volume=10, aggressor="buy"):
    return {
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "trade",
        "last_price": price,
        "volume": volume,
        "aggressor_side": aggressor,
        "source": "test",
        "data_quality": "exchange"
    }


@pytest.fixture(autouse=True)
def reset_analyzers():
    order_flow_manager.reset_all()
    yield
    order_flow_manager.reset_all()


def test_batch_analysis_processes_multiple_trades():
    events = [
        create_trade(21500, 10, "buy"),
        create_trade(21501, 15, "buy"),
        create_trade(21500, 8, "sell")
    ]

    response = client.post(
        "/order-flow/analyze/batch",
        json=events
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "success"
    assert data["processed_count"] == 3
    assert len(data["results"]) == 3


def test_batch_analysis_updates_cvd():
    events = [
        create_trade(21500, 10, "buy"),
        create_trade(21501, 15, "buy"),
        create_trade(21500, 8, "sell")
    ]

    response = client.post(
        "/order-flow/analyze/batch",
        json=events
    )

    summary = response.json()["summaries"]["NQ:futures"]

    assert summary["cvd"]["cumulative_delta"] == 17


def test_empty_batch_is_rejected():
    response = client.post(
        "/order-flow/analyze/batch",
        json=[]
    )

    assert response.status_code == 422


def test_quote_event_is_rejected_in_batch():
    event = {
        "symbol": "NQ",
        "market_type": "futures",
        "event_type": "quote",
        "bid": 21500,
        "ask": 21501,
        "source": "test",
        "data_quality": "exchange"
    }

    response = client.post(
        "/order-flow/analyze/batch",
        json=[event]
    )

    assert response.status_code == 422
