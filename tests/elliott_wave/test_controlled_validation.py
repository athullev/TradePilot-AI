"""
Phase 8 tooling: the controlled validation refuses unsafe conditions before any market-data
request, and never reports a closed market as a live-candle pass. Stub port only (no terminal).
"""
import pytest

from services.elliott_wave import controlled_validation as cv
from services.elliott_wave.mt5_port import RatesResult
from services.elliott_wave.records import Bar


class StubPort:
    def __init__(self, trade_allowed=False, visible=True, advancing=True, start=1_800_000_000):
        self.trade_allowed, self.visible, self.advancing = trade_allowed, visible, advancing
        self.t, self.requests = start, []

    def status(self):
        return {"state": "CONNECTED", "build": 1, "trade_allowed": self.trade_allowed, "tradeapi_disabled": True}

    def symbol_visible(self, s):
        return self.visible

    def quote(self, s):
        self.requests.append(("quote", s))
        return {"available": True, "server_time": self.t}

    def rates(self, s, tf, n, server_now=None):
        self.requests.append(("rates", s, tf))
        sec = 60
        last_open = (int(server_now) // sec) * sec - sec
        bars = [Bar(index=i, time=last_open - (n - 1 - i) * sec, open=1, high=1.1, low=0.9, close=1, tick_volume=1,
                    spread_points=1, real_volume=None, available_at=last_open - (n - 1 - i) * sec + sec, final=True)
                for i in range(n)]
        from services.elliott_wave.broker_time import BrokerClock
        return RatesResult(s, tf, bars, None, n, n, "UTC", server_now=server_now, last_server_open=last_open,
                           broker_clock=BrokerClock("UTC", 0.0))


@pytest.fixture(autouse=True)
def utc_clock(monkeypatch):
    monkeypatch.delenv("TRADEPILOT_MT5_SERVER_TZ", raising=False)
    monkeypatch.setenv("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS", "0")


@pytest.mark.parametrize("kw,args,why", [
    ({}, dict(confirmed=False), "confirmation"),
    ({"trade_allowed": True}, {}, "Algo Trading"),
    ({"trade_allowed": None}, {}, "Algo Trading"),
    ({}, dict(symbols=[f"S{i}" for i in range(11)]), "symbols"),
    ({}, dict(timeframes=["H1"]), "timeframes"),
    ({}, dict(minutes=120), "Duration"),
    ({}, dict(interval=5), "interval"),
])
def test_gates_refuse_before_any_market_data_request(kw, args, why):
    port = StubPort(**kw)
    a = dict(symbols=["EURUSD"], timeframes=["M1"], minutes=10, interval=30, confirmed=True)
    a.update(args)
    with pytest.raises(cv.Refused, match=why):
        cv.check_gates(port, **a)
    assert port.requests == []


def test_unknown_broker_clock_is_refused(monkeypatch):
    monkeypatch.delenv("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS")
    with pytest.raises(cv.Refused, match="Broker clock"):
        cv.check_gates(StubPort(), ["EURUSD"], ["M1"], 10, 30, True)


def _run(port, minutes=4, interval=30):
    clock = {"now": port.t + 5.0}

    def sleep(s):
        clock["now"] += s
        if port.advancing:
            port.t += s
    return cv.observe(port, ["EURUSD"], ["M1"], minutes, interval, sleep=sleep, now=lambda: clock["now"])


def test_closed_market_is_never_a_live_pass():
    out = _run(StubPort(advancing=False))
    assert out["streams"]["EURUSD M1"]["verdict"] == "NOT_A_LIVE_TEST"


def test_advancing_candles_on_time_are_verified():
    out = _run(StubPort(advancing=True))
    st = out["streams"]["EURUSD M1"]
    assert st["verdict"] == "LIVE_CANDLE_VERIFIED" and len(st["advances"]) >= 2


def test_hidden_symbols_get_no_history_request():
    port = StubPort(visible=False)
    out = _run(port, minutes=1)
    assert out["skipped"] and not [r for r in port.requests if r[0] == "rates"]
