"""
Multi-crypto data engine (Slice 2): simultaneous instruments with different schedules and contract
specifications, all seven timeframes, validation faults, session gaps, staleness vs closures, spread
anomalies, collection decisions from the registry, addition/removal, interruption and recovery,
independent scores and cross-instrument isolation. Synthetic data only: no MT5, no network.
"""
from datetime import datetime, timezone

import pytest

from services.crypto_data import engine as eng
from services.crypto_data import store as data_store
from services.crypto_data.engine import CryptoDataEngine, DataEngineConfig
from services.crypto_data.validation import validate_bars
from services.crypto_registry import registry
from services.crypto_registry import store as reg_store
from synthetic_market import (SyntheticInstrument, SyntheticSource, daily_maintenance, registry_meta,
                              weekend_pause)

WED_NOON = int(datetime(2026, 12, 16, 12, 0, 30, tzinfo=timezone.utc).timestamp())    # a Wednesday
SAT_EVENING = int(datetime(2026, 12, 19, 18, 0, 30, tzinfo=timezone.utc).timestamp())  # a Saturday
ALL_TF = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")


@pytest.fixture(autouse=True)
def isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setenv(reg_store.DB_ENV_VAR, str(tmp_path / "registry.db"))
    monkeypatch.setenv(data_store.DB_ENV_VAR, str(tmp_path / "data.db"))
    monkeypatch.delenv(registry.NAMESPACE_ENV_VAR, raising=False)
    reg_store.reset_cache()
    data_store.reset_cache()
    yield
    reg_store.reset_cache()
    data_store.reset_cache()


def small_config(**over):
    cfg = DataEngineConfig(history_bars={"M1": 300, "M5": 300, "M15": 300, "M30": 300, "H1": 1008, "H4": 300,
                                         "D1": 200})
    for k, v in over.items():
        setattr(cfg, k, v)
    return cfg


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def universe():
    """Three instruments: a prefix, a suffix and a plain name; different ticks, digits and schedules."""
    return {
        "BITCOIN": SyntheticInstrument("BITCOIN", 95000.0, 0.01, 2),                                   # 24/7
        "ETHUSD.m": SyntheticInstrument("ETHUSD.m", 3400.0, 0.01, 2, is_open=daily_maintenance(21),
                                        spread_points=150),
        "#LTCUSD": SyntheticInstrument("#LTCUSD", 105.0, 0.001, 3, is_open=weekend_pause, spread_points=20),
    }


def setup(now=WED_NOON, instruments=None, faults=None, config=None, extra_meta=()):
    instruments = instruments if instruments is not None else universe()
    registry.sync_discovery({"ok": True, "complete": True,
                             "symbols": [registry_meta(n, i) for n, i in instruments.items()] + list(extra_meta)})
    clock = Clock(now)
    source = SyntheticSource(instruments, clock, faults=faults or {})
    engine = CryptoDataEngine(source, config or small_config(), clock=clock)
    return engine, source, clock


def iid(symbol):
    return registry.instrument_id("default", symbol)


def health(symbol):
    return data_store.get_health(iid(symbol))


def stream(symbol, tf):
    return data_store.get_stream(iid(symbol), tf)


# ---------------- simultaneous instruments and timeframes ----------------

def test_all_instruments_and_all_seven_timeframes_are_collected_independently():
    engine, source, _ = setup()
    out = engine.run_cycle()
    assert out["instruments"] == 3 and out["collected"] == 3
    for sym in ("BITCOIN", "ETHUSD.m", "#LTCUSD"):
        h = health(sym)
        assert h["symbol"] == sym and h["instrument_id"] == iid(sym)
        assert h["status"] == "HEALTHY", (sym, h["reasons"])
        assert set(h["detail"]["streams"]) == set(ALL_TF)
        for tf in ALL_TF:
            s = stream(sym, tf)
            assert s["status"] == "HEALTHY", (sym, tf, s["reasons"])
            assert s["symbol"] == sym and s["metrics"]["inserted"] > 0
    fetched = {(c[1], c[2]) for c in source.calls if c[0] == "fetch_bars"}
    assert fetched == {(s, tf) for s in ("BITCOIN", "ETHUSD.m", "#LTCUSD") for tf in ALL_TF}
    assert engine.config.timeframes == ALL_TF


def test_contract_specifications_are_respected_per_instrument():
    engine, _, _ = setup()
    engine.run_cycle()
    for sym, tick in (("BITCOIN", 0.01), ("#LTCUSD", 0.001)):
        bars = data_store.candles(iid(sym), "M5", 50)
        assert all(abs(round(b["close"] / tick) * tick - b["close"]) < tick / 10 for b in bars)
        assert all(b["symbol"] == sym for b in bars)
    ltc = health("#LTCUSD")
    assert ltc["detail"]["contract"]["trade_tick_size"] == 0.001
    assert ltc["detail"]["spread"]["spread_points"] == pytest.approx(20, abs=0.01)
    assert health("ETHUSD.m")["detail"]["spread"]["spread_points"] == pytest.approx(150, abs=0.01)


def test_registry_receives_data_status_without_touching_classification_or_flags():
    engine, _, _ = setup()
    before = registry.get_instrument(iid("BITCOIN"))
    engine.run_cycle()
    after = registry.get_instrument(iid("BITCOIN"))
    assert after["timeframes"]["verified"] == list(ALL_TF)
    assert set(after["data_availability"].values()) == {"AVAILABLE"}
    assert after["data_quality"]["status"] == "HEALTHY" and after["data_quality"]["score"] == 100.0
    assert after["sessions"]["status"] == "OBSERVED" and after["sessions"]["recurring_break_slots"] == []
    for k in ("classification", "analysis_enabled", "paper_enabled", "demo_execution_enabled", "contract", "symbol",
              "assets", "evidence"):
        assert after[k] == before[k]


# ---------------- sessions: breaks are not failures ----------------

def test_daily_maintenance_is_profiled_and_its_gaps_are_scheduled_breaks():
    engine, _, _ = setup()
    engine.run_cycle()
    sess = registry.get_instrument(iid("ETHUSD.m"))["sessions"]
    assert sess["status"] == "OBSERVED"
    assert {s["bar_of_day"] for s in sess["recurring_break_slots"]} == {21}
    assert {s["weekday"] for s in sess["recurring_break_slots"]} == set(range(7))
    for tf in ("M5", "M15", "M30", "H1"):                       # 300 M1 bars (5 h) do not reach 21:00
        g = stream("ETHUSD.m", tf)["metrics"]["gaps"]
        assert g["missing_bars"] == 0 and g["counts"]["SCHEDULED_BREAK"] > 0, tf
    assert health("ETHUSD.m")["status"] == "HEALTHY"


def test_weekend_pause_reads_as_market_closed_not_stale():
    engine, _, _ = setup(now=SAT_EVENING)
    engine.run_cycle()
    h = health("#LTCUSD")
    assert h["status"] == "MARKET_CLOSED", h["reasons"]
    assert stream("#LTCUSD", "M1")["status"] == "MARKET_CLOSED"
    assert "STALE" not in {r["code"] for r in h["reasons"]}
    assert health("BITCOIN")["status"] == "HEALTHY"           # 24/7 instrument still trading


def test_session_gaps_without_enough_history_are_unverified_never_failures():
    insts = {"NEWCOIN": SyntheticInstrument("NEWCOIN", 2.0, 0.0001, 4, is_open=daily_maintenance(3),
                                            listed_since=WED_NOON - 10 * 86400)}
    engine, _, _ = setup(instruments=insts)
    engine.run_cycle()
    m1 = stream("NEWCOIN", "M1")
    h1 = stream("NEWCOIN", "H1")
    assert h1["metrics"]["profile_weeks"] < 3
    assert h1["metrics"]["gaps"]["missing_bars"] == 0 and h1["metrics"]["gaps"]["unverified_bars"] > 0
    assert h1["status"] == "HEALTHY" and m1["status"] == "HEALTHY"
    assert registry.get_instrument(iid("NEWCOIN"))["sessions"]["status"] == "UNVERIFIED"


# ---------------- faults ----------------

def test_missing_candles_in_traded_slots_are_detected_and_isolated():
    drop = {WED_NOON // 60 * 60 - k * 60 for k in range(30, 40)} | {WED_NOON // 3600 * 3600 - 6 * 3600}   # 06:00: outside the 300-bar M1 window
    engine, _, _ = setup(faults={"BITCOIN": {"drop": drop}})
    engine.run_cycle()
    m1 = stream("BITCOIN", "M1")
    assert m1["status"] == "DEGRADED" and m1["metrics"]["gaps"]["missing_bars"] == 10
    assert "MISSING_BARS" in {r["code"] for r in m1["reasons"]}
    assert m1["score"] < 100
    assert stream("BITCOIN", "H1")["metrics"]["gaps"]["missing_bars"] == 1
    assert health("ETHUSD.m")["status"] == "HEALTHY" and health("#LTCUSD")["status"] == "HEALTHY"


def test_stale_data_in_normally_traded_slots_is_stale():
    engine, _, _ = setup(faults={"BITCOIN": {"stop_at": WED_NOON - 3 * 3600}})
    engine.run_cycle()
    assert stream("BITCOIN", "M1")["status"] == "STALE"
    assert stream("BITCOIN", "H1")["status"] == "STALE"
    assert stream("BITCOIN", "D1")["status"] == "HEALTHY"          # within two D1 periods
    assert health("BITCOIN")["status"] == "STALE"
    assert health("ETHUSD.m")["status"] == "HEALTHY"


def test_identical_and_conflicting_duplicates():
    engine, _, _ = setup(faults={"BITCOIN": {"duplicates": 2}, "ETHUSD.m": {"conflicts": 1}})
    engine.run_cycle()
    btc = stream("BITCOIN", "M5")["metrics"]["issues"]
    eth = stream("ETHUSD.m", "M5")
    assert btc["duplicates"] == 2 and btc["conflicting_duplicates"] == 0
    assert eth["metrics"]["issues"]["conflicting_duplicates"] == 2
    assert eth["metrics"]["gaps"]["missing_bars"] == 1                 # the conflicted bar was rejected
    assert stream("BITCOIN", "M5")["status"] == "DEGRADED" and eth["status"] == "DEGRADED"
    assert "DUPLICATES" in {r["code"] for r in eth["reasons"]}


def test_invalid_ohlc_rows_are_rejected_and_never_stored():
    engine, _, _ = setup(faults={"#LTCUSD": {"invalid": True}})
    engine.run_cycle()
    s = stream("#LTCUSD", "M15")
    assert s["metrics"]["issues"]["invalid_ohlc"] == 3
    assert "INVALID_ROWS" in {r["code"] for r in s["reasons"]}
    for b in data_store.candles(iid("#LTCUSD"), "M15", 1000):
        assert b["low"] <= min(b["open"], b["close"]) <= max(b["open"], b["close"]) <= b["high"] and b["low"] > 0


def test_timestamp_errors_misaligned_future_and_out_of_order():
    engine, _, _ = setup(faults={"BITCOIN": {"misaligned": True, "future": True, "shuffle": True}})
    engine.run_cycle()
    i = stream("BITCOIN", "M30")["metrics"]["issues"]
    assert (i["timestamp_misaligned"], i["timestamp_future"], i["out_of_order"]) == (1, 1, 1)
    assert "TIMESTAMP_ISSUES" in {r["code"] for r in stream("BITCOIN", "M30")["reasons"]}
    times = data_store.candle_times(iid("BITCOIN"), "M30", 1000)
    assert times == sorted(times) and all(t % 1800 == 0 for t in times) and max(times) < WED_NOON


def test_unknown_broker_clock_cannot_be_judged_fresh():
    engine, _, _ = setup(faults={"BITCOIN": {"time_basis": "BROKER_SERVER_CLOCK"}})
    engine.run_cycle()
    s = stream("BITCOIN", "H1")
    assert s["status"] == "DEGRADED" and s["metrics"]["freshness"] == "UNVERIFIED"
    assert "TIME_BASIS_UNKNOWN" in {r["code"] for r in s["reasons"]}


def test_insufficient_history():
    insts = {"FRESHLIST": SyntheticInstrument("FRESHLIST", 1.0, 0.0001, 4, listed_since=WED_NOON - 30 * 3600)}
    engine, _, _ = setup(instruments=insts)
    engine.run_cycle()
    assert stream("FRESHLIST", "H1")["status"] == "INSUFFICIENT_HISTORY"
    assert stream("FRESHLIST", "M1")["status"] == "HEALTHY"
    assert health("FRESHLIST")["status"] == "INSUFFICIENT_HISTORY"
    assert registry.get_instrument(iid("FRESHLIST"))["data_availability"]["H1"] == "INSUFFICIENT_HISTORY"


def test_history_revision_is_detected():
    engine, source, clock = setup()
    engine.run_cycle()
    source.faults["BITCOIN"] = {"revise_last": True}
    clock.t += 60
    engine.run_cycle()
    s = stream("BITCOIN", "M1")
    assert s["metrics"]["revised"] == 1 and "HISTORY_REVISED" in {r["code"] for r in s["reasons"]}


# ---------------- spreads ----------------

def test_spread_anomaly_is_detected_per_instrument():
    engine, source, clock = setup()
    engine.run_cycle()
    assert health("BITCOIN")["detail"]["spread"]["status"] == "OK"
    source.faults["BITCOIN"] = {"spread_mult": 20}
    clock.t += 60
    engine.run_cycle()
    h = health("BITCOIN")
    assert h["detail"]["spread"]["status"] == "ANOMALY" and h["status"] == "DEGRADED"
    assert h["score"] <= 90
    assert data_store.events(iid("BITCOIN"), kind="SPREAD_ANOMALY")
    assert health("ETHUSD.m")["detail"]["spread"]["status"] == "OK"     # its own baseline (150 points)


def test_invalid_and_missing_quotes():
    engine, _, _ = setup(faults={"BITCOIN": {"crossed_quote": True}, "ETHUSD.m": {"no_quote": True}})
    engine.run_cycle()
    assert health("BITCOIN")["detail"]["spread"]["status"] == "INVALID_QUOTE"
    assert health("BITCOIN")["status"] == "DEGRADED"
    eth = health("ETHUSD.m")
    assert eth["detail"]["spread"]["status"] == "NO_QUOTE" and eth["status"] == "HEALTHY"
    assert "SPREAD_NO_QUOTE" in {r["code"] for r in eth["reasons"]}


def test_spread_baseline_falls_back_to_quote_samples_and_starts_unverified():
    insts = {"NOSPREAD": SyntheticInstrument("NOSPREAD", 50.0, 0.01, 2)}

    class NoBarSpread(SyntheticSource):
        def fetch_bars(self, symbol, timeframe, count):
            r = super().fetch_bars(symbol, timeframe, count)
            r.rows = [{**row, "spread": None} for row in r.rows]
            return r

    registry.sync_discovery({"ok": True, "complete": True, "symbols": [registry_meta("NOSPREAD", insts["NOSPREAD"])]})
    clock = Clock(WED_NOON)
    engine = CryptoDataEngine(NoBarSpread(insts, clock), small_config(spread_min_samples=3), clock=clock)
    statuses = []
    for _ in range(4):
        engine.run_cycle()
        statuses.append(health("NOSPREAD")["detail"]["spread"]["status"])
        clock.t += 60
    assert statuses[:3] == ["UNVERIFIED"] * 3 and statuses[3] == "OK"
    assert health("NOSPREAD")["detail"]["spread"]["baseline_source"] == "recent quote samples"


# ---------------- registry-driven collection decisions ----------------

def test_registry_decides_collection_and_nothing_is_silently_dropped():
    insts = universe()
    extra = [registry_meta("HIDDENCOIN", visible=False),
             registry_meta("BTCEUR", path="Forex\\", calc=0, description="Bitcoin vs Euro"),
             registry_meta("BADSPEC", trade_tick_size=None),
             registry_meta("ODDCOIN.x", path="CFD\\", description="Bitcoin cash")]       # PROBABLE, analysis off
    engine, source, _ = setup(instruments=insts, extra_meta=extra)
    out = engine.run_cycle()
    assert out["instruments"] == 7 and out["collected"] == 3
    expect = {"HIDDENCOIN": ("SELECTION_REQUIRED", "NOT_IN_MARKET_WATCH"),
              "BTCEUR": ("NOT_COLLECTED", "CLASSIFICATION_CONFLICT"),
              "BADSPEC": ("NOT_COLLECTED", "CLASSIFICATION_UNSUPPORTED"),
              "ODDCOIN.x": ("NOT_COLLECTED", "ANALYSIS_DISABLED")}
    for sym, (status, code) in expect.items():
        h = health(sym)
        assert h["status"] == status and h["reasons"][0]["code"] == code, (sym, h)
        assert registry.get_instrument(iid(sym))["data_availability"]["H1"] == status
    touched = {c[1] for c in source.calls}
    assert touched == {"BITCOIN", "ETHUSD.m", "#LTCUSD"}                # no call for the four above


def test_probable_instrument_is_collected_once_the_operator_enables_analysis():
    insts = {"ODDCOIN.x": SyntheticInstrument("ODDCOIN.x", 400.0, 0.01, 2)}
    registry.sync_discovery({"ok": True, "complete": True, "symbols": [
        registry_meta("ODDCOIN.x", insts["ODDCOIN.x"], path="CFD\\", description="Bitcoin cash")]})
    registry.set_flags(iid("ODDCOIN.x"), analysis=True)
    clock = Clock(WED_NOON)
    engine = CryptoDataEngine(SyntheticSource(insts, clock), small_config(), clock=clock)
    engine.run_cycle()
    assert health("ODDCOIN.x")["status"] == "HEALTHY"
    assert health("ODDCOIN.x")["detail"]["classification"] == "PROBABLE"


def test_instrument_addition_and_removal():
    insts = universe()
    engine, source, clock = setup(instruments={"BITCOIN": insts["BITCOIN"]})
    engine.run_cycle()
    source.instruments["ETHUSD.m"] = insts["ETHUSD.m"]
    registry.sync_discovery({"ok": True, "complete": True, "symbols": [registry_meta("BITCOIN", insts["BITCOIN"]),
                                                                        registry_meta("ETHUSD.m", insts["ETHUSD.m"])]})
    clock.t += 60
    engine.run_cycle()
    assert health("ETHUSD.m")["status"] == "HEALTHY"
    stored_btc = len(data_store.candles(iid("BITCOIN"), "H1", 5000))
    registry.sync_discovery({"ok": True, "complete": True, "symbols": [registry_meta("ETHUSD.m", insts["ETHUSD.m"])]})
    clock.t += 60
    source.calls.clear()
    engine.run_cycle()
    h = health("BITCOIN")
    assert h["status"] == "NOT_COLLECTED" and h["reasons"][0]["code"] == "INACTIVE"
    assert not any(c[1] == "BITCOIN" for c in source.calls)
    assert len(data_store.candles(iid("BITCOIN"), "H1", 5000)) == stored_btc     # history retained
    assert data_store.events(iid("BITCOIN"), kind="COLLECTION_STOPPED")


# ---------------- interruption and recovery ----------------

def test_interruption_then_recovery_with_backfill():
    engine, source, clock = setup()
    engine.run_cycle()
    source.faults["BITCOIN"] = {"error": True}
    clock.t += 2 * 3600
    engine.run_cycle()
    s = stream("BITCOIN", "M1")
    assert s["status"] == "NO_DATA" and s["interrupted_since"] == clock.t and s["score"] == 0.0
    assert health("BITCOIN")["status"] == "NO_DATA"
    assert health("ETHUSD.m")["status"] == "HEALTHY"
    first_interruption = clock.t
    clock.t += 2 * 3600
    engine.run_cycle()
    assert stream("BITCOIN", "M1")["interrupted_since"] == first_interruption         # still the same outage
    del source.faults["BITCOIN"]
    clock.t += 60
    source.calls.clear()
    engine.run_cycle()
    s = stream("BITCOIN", "M1")
    assert s["status"] == "RECOVERED" and s["interrupted_since"] is None
    rec = s["metrics"]["recovery"]
    assert rec["after"] == "NO_DATA" and rec["backfilled_bars"] >= 4 * 60 and rec["remaining_missing_bars"] == 0
    m1_request = [c[3] for c in source.calls if c[:3] == ("fetch_bars", "BITCOIN", "M1")][0]
    assert m1_request >= 4 * 60                                                        # backfill sized to the gap
    assert data_store.events(iid("BITCOIN"), kind="RECOVERED")
    assert "M1" in health("BITCOIN")["detail"]["recovered_timeframes"]
    assert health("BITCOIN")["status"] == "HEALTHY"
    clock.t += 60
    engine.run_cycle()
    assert stream("BITCOIN", "M1")["status"] == "HEALTHY"                            # RECOVERED lasts one cycle


def test_recovery_from_stale_too():
    engine, source, clock = setup(faults={"BITCOIN": {"stop_at": WED_NOON - 3 * 3600}})
    engine.run_cycle()
    assert stream("BITCOIN", "M5")["status"] == "STALE"
    del source.faults["BITCOIN"]
    clock.t += 60
    engine.run_cycle()
    assert stream("BITCOIN", "M5")["status"] == "RECOVERED"
    assert stream("BITCOIN", "M5")["metrics"]["gaps"]["missing_bars"] == 0


# ---------------- isolation ----------------

def test_result_labelled_with_another_symbol_is_rejected_and_stores_nothing():
    engine, _, _ = setup(faults={"#LTCUSD": {"wrong_symbol": "BITCOIN"}})
    engine.run_cycle()
    h = health("#LTCUSD")
    assert h["status"] == "ERROR"
    assert {r["code"] for r in h["reasons"]} >= {"CONTAMINATION_REJECTED"}
    assert h["detail"]["spread"]["status"] == "INVALID_QUOTE"
    assert all(data_store.candles(iid("#LTCUSD"), tf, 10) == [] for tf in ALL_TF)
    assert health("BITCOIN")["status"] == "HEALTHY"


def test_failures_are_isolated_across_instruments(tmp_path, monkeypatch):
    clean_engine, _, _ = setup()
    clean_engine.run_cycle()
    reference = {tf: [(b["time"], b["open"], b["high"], b["low"], b["close"])
                      for b in data_store.candles(iid("ETHUSD.m"), tf, 5000)] for tf in ALL_TF}
    ref_score = health("ETHUSD.m")["score"]

    monkeypatch.setenv(data_store.DB_ENV_VAR, str(tmp_path / "data2.db"))
    data_store.reset_cache()
    engine, _, _ = setup(faults={"BITCOIN": {"raise": True}, "#LTCUSD": {"invalid": True, "duplicates": 3,
                                                                         "wrong_symbol": "ETHUSD.m"}})
    engine.run_cycle()
    assert health("BITCOIN")["status"] == "ERROR"
    assert health("#LTCUSD")["status"] == "ERROR"
    after = {tf: [(b["time"], b["open"], b["high"], b["low"], b["close"])
                  for b in data_store.candles(iid("ETHUSD.m"), tf, 5000)] for tf in ALL_TF}
    assert after == reference
    assert health("ETHUSD.m")["score"] == ref_score and health("ETHUSD.m")["status"] == "HEALTHY"


def test_engine_level_exception_in_one_instrument_is_contained(monkeypatch):
    engine, _, _ = setup()
    real = engine.process_spread

    def boom(inst, now, profile):
        if inst["symbol"] == "ETHUSD.m":
            raise ValueError("synthetic engine fault")
        return real(inst, now, profile)

    monkeypatch.setattr(engine, "process_spread", boom)
    out = engine.run_cycle()
    assert out["by_status"] == {"HEALTHY": 2, "ERROR": 1}
    assert health("ETHUSD.m")["reasons"][0]["code"] == "ENGINE_ERROR"


def test_same_timestamps_on_two_instruments_never_collide():
    twin = {"COIN.a": SyntheticInstrument("COIN.a", 10.0, 0.01, 2), "COIN.b": SyntheticInstrument("COIN.b", 20.0, 0.01, 2)}
    engine, _, _ = setup(instruments=twin)
    engine.run_cycle()
    a = data_store.candles(iid("COIN.a"), "H1", 100)
    b = data_store.candles(iid("COIN.b"), "H1", 100)
    assert [x["time"] for x in a] == [x["time"] for x in b]
    assert all(y["close"] > x["close"] * 1.5 for x, y in zip(a, b))
    assert {x["symbol"] for x in a} == {"COIN.a"} and {y["symbol"] for y in b} == {"COIN.b"}


def test_health_and_quality_scores_are_independent():
    engine, _, _ = setup(faults={"BITCOIN": {"invalid": True}, "ETHUSD.m": {"stop_at": WED_NOON - 3 * 3600}})
    engine.run_cycle()
    scores = {s: health(s)["score"] for s in ("BITCOIN", "ETHUSD.m", "#LTCUSD")}
    statuses = {s: health(s)["status"] for s in ("BITCOIN", "ETHUSD.m", "#LTCUSD")}
    assert statuses == {"BITCOIN": "DEGRADED", "ETHUSD.m": "STALE", "#LTCUSD": "HEALTHY"}
    assert scores["#LTCUSD"] == 100.0 and scores["BITCOIN"] < 100.0 and scores["ETHUSD.m"] < scores["BITCOIN"]


# ---------------- units ----------------

def test_validation_unit_cases():
    rows = [{"time": 600, "open": 1, "high": 2, "low": 0.5, "close": 1.5},
            {"time": 660, "open": 1, "high": 0.9, "low": 0.5, "close": 1.5},       # high below open
            {"time": 720, "open": 1, "high": 2, "low": 0.5, "close": 1.5, "tick_volume": -1},
            {"time": 780.5, "open": 1, "high": 2, "low": 0.5, "close": 1.5},
            {"time": 840, "open": True, "high": 2, "low": 0.5, "close": 1.5},
            {"time": 900, "open": 1, "high": 2, "low": 0.5, "close": 1.5, "spread": -3},
            {"time": 960, "open": 1, "high": 2, "low": 0.5, "close": 1.5},
            {"time": 1020, "open": 1, "high": 2, "low": 0.5, "close": 1.5}]         # forming at now=1050
    bars, issues = validate_bars(rows, 60, now=1050)
    assert [b["time"] for b in bars] == [600, 960]
    assert issues["invalid_ohlc"] == 4 and issues["timestamp_invalid"] == 1 and issues["forming"] == 1


def test_d1_bars_on_a_broker_day_boundary_are_not_misaligned():
    rows = [{"time": 86400 * d - 7200, "open": 1, "high": 2, "low": 0.5, "close": 1.5} for d in range(1, 6)]
    bars, issues = validate_bars(rows, 86400, now=86400 * 10)
    assert len(bars) == 5 and issues["timestamp_misaligned"] == 0


def test_stream_score_formula():
    assert eng.stream_score("HEALTHY", {}) == 100.0
    assert eng.stream_score("NO_DATA", {}) == 0.0
    assert eng.stream_score("STALE", {"missing_ratio": 0.5}) == 55.0
    assert eng.stream_score("DEGRADED", {"issues": {"invalid_ohlc": 20}}) == 80.0


def test_unsupported_timeframe_is_refused():
    with pytest.raises(ValueError):
        CryptoDataEngine(SyntheticSource({}, Clock(0)), DataEngineConfig(timeframes=("M2",)))


def test_port_source_adapter_maps_the_read_only_port_without_mt5():
    from services.crypto_data.sources import PortSource
    from services.elliott_wave.mt5_port import RatesResult
    from services.elliott_wave.records import Bar

    class FakePort:
        def rates(self, symbol, tf, count):
            return RatesResult(symbol, tf, [Bar(0, 3600, 1.0, 2.0, 0.5, 1.5, 10, 25)], None, count, 1, "UTC",
                               duplicates_collapsed=2, out_of_order=1, misaligned=0)

        def quote(self, symbol):
            return {"symbol": symbol, "available": True, "bid": 1.0, "ask": 1.1, "time": 5.0, "time_basis": "UTC"}

    src = PortSource(FakePort())
    r = src.fetch_bars("X.y", "H1", 10)
    assert r.symbol == "X.y" and r.rows[0]["spread"] == 25 and r.pre_issues["duplicates"] == 2
    q = src.quote("X.y")
    assert q.available and q.ask == 1.1


# ---------------- API and runner ----------------

def test_api_read_endpoints():
    from fastapi.testclient import TestClient
    from main import app

    engine, _, _ = setup()
    engine.run_cycle()
    client = TestClient(app)
    allh = client.get("/api/v1/crypto/data/health").json()
    assert allh["total"] == 3 and allh["by_status"] == {"HEALTHY": 3}
    one = client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/health").json()
    assert one["symbol"] == "#LTCUSD" and len(one["streams"]) == 7
    c = client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/candles", params={"timeframe": "m30", "limit": 5}).json()
    assert c["timeframe"] == "M30" and len(c["items"]) == 5
    assert client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/candles", params={"timeframe": "M2"}).status_code == 422
    assert client.get("/api/v1/crypto/data/CRY-NOPE/health").status_code == 404
    assert client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/spreads").json()["items"]
    assert client.get("/api/v1/crypto/data/events").json()["items"]
    from api_crypto_data import router
    assert {m for r in router.routes for m in r.methods} == {"GET"}                    # no collection trigger
    assert len(router.routes) == 8
    q = client.get("/api/v1/crypto/data/quality").json()
    assert q["total"] == 3 and all(len(i["timeframes"]) == 7 and i["score"] == 100.0 for i in q["items"])
    st = client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/streams/h4").json()
    assert st["timeframe"] == "H4" and st["symbol"] == "#LTCUSD" and st["status"] == "HEALTHY"
    assert client.get(f"/api/v1/crypto/data/{iid('#LTCUSD')}/streams/M2").status_code == 422


def test_runner_refuses_unless_enabled(monkeypatch):
    from services.crypto_data import run
    import services.elliott_wave.mt5_port as port_mod

    monkeypatch.delenv(run.ENABLE_ENV_VAR, raising=False)
    monkeypatch.setattr(port_mod, "ReadOnlyMT5Port", lambda *a, **k: pytest.fail("port must not be built"))
    assert run.main(["--once"]) == 2
