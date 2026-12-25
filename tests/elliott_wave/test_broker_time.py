"""
Phase 3: broker time, candle completion and freshness. SYNTHETIC rows on an explicit server clock.
"""
from datetime import datetime, timezone

import numpy as np
import pytest

from services.elliott_wave.broker_time import BrokerClock, bar_complete, classify_freshness, clock_from_env
from services.elliott_wave.mt5_port import ReadOnlyMT5Port, quality_report

DT = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"), ("close", "<f8"),
               ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])


def wall(y, mo, d, h=0, mi=0):
    """Server wall-clock time expressed the way MT5 does (epoch seconds of the naive wall clock)."""
    return int(datetime(y, mo, d, h, mi, tzinfo=timezone.utc).timestamp())


class Gw:
    offset_hours = None
    client = None

    def __init__(self, times):
        self.rows = np.array([(t, 1.0, 1.1, 0.9, 1.05, 10, 1, 0) for t in times], dtype=DT)

    def call(self, name, *args):
        if name == "copy_rates_from_pos":
            return self.rows
        if name == "last_error":
            return (1, "ok")
        raise AssertionError(name)


def port(times, clock):
    return ReadOnlyMT5Port(Gw(times), allow_symbol_select=False, broker_clock=clock)


# ---------------------------------------------------------------- conversions

def test_utc_positive_and_negative_fixed_offsets():
    t = wall(2026, 6, 1, 12)
    assert BrokerClock("UTC", 0.0).to_utc(t) == t
    assert BrokerClock("FIXED_OFFSET", 2.0).to_utc(t) == t - 7200
    assert BrokerClock("FIXED_OFFSET", 3.0).to_utc(t) == t - 10800
    assert BrokerClock("FIXED_OFFSET", -5.0).to_utc(t) == t + 18000
    assert BrokerClock().to_utc(t) is None and BrokerClock().basis == "BROKER_SERVER_CLOCK"


def test_iana_daylight_saving_offsets_and_transitions():
    athens = BrokerClock("IANA", tz_name="Europe/Athens")
    assert athens.offset_at(wall(2026, 1, 15, 12)) == 2.0            # EET
    assert athens.offset_at(wall(2026, 7, 15, 12)) == 3.0            # EEST
    # Spring forward 2026-03-29 03:00 -> 04:00 local: 03:30 does not exist.
    assert athens.convert(wall(2026, 3, 29, 3, 30))[1] == {"nonexistent": True}
    # Fall back 2026-10-25 04:00 -> 03:00 local: 03:30 happens twice.
    assert athens.convert(wall(2026, 10, 25, 3, 30))[1] == {"ambiguous": True}
    ny = BrokerClock("IANA", tz_name="America/New_York")
    assert ny.offset_at(wall(2026, 1, 15, 12)) == -5.0 and ny.offset_at(wall(2026, 7, 15, 12)) == -4.0


def test_clock_configuration_never_assumes_utc(monkeypatch):
    for k in ("TRADEPILOT_MT5_SERVER_TZ", "TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS"):
        monkeypatch.delenv(k, raising=False)
    assert clock_from_env().mode == "UNKNOWN"
    monkeypatch.setenv("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS", "banana")
    assert clock_from_env().mode == "UNKNOWN"
    monkeypatch.setenv("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS", "2")
    assert clock_from_env().describe()["offset_hours"] == 2.0
    monkeypatch.setenv("TRADEPILOT_MT5_SERVER_TZ", "Not/AZone")
    assert clock_from_env().mode == "UNKNOWN"                         # invalid TZ is not silently replaced
    monkeypatch.setenv("TRADEPILOT_MT5_SERVER_TZ", "Europe/Athens")
    assert clock_from_env().mode == "IANA"                             # TZ wins over a fixed offset
    monkeypatch.delenv("TRADEPILOT_MT5_SERVER_TZ")
    monkeypatch.delenv("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS")
    assert clock_from_env(gateway_offset=3.0).mode == "FIXED_OFFSET"


# ---------------------------------------------------------------- bars

def test_bar_spanning_dst_change_gets_true_utc_close():
    athens = BrokerClock("IANA", tz_name="Europe/Athens")
    days = [wall(2026, 3, d) for d in range(20, 31)]
    r = port(days, athens).rates("X", "D1", 11, server_now=wall(2026, 3, 31, 12))
    bar = next(b for b in r.bars if b.time == athens.to_utc(wall(2026, 3, 29)))
    assert bar.available_at == athens.to_utc(wall(2026, 3, 30))
    assert bar.available_at - bar.time == 86400 - 3600                 # the 23-hour DST day
    assert r.time_basis == "UTC"


def test_candle_completion_uses_server_clock():
    hours = [wall(2026, 6, 1, h) for h in range(0, 10)]
    clock = BrokerClock("FIXED_OFFSET", 2.0)
    forming = port(hours, clock).rates("X", "H1", 10, server_now=wall(2026, 6, 1, 9, 30))
    assert forming.forming is not None and len(forming.bars) == 9      # 09:00 bar still open
    done = port(hours, clock).rates("X", "H1", 10, server_now=wall(2026, 6, 1, 10, 0))
    assert done.forming is None and len(done.bars) == 10               # closed exactly at 10:00
    unknown = port(hours, clock).rates("X", "H1", 10)
    assert unknown.forming is not None and len(unknown.bars) == 9      # no tick time: conservative
    assert not bar_complete(hours[-1], 3600, None)


def test_out_of_order_and_misaligned_rows_are_reported():
    hours = [wall(2026, 6, 1, h) for h in range(0, 8)]
    shuffled = hours[:3] + [hours[4], hours[3]] + hours[5:] + [wall(2026, 6, 1, 8, 7)]
    r = port(shuffled, BrokerClock("UTC", 0.0)).rates("X", "H1", 9, server_now=wall(2026, 6, 2))
    assert r.out_of_order == 1 and r.misaligned == 1
    assert [b.time for b in r.bars] == sorted(b.time for b in r.bars)
    q = quality_report(r, now=wall(2026, 6, 2))
    assert q["out_of_order"] == 1 and q["misaligned"] == 1


# ---------------------------------------------------------------- freshness

def test_freshness_states():
    h = 3600
    last = wall(2026, 6, 1, 9)          # last completed bar 09:00-10:00
    known = BrokerClock("UTC", 0.0)
    now_server = wall(2026, 6, 1, 10, 20)
    f = lambda **kw: classify_freshness(last, h, kw.pop("sn", now_server), kw.pop("c", known),  # noqa: E731
                                        kw.pop("host", now_server + 5), **kw)["freshness"]
    assert f(advanced=True) == "LIVE"
    assert f(advanced=False) == "FRESH"
    assert f(c=BrokerClock()) == "UNKNOWN_OFFSET"                      # never FRESH without an offset
    assert f(host=now_server + 6 * h) == "MARKET_CLOSED"               # consistent history, old quote
    assert f(sn=wall(2026, 6, 1, 12, 30)) == "DELAYED"                 # history lags the quote by 2 bars
    assert f(sn=wall(2026, 6, 1, 16)) == "STALE"
    assert f(c=BrokerClock(), sn=wall(2026, 6, 1, 16)) == "STALE"      # lag is offset-free
    assert classify_freshness(last, h, None, known, now_server)["freshness"] == "NO_QUOTE"


def test_quality_report_uses_server_clock_and_keeps_unknown_unknown():
    hours = [wall(2026, 6, 1, h) for h in range(0, 10)]
    r = port(hours, BrokerClock()).rates("X", "H1", 10, server_now=wall(2026, 6, 1, 10, 5))
    q = quality_report(r, now=1e12)                                    # absurd host clock is irrelevant
    assert q["freshness"] == "UNKNOWN_OFFSET" and q["stale"] is None and q["lag_bars"] == 0
    assert q["broker_clock"]["mode"] == "UNKNOWN"


def test_weekend_closure_and_holiday_gap():
    fri = [wall(2026, 6, 5, h) for h in range(18, 21)]        # Friday 18-20 (UTC-based clock)
    mon = [wall(2026, 6, 8, h) for h in range(0, 3)]          # Monday 00-02
    r = port(fri + mon, BrokerClock("UTC", 0.0)).rates("X", "H1", 6, server_now=wall(2026, 6, 8, 3))
    q = quality_report(r, now=wall(2026, 6, 8, 3))
    assert q["weekend_closures"] == 1 and q["gaps"] == 0
    wed = [wall(2026, 12, 23, h) for h in range(20, 24)]
    fri2 = [wall(2026, 12, 25, h) for h in range(0, 3)]       # Thursday 24 December missing (holiday-like)
    q2 = quality_report(port(wed + fri2, BrokerClock("UTC", 0.0)).rates("X", "H1", 7, server_now=wall(2026, 12, 25, 3)))
    assert q2["gaps"] == 1 and q2["last_gap"]["missing_bars"] > 20


def test_snapshot_knowledge_time_is_converted_close_no_lookahead():
    from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec
    from services.elliott_wave.records import StreamKey

    athens = BrokerClock("IANA", tz_name="Europe/Athens")
    hours = [wall(2026, 3, 27, 0) + i * 3600 for i in range(200)]
    r = port(hours, athens).rates("X", "H1", 200, server_now=hours[-1] + 1800)   # last bar forming
    snap = AnalysisEngine().analyse(StreamKey("MT5", "X", "H1"), InstrumentSpec(symbol="X", tick=0.0001), r.bars,
                                    forming=r.forming, timeframe_seconds=3600, source_kind="MT5_LIVE",
                                    time_basis=r.time_basis)
    assert snap["knowledge_time"] == athens.to_utc(hours[-2] + 3600)
    assert snap["knowledge_time"] <= athens.to_utc(hours[-1] + 1800)            # never after the tick
