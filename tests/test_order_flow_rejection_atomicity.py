"""
B1 regression tests: a trade rejected by OrderFlowAnalyzer must not leave
any engine partially updated.

Before the fix, CVD, footprint, absorption, tape speed and big-order engines
were updated before the bar builder or session manager rejected an
out-of-order trade.
"""

from collections import deque
from datetime import datetime, timedelta, timezone

import pytest

from schemas.market_data import MarketEvent
from services.order_flow_analyzer import OrderFlowAnalyzer


BASE_TIME = datetime(2026, 12, 21, 14, 30, tzinfo=timezone.utc)


def trade(seconds=0, price=21500.0, volume=5.0, aggressor="buy", timestamp=None):
    return MarketEvent(
        timestamp=timestamp or BASE_TIME + timedelta(seconds=seconds),
        symbol="NQ",
        market_type="futures",
        event_type="trade",
        last_price=price,
        volume=volume,
        aggressor_side=aggressor,
        source="test",
        data_quality="exchange",
    )


def unchecked_trade(**overrides):
    """Build a trade without Pydantic validation (for invalid values)."""
    values = trade().model_dump()
    values.update(overrides)
    return MarketEvent.model_construct(**values)


def state_of(value):
    """Convert an analyzer (and every engine inside it) to plain data."""
    if isinstance(value, dict):
        return {repr(key): state_of(item) for key, item in value.items()}

    if isinstance(value, (list, tuple, deque)):
        return [state_of(item) for item in value]

    if isinstance(value, set):
        return sorted(repr(item) for item in value)

    if hasattr(value, "__dict__"):
        return {
            "__type__": type(value).__name__,
            **{key: state_of(item) for key, item in vars(value).items()},
        }

    return value


def build_warm_analyzer():
    """An analyzer that has processed trades across two one-minute bars."""
    analyzer = OrderFlowAnalyzer()

    for index in range(6):
        analyzer.process_trade(
            trade(
                seconds=index * 15,
                price=21500.0 + index,
                volume=5.0 + index,
                aggressor="buy" if index % 2 == 0 else "sell",
            )
        )

    return analyzer


REJECTED_TRADES = [
    pytest.param(
        lambda: trade(seconds=-120),
        "Out-of-order trade",
        id="earlier-bar-same-session",
    ),
    pytest.param(
        lambda: trade(timestamp=BASE_TIME - timedelta(days=1)),
        "Out-of-order",
        id="previous-session-day",
    ),
    pytest.param(
        lambda: unchecked_trade(volume=float("inf")),
        "finite",
        id="infinite-volume",
    ),
    pytest.param(
        lambda: unchecked_trade(last_price=float("inf")),
        "price",
        id="infinite-price",
    ),
    pytest.param(
        lambda: unchecked_trade(volume=float("nan")),
        "finite",
        id="nan-volume",
    ),
    pytest.param(
        lambda: unchecked_trade(timestamp=datetime(2026, 12, 21, 14, 40)),
        "timezone",
        id="naive-timestamp",
    ),
    pytest.param(
        lambda: unchecked_trade(aggressor_side="maybe"),
        "aggressor",
        id="unsupported-aggressor",
    ),
    pytest.param(
        lambda: unchecked_trade(volume=-1.0),
        "negative",
        id="negative-volume",
    ),
    pytest.param(
        lambda: unchecked_trade(volume=None),
        "unavailable",
        id="missing-volume",
    ),
    pytest.param(
        lambda: unchecked_trade(event_type="quote"),
        "trade events",
        id="quote-event",
    ),
]


@pytest.mark.parametrize("make_event, message", REJECTED_TRADES)
def test_rejected_trade_leaves_analyzer_state_unchanged(make_event, message):
    analyzer = build_warm_analyzer()
    before = state_of(analyzer)

    with pytest.raises(ValueError, match=message):
        analyzer.process_trade(make_event())

    assert state_of(analyzer) == before


@pytest.mark.parametrize("make_event, message", REJECTED_TRADES)
def test_validate_trade_does_not_change_state(make_event, message):
    analyzer = build_warm_analyzer()
    before = state_of(analyzer)

    with pytest.raises(ValueError, match=message):
        analyzer.validate_trade(make_event())

    assert state_of(analyzer) == before


def test_rejected_trade_does_not_affect_later_results():
    """An analyzer that saw rejected trades ends identical to a clean one."""
    clean = build_warm_analyzer()
    exposed = build_warm_analyzer()

    for make_event, _message in (param.values for param in REJECTED_TRADES):
        with pytest.raises(ValueError):
            exposed.process_trade(make_event())

    next_trade = trade(seconds=200, price=21510.0, volume=12.0, aggressor="sell")

    clean_result = clean.process_trade(next_trade)
    exposed_result = exposed.process_trade(next_trade)

    assert exposed_result == clean_result
    assert state_of(exposed) == state_of(clean)


def test_valid_trade_in_same_bar_with_earlier_timestamp_is_still_accepted():
    """Existing behaviour: only trades in an earlier bar are rejected."""
    analyzer = OrderFlowAnalyzer()
    analyzer.process_trade(trade(seconds=40))

    result = analyzer.process_trade(trade(seconds=10))

    assert result["processed_trade_count"] == 2


def test_validate_trade_accepts_valid_trade_without_changing_state():
    analyzer = build_warm_analyzer()
    before = state_of(analyzer)

    analyzer.validate_trade(trade(seconds=300))

    assert state_of(analyzer) == before
