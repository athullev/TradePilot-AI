"""
Stable alert identity and per-episode deduplication.

- processed_trade_count is never used as an identity (it restarts after
  a reset or restart and would silently suppress new alerts).
- With a market bar: one alert per symbol, market type, strategy,
  direction, session date and 1-minute bar.
- Without a bar: the stable source event identity.
"""

import copy
from datetime import datetime, timezone

from services import market_data_store
from services.order_flow_processing import process_trade_events
from services.strategy_integration import StrategyIntegration
from test_strategy_alert_persistence import build_eligible_analysis


def alert_count():
    with market_data_store.get_connection() as connection:
        return connection.execute("SELECT COUNT(*) FROM strategy_alerts").fetchone()[0]


def with_bar(analysis, bar_start, session_date="2026-12-21", event_id=None):
    analysis = copy.deepcopy(analysis)
    analysis.pop("timestamp", None)
    analysis["market_bar"] = {"current_bar": {"timestamp": bar_start}}
    analysis["session_reference"]["current_session_date"] = session_date
    if event_id is not None:
        analysis["source_event_id"] = event_id
    return analysis


def created(results):
    return [a for a in results if a.get("status") == "created"]


def evaluate(analysis):
    return StrategyIntegration().evaluate(analysis)["alerts"]


# --------------------------------------------------
# NO processed_trade_count FALLBACK
# --------------------------------------------------

def test_processed_trade_count_is_not_an_identity():
    analysis = build_eligible_analysis()
    analysis.pop("timestamp")
    analysis["processed_trade_count"] = 1

    alerts = evaluate(analysis)

    assert alerts and all(a["status"] == "skipped" for a in alerts)
    assert alert_count() == 0


def test_stable_identity_ignores_trade_count():
    assert StrategyIntegration._stable_event_identity({"processed_trade_count": 7}) is None


def test_restart_does_not_suppress_new_alert():
    # Simulate: alert at trade #1, analyzer reset/restart, new event that is
    # again trade #1. Distinct stored event ids keep both alerts.
    first = build_eligible_analysis()
    first.pop("timestamp")
    first.update(processed_trade_count=1, source_event_id=101)

    second = copy.deepcopy(first)
    second["source_event_id"] = 205

    assert len(created(evaluate(first))) >= 1
    assert len(created(evaluate(second))) >= 1


# --------------------------------------------------
# PER-BAR EPISODE DEDUPLICATION
# --------------------------------------------------

def test_one_alert_per_bar_even_with_new_events():
    base = build_eligible_analysis()

    first = evaluate(with_bar(base, "2026-12-21T15:00:00+00:00", event_id=1))
    second = evaluate(with_bar(base, "2026-12-21T15:00:00+00:00", event_id=2))

    assert created(first)
    assert not created(second)
    assert all(a.get("duplicate") is True for a in second if a.get("status") != "skipped")


def test_new_bar_creates_new_alert():
    base = build_eligible_analysis()

    first = evaluate(with_bar(base, "2026-12-21T15:00:00+00:00", event_id=1))
    second = evaluate(with_bar(base, "2026-12-21T15:01:00+00:00", event_id=2))

    assert created(first)
    assert created(second)


def test_bar_identity_accepts_datetime_bar_start():
    base = build_eligible_analysis()
    bar = datetime(2026, 12, 21, 15, 0, tzinfo=timezone.utc)

    assert created(evaluate(with_bar(base, bar)))
    assert not created(evaluate(with_bar(base, bar.isoformat())))


def test_bar_identity_is_independent_of_trade_count_and_reset():
    base = build_eligible_analysis()
    before_reset = with_bar(base, "2026-12-21T15:02:00+00:00")
    before_reset["processed_trade_count"] = 40
    after_reset = with_bar(base, "2026-12-21T15:03:00+00:00")
    after_reset["processed_trade_count"] = 40

    assert created(evaluate(before_reset))
    assert created(evaluate(after_reset))


def test_alert_payload_records_identity():
    base = build_eligible_analysis()
    evaluate(with_bar(base, "2026-12-21T15:04:00+00:00", event_id=77))

    alert = market_data_store.get_strategy_alerts(limit=1)[0]
    identity = alert["payload"]["alert_identity"]

    assert identity["basis"] == "bar"
    assert identity["episode"] == "session:2026-12-21|bar:2026-12-21T15:04:00+00:00"
    assert identity["source_event_id"] == 77


def test_identity_function_prefers_bar_over_event():
    integration = StrategyIntegration()
    analysis = with_bar(build_eligible_analysis(), "2026-12-21T15:00:00+00:00", event_id=9)

    assert integration._alert_identity(analysis)[0] == "bar"

    analysis.pop("market_bar")
    assert integration._alert_identity(analysis) == ("event", "source_event_id:9")


def test_malformed_bar_falls_back_to_event_identity():
    integration = StrategyIntegration()
    analysis = build_eligible_analysis()
    analysis.pop("timestamp")
    analysis["source_event_id"] = 3

    for bad in [None, "text", {"current_bar": None}, {"current_bar": {"timestamp": ""}}]:
        analysis["market_bar"] = bad
        assert integration._alert_identity(analysis) == ("event", "source_event_id:3")


def test_dry_run_still_persists_nothing():
    analysis = with_bar(build_eligible_analysis(), "2026-12-21T15:00:00+00:00")

    result = StrategyIntegration().evaluate(analysis, persist_alerts=False)

    assert alert_count() == 0
    assert result["alerts_persisted"] is False


# --------------------------------------------------
# LIVE PIPELINE INJECTS THE STORED EVENT ID
# --------------------------------------------------

def test_pipeline_passes_stored_event_id_to_evaluation(monkeypatch):
    from schemas.market_data import MarketEvent
    from services import order_flow_processing

    seen = []

    def capture(analysis):
        seen.append(analysis.get("source_event_id"))
        return {"status": "captured"}

    monkeypatch.setattr(order_flow_processing.strategy_integration, "evaluate", capture)

    events = [
        MarketEvent(
            symbol="NQ", market_type="futures", event_type="trade",
            last_price=21500.0 + i, volume=1, aggressor_side="buy",
            source="test", data_quality="unknown",
            timestamp=datetime(2026, 12, 21, 15, 0, i, tzinfo=timezone.utc),
        )
        for i in range(3)
    ]

    results = process_trade_events(events)

    stored_ids = [r["market_data"]["event_id"] for r in results]
    assert seen == stored_ids
    assert len(set(stored_ids)) == 3
    # The returned analysis itself is not modified.
    assert all("source_event_id" not in r["analysis"] for r in results)
