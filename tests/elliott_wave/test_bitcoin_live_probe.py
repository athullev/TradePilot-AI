"""
BITCOIN (Alpari crypto CFD) support: symbol handling, crypto session-aware gap classification and
the bounded read-only live probe. Every terminal here is a FAKE in-process object; no MT5 terminal
is contacted (the conftest also blocks the real MetaTrader5 functions).
"""
import ast
import json
import pathlib
from datetime import datetime, timezone

import numpy as np
import pytest

from services import instruments
from services.elliott_wave import live_probe, session_gaps
from services.elliott_wave.live_probe import Refused, measure_offset, run_probe
from services.elliott_wave.mt5_port import (DOCUMENTED_TIMEFRAMES, FORBIDDEN_CALLS, READ_ONLY_CALLS,
                                            ForbiddenCallError, RatesResult, ReadOnlyMT5Port, classify_symbol,
                                            quality_report, symbol_metadata)
from services.elliott_wave.records import Bar
from services.elliott_wave.session_gaps import SessionSchedule

from synthetic import bars_through, nested_impulse

H = 3600
DAY = 86400
WEEK = 7 * DAY
MONDAY = int(datetime(2026, 11, 2, tzinfo=timezone.utc).timestamp())       # Monday 00:00
DT = np.dtype([("time", "<i8"), ("open", "<f8"), ("high", "<f8"), ("low", "<f8"), ("close", "<f8"),
               ("tick_volume", "<u8"), ("spread", "<i4"), ("real_volume", "<u8")])


def wall(y, mo, d, h=0):
    return int(datetime(y, mo, d, h, tzinfo=timezone.utc).timestamp())


# ================================================================ symbol support

ALPARI_LIKE = {"name": "BITCOIN", "description": "Bitcoin vs US Dollar", "trade_calc_mode": 2, "digits": 2,
               "point": 0.01, "trade_tick_size": 0.01, "currency_base": "BTC", "currency_profit": "USD"}


@pytest.mark.parametrize("path", ["Crypto\\BITCOIN", "CFD\\Crypto\\BITCOIN", "CFD\\BITCOIN", ""])
def test_existing_classifier_puts_bitcoin_in_crypto_for_any_plausible_path(path):
    assert classify_symbol(dict(ALPARI_LIKE, path=path))["category"] == "CRYPTO"


def test_bitcoin_keeps_its_exact_broker_name_through_metadata_and_scanner_spec():
    from services.elliott_wave.scanner import Scanner
    meta = symbol_metadata(dict(ALPARI_LIKE, path="Crypto\\BITCOIN", visible=True))
    assert meta["name"] == "BITCOIN" and meta["category"] == "CRYPTO"
    spec = Scanner._spec(type("S", (), {"config": type("C", (), {"broker": "MT5"})()})(), meta)
    assert spec.symbol == "BITCOIN" and spec.category == "CRYPTO" and spec.tick == 0.01


def test_bitcoin_is_not_enrolled_in_the_platform_cfd_pipeline_and_nasdaq_us30_are_unchanged():
    assert "BITCOIN" not in instruments.CFD_BROKER_SYMBOLS
    with pytest.raises(ValueError):
        instruments.canonical_cfd_symbol("BITCOIN")
    assert instruments.CFD_BROKER_SYMBOLS == {"USTEC": "NASDAQ_CFD", "USTECH100M": "NASDAQ_CFD",
                                              "US30": "US30_CFD", "US30M": "US30_CFD"}
    assert instruments.canonical_cfd_symbol("ustec") == "NASDAQ_CFD"
    assert instruments.canonical_cfd_symbol("US30") == "US30_CFD"


# ================================================================ crypto session-aware gaps

def h1_bars(times):
    return [Bar(i, t, 1.0, 1.1, 0.9, 1.05) for i, t in enumerate(sorted(times))]


def q_for(times, category="CRYPTO", schedule=None, tf="H1"):
    bars = h1_bars(times)
    return quality_report(RatesResult("BITCOIN", tf, bars, None, len(bars), len(bars), "UTC"),
                          category=category, session_schedule=schedule)


def continuous(weeks, skip=lambda t: False, step=H):
    return [MONDAY + i * step for i in range(weeks * WEEK // step) if not skip(MONDAY + i * step)]


def _wd_hour(t):
    d = datetime.fromtimestamp(t, timezone.utc)
    return d.weekday(), d.hour


def test_crypto_weekend_trading_with_one_missing_saturday_hour_is_a_genuine_gap():
    lost = MONDAY + 2 * WEEK + 5 * DAY + 10 * H                           # week 3, Saturday 10:00
    q = q_for(continuous(4, skip=lambda t: t == lost))
    assert q["gaps"] == 1 and q["gap_sample"][0]["class"] == "MISSING_BARS"
    assert q["gap_sample"][0]["missing_bars"] == 1
    assert q["weekend_closures"] is None and q["scheduled_breaks"] == 0 and q["unverified_gaps"] == 0


def test_crypto_whole_weekend_missing_is_not_assumed_to_be_a_closure():
    week3_weekend = lambda t: MONDAY + 2 * WEEK + 5 * DAY <= t < MONDAY + 3 * WEEK   # noqa: E731
    q = q_for(continuous(4, skip=week3_weekend))
    assert q["gaps"] == 1 and q["gap_sample"][0]["missing_bars"] == 48 and q["scheduled_breaks"] == 0


def test_recurring_weekend_break_observed_every_week_is_a_scheduled_break():
    sat_break = lambda t: _wd_hour(t)[0] == 5 and _wd_hour(t)[1] < 2       # noqa: E731  Sat 00:00-02:00
    q = q_for(continuous(4, skip=sat_break))
    assert q["gaps"] == 0 and q["scheduled_breaks"] == 4 and q["unverified_gaps"] == 0
    assert {"weekday": 5, "bar_of_day": 0, "weeks_observed": 4} in q["session_evidence"]["recurring_break_slots"]


def test_recurring_daily_maintenance_break_is_scheduled_but_an_extra_hour_next_to_it_is_missing():
    daily = lambda t: _wd_hour(t)[1] == 23                                 # noqa: E731  daily 23:00 break
    extra = MONDAY + WEEK + 2 * DAY + 22 * H                              # one Wednesday 22:00 also lost
    q = q_for(continuous(4, skip=lambda t: daily(t) or t == extra))
    assert q["gaps"] == 1 and q["gap_sample"][0]["slots"] == {"break": 1, "traded": 1, "unverified": 0}
    # 28 daily breaks: the last trails the series (no bar after it) and one merges with the lost hour.
    assert q["scheduled_breaks"] == 4 * 7 - 2


def test_insufficient_history_leaves_a_weekend_gap_unverified_not_closure_not_missing():
    start = MONDAY + 3 * DAY                                               # Thursday, ~1.5 weeks of data
    times = [t for t in range(start, start + 11 * DAY, H) if not (MONDAY + 5 * DAY <= t < MONDAY + 7 * DAY)]
    q = q_for(times)
    assert q["gaps"] == 0 and q["scheduled_breaks"] == 0 and q["unverified_gaps"] == 1
    assert q["unverified_gap_sample"][0]["class"] == "UNVERIFIED" and q["weekend_closures"] is None


def test_declared_broker_schedule_classifies_a_break_without_long_history():
    start = MONDAY + 3 * DAY
    times = [t for t in range(start, start + 11 * DAY, H) if not (MONDAY + 5 * DAY <= t < MONDAY + 7 * DAY)]
    weekend = SessionSchedule(breaks=((5, 0, DAY), (6, 0, DAY)), source="operator-verified test schedule")
    q = q_for(times, schedule=weekend)
    assert q["gaps"] == 0 and q["scheduled_breaks"] == 1 and q["unverified_gaps"] == 0
    assert q["session_evidence"]["declared_schedule"] == "operator-verified test schedule"


def test_irregular_slot_occupancy_is_unverified():
    # Saturday 12:00 trades in only one of four weeks; its absence elsewhere proves nothing either way.
    irregular = lambda t: _wd_hour(t) == (5, 12) and t // WEEK != (MONDAY + WEEK) // WEEK  # noqa: E731
    q = q_for(continuous(4, skip=irregular))
    assert q["gaps"] == 0 and q["scheduled_breaks"] == 0 and q["unverified_gaps"] == 3


def test_non_crypto_weekend_rule_is_unchanged():
    fri = [wall(2026, 6, 5, h) for h in range(18, 21)]
    mon = [wall(2026, 6, 8, h) for h in range(0, 3)]
    for category in (None, "INDICES", "FX"):
        q = q_for(fri + mon, category=category)
        assert q["weekend_closures"] == 1 and q["gaps"] == 0 and "scheduled_breaks" not in q


def test_session_profile_counts_weeks_per_slot():
    prof = session_gaps.observed_profile(continuous(3), H)
    assert prof.occupancy[(0, 0)] == (3, 3) and prof.judge((0, 0)) == "TRADED"
    assert session_gaps.observed_profile(continuous(2), H).judge((0, 0)) == "UNVERIFIED"


# ================================================================ fake terminal

class FakeTerminal:
    """In-process stand-in for the isolated gateway. Records every name that reaches it."""
    offset_hours = None
    client = None

    def __init__(self, clock, server_offset_h=2.0, live=True, connected=True, trade_allowed=False, visible=True,
                 attached=True, missing=(), bars=200):
        self.clock, self.offset, self.live = clock, server_offset_h, live
        self.connected, self.trade_allowed, self.visible, self.attached = connected, trade_allowed, visible, attached
        self.missing, self.bars = set(missing), bars
        self.frozen = clock() + server_offset_h * H - 30
        self.names = []

    def server_now(self):
        return (self.clock() + self.offset * H - 1) if self.live else self.frozen

    def call(self, name, *args):
        self.names.append(name)
        if name == "terminal_info":
            return {"build": 5000, "connected": self.connected, "trade_allowed": self.trade_allowed,
                    "tradeapi_disabled": False} if self.attached else None
        if name == "last_error":
            return (1, "ok") if self.attached else (-10004, "No IPC connection")
        if name == "symbol_info":
            return dict(ALPARI_LIKE, path="Crypto\\BITCOIN", visible=self.visible) if args[0] == "BITCOIN" else None
        if name == "symbol_info_tick":
            t = self.server_now()
            return {"time": int(t), "time_msc": int(t * 1000), "bid": 150.0, "ask": 150.5}
        if name == "copy_rates_from_pos":
            tf = {v: k for k, v in DOCUMENTED_TIMEFRAMES.items()}[args[1]]
            if tf in self.missing:
                return None
            step = {"H1": H, "H4": 4 * H, "D1": DAY, "M15": 900}[tf]
            last_open = int(self.server_now()) // step * step                # current (forming) bar
            src = bars_through(nested_impulse(depth=2), bars_per_leg=8, step=step)[-self.bars:]
            first = last_open - (len(src) - 1) * step
            return np.array([(first + i * step, b.open, b.high, b.low, b.close, 100, 1, 0)
                             for i, b in enumerate(src)], dtype=DT)
        raise AssertionError(f"unexpected call {name}")


class Clock:
    def __init__(self):
        self.t = float(wall(2026, 12, 23, 10)) + 1234.0                    # a Wednesday, host UTC

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def probe(term_kwargs=None, process_count=1, timeframes=("H1", "H4", "D1"), **kw):
    clock = Clock()
    term = FakeTerminal(clock, **(term_kwargs or {}))
    port = ReadOnlyMT5Port(term, allow_symbol_select=False, clock=clock)
    report = run_probe(port, "BITCOIN", list(timeframes), bars=200, samples=4, interval=2.0,
                       process_count=process_count, sleep=clock.sleep, now=clock, **kw)
    return report, term, clock


# ================================================================ probe: gates and disconnection

def test_no_running_terminal_is_refused_before_any_terminal_call():
    clock = Clock()
    term = FakeTerminal(clock)
    port = ReadOnlyMT5Port(term, allow_symbol_select=False)
    for count in (0, 2):
        with pytest.raises(Refused, match="Exactly one running terminal64.exe"):
            run_probe(port, "BITCOIN", ["H1"], process_count=count, sleep=clock.sleep, now=clock)
    assert term.names == [] and port.calls == []


@pytest.mark.parametrize("kwargs, match", [
    ({"attached": False}, "not attached"),
    ({"connected": False}, "not connected to its broker"),
    ({"trade_allowed": True}, "Algo Trading is enabled"),
    ({"visible": False}, "not visible in Market Watch"),
])
def test_disconnected_or_unsafe_terminal_is_refused_without_market_data_requests(kwargs, match):
    with pytest.raises(Refused, match=match):
        probe(kwargs)


def test_main_refuses_without_operator_confirmation_and_never_builds_a_gateway(capsys):
    assert live_probe.main(["--symbol", "BITCOIN"], process_count=1) == 2
    assert "--i-confirm-read-only-probe" in capsys.readouterr().err


@pytest.mark.parametrize("argv", [["--symbol", "BITCOIN,US30"], ["--symbol", "BITCOIN", "--timeframes", "M1"],
                                  ["--symbol", "BITCOIN", "--bars", "5000"],
                                  ["--symbol", "BITCOIN", "--tick-samples", "100"]])
def test_main_enforces_bounds(argv):
    assert live_probe.main(argv + ["--i-confirm-read-only-probe"], process_count=1) == 2


def test_main_never_creates_a_real_worker_when_no_terminal_is_running(monkeypatch):
    import services.elliott_wave.mt5_isolation as iso
    monkeypatch.setattr(iso, "IsolatedMT5Gateway", lambda *a, **k: pytest.fail("worker must not be created"))
    assert live_probe.main(["--symbol", "BITCOIN", "--i-confirm-read-only-probe"], process_count=0) == 2


def test_terminal_process_count_parses_tasklist(monkeypatch):
    monkeypatch.setattr(live_probe.sys, "platform", "win32")
    out = type("R", (), {"stdout": '"terminal64.exe","17992","Console","1","500,000 K"\n'})()
    assert live_probe.terminal_process_count(lambda *a, **k: out) == 1
    none = type("R", (), {"stdout": "INFO: No tasks are running which match the specified criteria.\n"})()
    assert live_probe.terminal_process_count(lambda *a, **k: none) == 0
    assert live_probe.terminal_process_count(lambda *a, **k: (_ for _ in ()).throw(OSError())) == 0


# ================================================================ probe: ticks, offset, conversion

def test_live_ticks_measure_the_offset_and_convert_bar_times_to_utc():
    report, term, clock = probe()
    assert report["ticks"]["verdict"] == "LIVE_TICKS_VERIFIED" and report["ticks"]["fresh_arrivals"] == 3
    bc = report["broker_clock"]
    assert bc["status"] == "MEASURED" and bc["offset_hours"] == 2.0 and bc["clock"]["mode"] == "FIXED_OFFSET"
    h1 = report["timeframes"]["H1"]
    assert h1["time_basis"] == "UTC"
    server_open = datetime.strptime(h1["latest_completed_open_server"], "%Y-%m-%dT%H:%M:%S (server)")
    utc_open = datetime.strptime(h1["latest_completed_open_utc"], "%Y-%m-%dT%H:%M:%SZ")
    assert (server_open - utc_open).total_seconds() == 2 * H
    # Latest completed H1 bar is the hour before the server's current hour.
    server_hour = int(term.server_now()) // H * H
    assert int(server_open.replace(tzinfo=timezone.utc).timestamp()) == server_hour - H
    assert h1["quality"]["duplicates_collapsed"] == 0 and h1["quality"]["out_of_order"] == 0
    assert h1["quality"]["freshness"] in ("FRESH", "LIVE")


def test_stale_ticks_are_not_reported_live_and_leave_the_offset_undetermined():
    report, _, _ = probe({"live": False})
    assert report["ticks"]["verdict"] == "NO_FRESH_TICKS" and report["ticks"]["live"] is False
    assert report["broker_clock"]["status"] == "UNDETERMINED" and report["broker_clock"]["offset_hours"] is None
    h1 = report["timeframes"]["H1"]
    assert h1["time_basis"] == "BROKER_SERVER_CLOCK" and h1["latest_completed_open_utc"] is None
    assert report["analysis"]["H1"]["source_kind"] == "MT5_HISTORICAL"
    assert all(not a["preview"] for a in report["alerts"]["items"])       # no quote-based alerts without live ticks


def _samples(diffs, host0=1_800_000_000.0):
    rows, prev = [], None
    for i, d in enumerate(diffs):
        host = host0 + 2 * i
        server = host + d
        rows.append({"host_utc": host, "server_time": server, "advanced": prev is not None and server > prev})
        prev = server
    return rows


def test_offset_measurement_rejects_disagreement_old_ticks_and_too_few_arrivals():
    assert measure_offset(_samples([7199, 7199.5, 7198]))["offset_hours"] == 2.0
    assert measure_offset(_samples([-3 * H, -3 * H + 1, -3 * H + 2]))["offset_hours"] == -3.0
    assert measure_offset(_samples([5.5 * H - 2, 5.5 * H, 5.5 * H - 1]))["offset_hours"] == 5.5
    assert measure_offset(_samples([7200, 7201]))["status"] == "UNDETERMINED"        # one fresh arrival only
    assert measure_offset(_samples([7200, 7200 + 600, 7200 + 1200]))["status"] == "UNDETERMINED"   # old/skewed
    assert measure_offset(_samples([7200, 7202, 10_800 + 4]))["status"] == "UNDETERMINED"         # disagree


def test_missing_timeframe_is_reported_and_the_others_still_analysed():
    report, _, _ = probe({"missing": {"H4"}})
    assert report["timeframes"]["H4"]["available"] is False and report["analysis"]["H4"]["analysed"] is False
    assert report["timeframes"]["H1"]["available"] and report["analysis"]["H1"]["analysed"]
    assert report["analysis"]["D1"]["analysed"]


# ================================================================ probe: Elliott analysis

def test_probe_runs_the_existing_engine_in_memory_with_alternates_and_invalidation():
    report, _, _ = probe()
    h1 = report["analysis"]["H1"]
    assert h1["analysed"] and h1["source_kind"] == "MT5_LIVE" and h1["bar_count"] >= 120
    assert report["symbol"]["broker_symbol"] == "BITCOIN" and report["symbol"]["internal_key"] == "BITCOIN"
    assert report["symbol"]["category"] == "CRYPTO"
    prims = [p["primary"] for p in h1["profiles"].values() if p["primary"]]
    assert prims, "the synthetic impulse should yield at least one count"
    assert all("invalidations" in p and "fibonacci" in p for p in prims)
    assert report["alerts"]["delivery"].startswith("NONE")
    assert report["mode"] == "ANALYSIS_ONLY" and report["safety"]["trade_recommendations"] is False


# ================================================================ probe: cannot trade, cannot write

def test_probe_reaches_the_terminal_only_with_read_only_calls():
    report, term, _ = probe()
    assert set(term.names) <= READ_ONLY_CALLS
    assert not set(term.names) & FORBIDDEN_CALLS and "symbol_select" not in term.names
    assert set(report["safety"]["port_calls"]) <= READ_ONLY_CALLS


@pytest.mark.parametrize("name", sorted(FORBIDDEN_CALLS | {"symbol_select"}))
def test_probe_port_refuses_every_execution_or_account_call(name):
    term = FakeTerminal(Clock())
    port = ReadOnlyMT5Port(term, allow_symbol_select=False)
    with pytest.raises(ForbiddenCallError):
        port._call(name)
    assert term.names == []


def test_probe_never_writes_the_elliott_store_or_any_database(tmp_path, monkeypatch):
    db = tmp_path / "must_not_exist.db"
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(db))
    clock = Clock()
    port = ReadOnlyMT5Port(FakeTerminal(clock), allow_symbol_select=False, clock=clock)
    monkeypatch.setattr(live_probe.time, "sleep", clock.sleep)
    monkeypatch.setattr(live_probe.time, "time", clock)
    out = tmp_path / "report.json"
    assert live_probe.main(["--symbol", "BITCOIN", "--tick-samples", "3", "--tick-interval", "1", "--bars", "200",
                            "--out", str(out), "--i-confirm-read-only-probe"], port=port, process_count=1) == 0
    assert not db.exists()
    report = json.loads(out.read_text(encoding="utf-8"))
    text = out.read_text(encoding="utf-8").lower()
    assert "balance" not in text and "password" not in text and "login" not in text
    assert report["safety"]["store_written"] is False


def test_probe_module_has_no_store_or_alert_emission_references():
    src = pathlib.Path(live_probe.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            assert "store" not in [a.name for a in node.names] and not (node.module or "").endswith("store")
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "alerts":
            assert node.attr in ("derive_events", "zone_approach_events"), node.attr
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("order_send", "order_check", "login", "positions_get", "symbol_select",
                                          "initialize", "account_info", "emit", "emit_all", "save_snapshot")
