"""
Multi-instrument crypto Elliott analysis (Slice 3). The existing AnalysisEngine is fed per instrument and
timeframe from the crypto market-data store; results are stored by stable instrument ID. Synthetic data
only: candles and stream health are written straight into an isolated crypto_market_data.db (and, in the
end-to-end test, by the Slice 2 data engine from a synthetic source). No MT5, no network.
"""
import math
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.crypto_data import store as data_store
from services.crypto_registry import registry
from services.crypto_registry import store as reg_store
from services.elliott_wave import alerts, crypto_store, store
from services.elliott_wave import crypto_analysis as ca
from services.elliott_wave.crypto_analysis import CryptoAnalysisConfig, CryptoElliottAnalyzer
from synthetic_market import SyntheticInstrument, registry_meta

TF_SECONDS = ca.TIMEFRAME_SECONDS
ALL_TF = ca.ANALYSIS_TIMEFRAMES
END = int(datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc).timestamp())   # last bar opens before this


@pytest.fixture(autouse=True)
def isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setenv(reg_store.DB_ENV_VAR, str(tmp_path / "registry.db"))
    monkeypatch.setenv(data_store.DB_ENV_VAR, str(tmp_path / "data.db"))
    monkeypatch.setenv(store.DB_ENV_VAR, str(tmp_path / "elliott.db"))
    monkeypatch.delenv(registry.NAMESPACE_ENV_VAR, raising=False)
    reg_store.reset_cache()
    data_store.reset_cache()
    yield
    reg_store.reset_cache()
    data_store.reset_cache()


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def wave_price(base, k, phase=0.0, amp=1.0):
    """Multi-scale swings (deterministic), so the engine finds pivots and counts at every timeframe."""
    return base * (1 + amp * (0.03 * math.sin(k / 37 + phase) + 0.015 * math.sin(k / 9.0 + phase)
                              + 0.002 * math.sin(k * 1.7 + phase)))


def make_bars(base, tick, digits, tf, n, end=END, phase=0.0, amp=1.0):
    sec = TF_SECONDS[tf]
    last = (end // sec) * sec - sec
    out = []
    for i in range(n):
        t = last - (n - 1 - i) * sec
        p, q = wave_price(base, i, phase, amp), wave_price(base, i + 1, phase, amp)
        r = lambda v: round(round(v / tick) * tick, digits)
        out.append({"time": t, "open": r(p), "high": r(max(p, q) * 1.001), "low": r(min(p, q) * 0.999),
                    "close": r(q), "tick_volume": 100, "spread": 30, "real_volume": 0})
    return out


UNIVERSE = {
    "BITCOIN": (95000.0, 0.01, 2, 0.0),
    "ETHUSD.m": (3400.0, 0.01, 2, 1.3),
    "#LTCUSD": (105.0, 0.001, 3, 2.6),
}


def register(symbols=UNIVERSE):
    registry.sync_discovery({"ok": True, "complete": True, "symbols": [
        registry_meta(s, SyntheticInstrument(s, b, t, d)) for s, (b, t, d, _) in symbols.items()]})


def iid(symbol):
    return registry.instrument_id("default", symbol)


def put_stream(symbol, tf, n=400, status="HEALTHY", score=100.0, end=END, phase=None, bars=None, amp=1.0):
    base, tick, digits, ph = UNIVERSE.get(symbol, (1000.0, 0.01, 2, 0.0))
    bars = bars if bars is not None else make_bars(base, tick, digits, tf, n, end=end,
                                                   phase=ph if phase is None else phase, amp=amp)
    data_store.upsert_candles(iid(symbol), symbol, tf, bars, "2026-12-16T12:00:00+00:00")
    data_store.save_stream({"instrument_id": iid(symbol), "timeframe": tf, "symbol": symbol, "status": status,
                            "score": score, "reasons": [] if status == "HEALTHY" else [{"code": status}],
                            "metrics": {"stored": len(bars), "freshness": "FRESH", "last_close_age_seconds": 5,
                                        "gaps": {"missing_bars": 0}, "issues": {}},
                            "last_bar_time": bars[-1]["time"] if bars else None, "last_good_at": END,
                            "interrupted_since": None, "updated_at": END})
    return bars


def populate(symbols=UNIVERSE, tfs=ALL_TF, n=400):
    for s in symbols:
        for tf in tfs:
            put_stream(s, tf, n)


def analyzer(**over):
    cfg = CryptoAnalysisConfig(source_kind="SYNTHETIC_TEST", **over)
    return CryptoElliottAnalyzer(config=cfg, clock=Clock(END + 30))


# ---------------- multi-instrument, seven timeframes, isolation ----------------

def test_every_instrument_and_all_seven_timeframes_are_analysed_independently():
    register()
    populate()
    out = analyzer().run_cycle()
    assert out["instruments"] == 3
    for s in UNIVERSE:
        res = out["results"][iid(s)]
        assert set(res) == set(ALL_TF)
        assert all(v in (ca.ANALYSED, ca.INSUFFICIENT_DATA) for v in res.values()), res
        assert sum(v == ca.ANALYSED for v in res.values()) >= 5
    assert len(crypto_store.list_streams()) == 21


def test_records_carry_id_symbol_category_timeframe_and_required_fields():
    register()
    populate(tfs=("H1",))
    analyzer(timeframes=("H1",)).run_cycle()
    for s in UNIVERSE:
        st = crypto_store.get_stream(iid(s), "H1")
        snap = crypto_store.get_snapshot(st["latest_snapshot_id"], iid(s))
        rec = snap["crypto"]
        assert rec["instrument_id"] == iid(s) and rec["symbol"] == s and rec["category"] == "CRYPTO"
        assert rec["timeframe"] == "H1" and snap["stream"]["instrument_id"] == iid(s)
        assert snap["stream"]["symbol"] == s and snap["stream"]["contract_version"] == iid(s)
        for key in ("analysed_at", "candle_time", "data_freshness", "data_quality", "analysis_status", "profiles"):
            assert key in rec
        assert rec["data_quality"]["status"] == "HEALTHY"
        assert set(rec["profiles"]) == {"CLASSIC_PROFILE", "MODERN_PROFILE"}
        for prof in rec["profiles"].values():
            for key in ("count", "degree", "position", "alternatives", "alternative_scenarios",
                        "invalidation_levels", "confidence", "status", "structure"):
                assert key in prof
        prof = rec["profiles"]["CLASSIC_PROFILE"]
        assert prof["count"] and prof["degree"]["scale"] and prof["position"]["stage"] >= 1
        assert prof["structure"] in ("CONFIRMED", "PROVISIONAL")
        assert all(inv["level"] is not None for inv in prof["invalidation_levels"])


def test_identical_prices_on_two_instruments_never_share_ids_or_history():
    twins = {"BTCUSD": (95000.0, 0.01, 2, 0.0), "BTCUSD.x": (95000.0, 0.01, 2, 0.0)}
    register(twins)
    bars = make_bars(95000.0, 0.01, 2, "H1", 400)
    for s in twins:
        put_stream(s, "H1", bars=[dict(b) for b in bars])
    analyzer(timeframes=("H1",)).run_cycle()
    a, b = (crypto_store.get_stream(iid(s), "H1") for s in twins)
    assert a["latest_snapshot_id"] != b["latest_snapshot_id"]
    sa, sb = (crypto_store.get_snapshot(x["latest_snapshot_id"]) for x in (a, b))
    ida = {c["id"] for p in sa["profiles"].values() for c in ([p["primary"]] if p["primary"] else []) + p["alternates"]}
    idb = {c["id"] for p in sb["profiles"].values() for c in ([p["primary"]] if p["primary"] else []) + p["alternates"]}
    assert ida and idb and not (ida & idb)
    scen_a = {r["scenario_id"] for r in crypto_store.scenarios(iid("BTCUSD"))}
    scen_b = {r["scenario_id"] for r in crypto_store.scenarios(iid("BTCUSD.x"))}
    assert scen_a and not (scen_a & scen_b)
    assert all(r["instrument_id"] == iid("BTCUSD") for r in crypto_store.scenarios(iid("BTCUSD")))


def test_one_instrument_failure_does_not_stop_the_others(monkeypatch):
    register()
    populate(tfs=("H1",))
    an = analyzer(timeframes=("H1",))
    real = an.engine.analyse

    def flaky(key, *a, **k):
        if key.symbol == "ETHUSD.m":
            raise RuntimeError("synthetic engine failure")
        return real(key, *a, **k)

    monkeypatch.setattr(an.engine, "analyse", flaky)
    out = an.run_cycle()
    assert out["results"][iid("ETHUSD.m")]["H1"] == ca.ERROR
    assert out["results"][iid("BITCOIN")]["H1"] == ca.ANALYSED
    assert out["results"][iid("#LTCUSD")]["H1"] == ca.ANALYSED
    ev = crypto_store.events(instrument_id=iid("ETHUSD.m"), kind="ANALYSIS_ERROR")
    assert ev and "synthetic engine failure" in ev[0]["detail"]["error"]
    assert not crypto_store.events(instrument_id=iid("BITCOIN"), kind="ANALYSIS_ERROR")


def test_candles_are_read_only_by_instrument_and_timeframe(monkeypatch):
    register()
    populate(tfs=("H1", "H4"))
    calls = []
    real = data_store.candles
    monkeypatch.setattr(ca.data_store, "candles", lambda i, tf, n=500: calls.append((i, tf)) or real(i, tf, n))
    analyzer(timeframes=("H4", "H1")).run_cycle()
    assert set(calls) == {(iid(s), tf) for s in UNIVERSE for tf in ("H4", "H1")}


# ---------------- quality gate, insufficient data, staleness ----------------

def test_insufficient_candles_return_insufficient_data_without_a_count():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1", n=60, status="INSUFFICIENT_HISTORY", score=40.0)
    out = analyzer(timeframes=("H1",)).run_cycle()
    assert out["results"][iid("BITCOIN")]["H1"] == ca.INSUFFICIENT_DATA
    st = crypto_store.get_stream(iid("BITCOIN"), "H1")
    assert st["latest_snapshot_id"] is None and not st["actionable"]
    assert crypto_store.events(instrument_id=iid("BITCOIN"), kind="INSUFFICIENT_DATA")


def test_poor_quality_is_rejected_with_an_event_and_no_snapshot_or_alert():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1", status="DEGRADED", score=55.0)
    out = analyzer(timeframes=("H1",)).run_cycle()
    assert out["results"][iid("BITCOIN")]["H1"] == ca.QUALITY_REJECTED
    assert crypto_store.get_stream(iid("BITCOIN"), "H1")["latest_snapshot_id"] is None
    assert crypto_store.events(instrument_id=iid("BITCOIN"), kind="DATA_QUALITY_REJECTED")
    assert alerts.feed(instrument_id=iid("BITCOIN"), active_only=False)["total"] == 0


def test_stale_data_is_analysed_but_not_actionable_and_raises_no_alerts():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1", n=400, status="STALE", score=30.0)
    an = analyzer(timeframes=("H1",))
    an.run_cycle()
    put_stream("BITCOIN", "H1", n=430, status="STALE", score=30.0, end=END + 30 * 3600)
    an.run_cycle()
    st = crypto_store.get_stream(iid("BITCOIN"), "H1")
    assert st["status"] in (ca.NOT_ACTIONABLE, ca.UNCHANGED) and not st["actionable"]
    assert alerts.feed(instrument_id=iid("BITCOIN"), active_only=False)["total"] == 0
    assert crypto_store.events(instrument_id=iid("BITCOIN"), kind="ALERTS_SUPPRESSED")


def test_no_data_and_selection_required_streams_are_not_analysed():
    register({"BITCOIN": UNIVERSE["BITCOIN"], "ETHUSD.m": UNIVERSE["ETHUSD.m"]})
    put_stream("BITCOIN", "H1", bars=[], status="NO_DATA", score=0.0)
    put_stream("ETHUSD.m", "H1", bars=[], status="SELECTION_REQUIRED", score=None)
    out = analyzer(timeframes=("H1", "M5")).run_cycle()
    assert out["results"][iid("BITCOIN")] == {"H1": ca.DATA_UNAVAILABLE, "M5": ca.DATA_UNAVAILABLE}
    assert out["results"][iid("ETHUSD.m")]["H1"] == ca.NOT_ANALYSED


def test_hidden_disabled_and_unconfirmed_instruments_are_not_analysed():
    register()
    populate(tfs=("H1",))
    registry.set_flags(iid("BITCOIN"), analysis=False, paper=None)
    out = analyzer(timeframes=("H1",)).run_cycle()
    assert out["results"][iid("BITCOIN")]["H1"] == ca.NOT_ANALYSED
    assert "disabled" in crypto_store.get_stream(iid("BITCOIN"), "H1")["reason"]
    assert out["results"][iid("ETHUSD.m")]["H1"] == ca.ANALYSED


# ---------------- duplicates, reproducibility, look-ahead ----------------

def test_no_duplicate_snapshot_or_alert_when_nothing_changed():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1")
    an = analyzer(timeframes=("H1",))
    an.run_cycle()
    n_snap = len(crypto_store.snapshot_history(iid("BITCOIN"), "H1"))
    n_alert = alerts.feed(instrument_id=iid("BITCOIN"), active_only=False)["total"]
    for _ in range(3):
        out = an.run_cycle()
        assert out["results"][iid("BITCOIN")]["H1"] == ca.UNCHANGED
    assert len(crypto_store.snapshot_history(iid("BITCOIN"), "H1")) == n_snap == 1
    assert alerts.feed(instrument_id=iid("BITCOIN"), active_only=False)["total"] == n_alert


def test_new_bars_update_history_and_alerts_are_deduplicated_by_instrument():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    an = analyzer(timeframes=("H1",))
    for step in range(0, 120, 6):
        put_stream("BITCOIN", "H1", n=300 + step, end=END + step * 3600)
        an.run_cycle()
    hist = crypto_store.snapshot_history(iid("BITCOIN"), "H1", 500)
    assert len(hist) >= 2
    assert len({h["snapshot_id"] for h in hist}) == len(hist)
    feed = alerts.feed(instrument_id=iid("BITCOIN"), active_only=False, limit=1000)
    keys = [a["alert_key"] for a in feed["items"]]
    assert len(keys) == len(set(keys))
    assert all(a["instrument_id"] == iid("BITCOIN") and a["symbol"] == "BITCOIN" for a in feed["items"])
    with store.read() as c:
        n = c.execute("SELECT COUNT(*) FROM ew_alerts WHERE instrument_id IS NULL").fetchone()[0]
    assert n == 0


def test_analysis_is_reproducible_for_the_same_candles(tmp_path, monkeypatch):
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H4")
    analyzer(timeframes=("H4",)).run_cycle()
    first = crypto_store.get_stream(iid("BITCOIN"), "H4")
    monkeypatch.setenv(store.DB_ENV_VAR, str(tmp_path / "elliott2.db"))
    analyzer(timeframes=("H4",)).run_cycle()
    second = crypto_store.get_stream(iid("BITCOIN"), "H4")
    assert first["latest_snapshot_id"] == second["latest_snapshot_id"]
    assert first["analysis_digest"] == second["analysis_digest"]


def test_future_candles_never_change_a_past_analysis():
    """No look-ahead: the analysis at T is identical whether or not later candles exist elsewhere."""
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    full = make_bars(95000.0, 0.01, 2, "H1", 600)
    put_stream("BITCOIN", "H1", bars=full[:450])
    analyzer(timeframes=("H1",), window_bars=300, anchor_step_bars=150).run_cycle()
    past = crypto_store.get_stream(iid("BITCOIN"), "H1")
    snap = crypto_store.get_snapshot(past["latest_snapshot_id"])
    assert snap["source_end"] <= snap["knowledge_time"]
    assert snap["knowledge_time"] == full[449]["time"] + 3600
    assert all(b["t"] <= full[449]["time"] for b in snap["chart"]["bars"])
    # Replaying the same past with later candles present in another DB yields the same snapshot id.
    from services.elliott_wave.engine import AnalysisEngine
    from services.elliott_wave.records import Bar, StreamKey
    inst = registry.get_instrument(iid("BITCOIN"))
    window = [b for b in full if b["time"] >= past["window_start"]]
    bars = [Bar(i, b["time"], b["open"], b["high"], b["low"], b["close"], tick_volume=100, spread_points=30,
                available_at=b["time"] + 3600) for i, b in enumerate(window)]
    spec = ca.InstrumentSpec(symbol="BITCOIN", tick=0.01, point=inst["contract"].get("point"),
                             digits=inst["contract"].get("digits"), broker="CRYPTO", contract_version=iid("BITCOIN"),
                             category="CRYPTO")
    replay = AnalysisEngine().analyse(StreamKey("CRYPTO", "BITCOIN", "H1", "BID", iid("BITCOIN")), spec, bars,
                                      as_of=full[449]["time"] + 3600, timeframe_seconds=3600,
                                      source_kind="SYNTHETIC_TEST", quality=snap["quality"])
    a = {p: (v["primary"] or {}).get("id") for p, v in snap["profiles"].items()}
    b = {p: (v["primary"] or {}).get("id") for p, v in replay["profiles"].items()}
    assert a == b


def test_anchored_window_moves_only_in_steps():
    times = list(range(0, 3600 * 1000, 3600))
    starts = {ca.anchored_window(times[:n], 3600, 500, 250) for n in range(760, 1000)}
    assert len(starts) <= 2
    assert ca.anchored_window(times[:300], 3600, 500, 250) == 0


# ---------------- higher-timeframe context and conflicts ----------------

def test_higher_timeframe_context_is_same_instrument_and_known_at_decision_time(monkeypatch):
    register({"BITCOIN": UNIVERSE["BITCOIN"], "ETHUSD.m": UNIVERSE["ETHUSD.m"]})
    populate(symbols=("BITCOIN", "ETHUSD.m"), tfs=("D1", "H4", "H1"))
    an = analyzer(timeframes=("D1", "H4", "H1"))
    seen = []
    real = an.engine.analyse

    def spy(key, spec, bars, **kw):
        for snap in (kw.get("higher_snapshots") or {}).values():
            seen.append((key.symbol, key.timeframe, snap["stream"]["symbol"], snap["stream"]["instrument_id"],
                         snap["knowledge_time"], kw["as_of"]))
        return real(key, spec, bars, **kw)

    monkeypatch.setattr(an.engine, "analyse", spy)
    an.run_cycle()
    assert seen
    for sym, tf, hsym, hiid, hk, as_of in seen:
        assert hsym == sym and hiid == iid(sym) and hk <= as_of


def test_mtf_summary_records_conflicts_without_forcing_alignment():
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "D1", n=300, phase=0.0)
    put_stream("BITCOIN", "H1", n=400, phase=3.1)
    put_stream("BITCOIN", "M5", n=400, phase=1.0)
    analyzer(timeframes=("D1", "H1", "M5")).run_cycle()
    m = ca.mtf_summary(iid("BITCOIN"))
    assert [f["timeframe"] for f in m["frames"]] == list(ALL_TF)
    directed = [f for f in m["frames"] if f["direction"]]
    dirs = {f["direction"] for f in directed}
    assert m["aligned"] == (len(dirs) == 1)
    if len(dirs) > 1:
        assert m["conflicts"] and all(c["higher_direction"] != c["lower_direction"] for c in m["conflicts"])
    for f in directed:
        assert f["structure"] in ("CONFIRMED", "PROVISIONAL") and f["candle_time"]


# ---------------- lifecycle: removal and re-addition ----------------

def test_removed_instrument_keeps_history_and_resumes_on_readdition():
    register()
    populate(tfs=("H1",))
    an = analyzer(timeframes=("H1",))
    an.run_cycle()
    before = crypto_store.get_stream(iid("ETHUSD.m"), "H1")["latest_snapshot_id"]
    register({k: v for k, v in UNIVERSE.items() if k != "ETHUSD.m"})
    out = an.run_cycle()
    assert out["results"][iid("ETHUSD.m")]["H1"] == ca.NOT_ANALYSED
    st = crypto_store.get_stream(iid("ETHUSD.m"), "H1")
    assert st["latest_snapshot_id"] == before and crypto_store.get_snapshot(before)
    assert crypto_store.events(instrument_id=iid("ETHUSD.m"), kind="ANALYSIS_STOPPED")
    register()
    put_stream("ETHUSD.m", "H1", n=420, end=END + 20 * 3600)
    out = an.run_cycle()
    assert out["results"][iid("ETHUSD.m")]["H1"] in (ca.ANALYSED, ca.UNCHANGED)
    assert crypto_store.events(instrument_id=iid("ETHUSD.m"), kind="ANALYSIS_RESUMED")
    assert len(crypto_store.snapshot_history(iid("ETHUSD.m"), "H1")) >= 1


# ---------------- invalidation and scenario updates ----------------

def test_scenario_invalidation_is_recorded_per_instrument():
    register({"BITCOIN": UNIVERSE["BITCOIN"], "#LTCUSD": UNIVERSE["#LTCUSD"]})
    an = analyzer(timeframes=("H1",))
    put_stream("#LTCUSD", "H1")
    base = make_bars(95000.0, 0.01, 2, "H1", 400)
    put_stream("BITCOIN", "H1", bars=base)
    an.run_cycle()
    # A violent move through every level: counts are invalidated and scenarios updated on BITCOIN only.
    crash = []
    t, last = base[-1]["time"], base[-1]["close"]
    for k in range(1, 40):
        o = last * (1 - 0.01 * (k - 1)) if k > 1 else last
        c = last * (1 - 0.01 * k)
        crash.append({"time": t + k * 3600, "open": round(o, 2), "high": round(o * 1.001, 2),
                      "low": round(c * 0.999, 2), "close": round(c, 2), "tick_volume": 100, "spread": 30})
    put_stream("BITCOIN", "H1", bars=base + crash)
    an.run_cycle()
    assert len(crypto_store.snapshot_history(iid("BITCOIN"), "H1")) == 2
    latest = crypto_store.get_snapshot(crypto_store.get_stream(iid("BITCOIN"), "H1")["latest_snapshot_id"])
    assert all(latest["profiles"][p]["invalidated"] for p in latest["profiles"])
    updates = [e for e in crypto_store.events(instrument_id=iid("BITCOIN"), kind="SCENARIO_UPDATE")
               if e["detail"]["snapshot_id"] == latest["snapshot_id"]]
    assert len(updates) == 1
    prof = updates[0]["detail"]["profiles"]
    assert any(d["counts_invalidated"] for d in prof.values())
    assert all(c["rule_id"] for d in prof.values() for c in d["counts_invalidated"])
    assert any(d["retired"] and d["created"] for d in prof.values())
    # Every stored scenario revision belongs to BITCOIN; LTC history is untouched.
    assert len(crypto_store.scenarios(iid("BITCOIN"), "H1", limit=2000)) > 6
    assert len(crypto_store.snapshot_history(iid("#LTCUSD"), "H1")) == 1
    assert not [e for e in crypto_store.events(instrument_id=iid("#LTCUSD"), kind="SCENARIO_UPDATE")
                if e["detail"]["snapshot_id"] == latest["snapshot_id"]]


# ---------------- end-to-end with the Slice 2 data engine ----------------

def test_end_to_end_from_the_data_engine_store():
    from services.crypto_data.engine import CryptoDataEngine, DataEngineConfig
    from synthetic_market import SyntheticSource

    class Swingy(SyntheticInstrument):
        def price(self, t):
            k = t / 3600.0
            return round(round(wave_price(self.base, k) / self.tick) * self.tick, self.digits)

    insts = {"BITCOIN": Swingy("BITCOIN", 95000.0, 0.01, 2), "ETHUSD.m": Swingy("ETHUSD.m", 3400.0, 0.01, 2)}
    registry.sync_discovery({"ok": True, "complete": True,
                             "symbols": [registry_meta(n, i) for n, i in insts.items()]})
    clock = Clock(END + 30)
    cfg = DataEngineConfig(history_bars={"M1": 300, "M5": 300, "M15": 300, "M30": 300, "H1": 600, "H4": 300,
                                         "D1": 200})
    CryptoDataEngine(SyntheticSource(insts, clock), cfg, clock=clock).run_cycle()
    out = CryptoElliottAnalyzer(config=CryptoAnalysisConfig(source_kind="SYNTHETIC_TEST"), clock=clock).run_cycle()
    for s in insts:
        res = out["results"][iid(s)]
        assert res["H1"] == ca.ANALYSED, (s, res, data_store.get_stream(iid(s), "H1")["status"])
        assert set(res) == set(ALL_TF)


# ---------------- API (read-only, never creates databases) ----------------

def client():
    from api_crypto_analysis import router
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_api_reads_are_get_only_and_create_no_database(tmp_path):
    from api_crypto_analysis import router
    assert {m for r in router.routes for m in r.methods} == {"GET"}
    c = client()
    assert c.get("/api/v1/crypto/analysis/overview").json()["total"] == 0
    assert c.get("/api/v1/crypto/analysis/scanner").json()["total"] == 0
    assert c.get("/api/v1/crypto/analysis/CRY-0000000000000000").status_code == 404
    for name in ("registry.db", "data.db", "elliott.db"):
        assert not (tmp_path / name).exists(), name


def test_api_overview_scanner_detail_and_history():
    register()
    populate(tfs=("H4", "H1"))
    analyzer(timeframes=("H4", "H1")).run_cycle()
    c = client()
    ov = c.get("/api/v1/crypto/analysis/overview").json()
    assert ov["total"] == 3
    row = next(i for i in ov["items"] if i["symbol"] == "BITCOIN")
    assert row["instrument_id"] == iid("BITCOIN") and row["latest_candle"]["timeframe"] == "H1"
    assert row["latest_scenario"]["status"] == ca.ANALYSED
    sc = c.get("/api/v1/crypto/analysis/scanner", params={"timeframe": "H4", "search": "eth"}).json()
    assert sc["total"] == 1 and sc["items"][0]["symbol"] == "ETHUSD.m"
    assert c.get("/api/v1/crypto/analysis/scanner", params={"timeframe": "W1"}).status_code == 422
    d = c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}").json()
    assert {a["timeframe"] for a in d["analysis"]} == {"H4", "H1"}
    assert all(a["instrument_id"] == iid("BITCOIN") for a in d["analysis"])
    assert d["mtf"]["instrument_id"] == iid("BITCOIN")
    snap = c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/H1/snapshot").json()
    assert snap["crypto"]["symbol"] == "BITCOIN"
    assert c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/M1/snapshot").status_code == 404
    assert len(c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/H1/history").json()["items"]) == 1
    scen = c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/scenarios", params={"timeframe": "H1"}).json()
    assert scen["items"] and all(s["instrument_id"] == iid("BITCOIN") for s in scen["items"])
    assert c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/alerts").status_code == 200
    assert c.get(f"/api/v1/crypto/analysis/{iid('BITCOIN')}/events").status_code == 200


def test_api_is_disabled_with_the_elliott_feature_flag(monkeypatch):
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_WAVE", "0")
    assert client().get("/api/v1/crypto/analysis/overview").status_code == 503


# ---------------- runner guards ----------------

def test_runner_is_disabled_by_default(monkeypatch, tmp_path):
    from services.elliott_wave import run_crypto_analysis as run
    monkeypatch.delenv(run.ENABLE_ENV_VAR, raising=False)
    assert run.main(["--once"]) == 2
    assert not (tmp_path / "elliott.db").exists()


def test_runner_runs_one_cycle_when_enabled_without_touching_mt5(monkeypatch):
    import sys
    from services.elliott_wave import run_crypto_analysis as run
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1")
    monkeypatch.setenv(run.ENABLE_ENV_VAR, "1")
    before = {m for m in sys.modules if "mt5" in m.lower() or m.lower().startswith("metatrader")}
    assert run.main(["--once", "--source-kind", "SYNTHETIC_TEST"]) == 0
    after = {m for m in sys.modules if "mt5" in m.lower() or m.lower().startswith("metatrader")}
    assert after == before
    assert crypto_store.get_stream(iid("BITCOIN"), "H1")["status"] == ca.ANALYSED


def test_config_rejects_unknown_timeframes_and_source_kinds():
    with pytest.raises(ValueError):
        CryptoAnalysisConfig(timeframes=("W1",))
    with pytest.raises(ValueError):
        CryptoAnalysisConfig(source_kind="LIVE_GUESS")


def test_full_cycle_with_data_never_builds_a_port_gateway_or_collector(monkeypatch):
    from services.crypto_data import engine as data_engine
    from services.crypto_data import sources
    from services.elliott_wave import mt5_isolation, mt5_port

    register()
    populate(tfs=ALL_TF, n=200)

    def tripwire(*a, **k):
        raise AssertionError("analysis must not build an MT5 port, gateway or data collector")

    for cls in (mt5_port.ReadOnlyMT5Port, mt5_isolation.IsolatedMT5Gateway, sources.PortSource,
                data_engine.CryptoDataEngine):
        monkeypatch.setattr(cls, "__init__", tripwire)
    out = analyzer().run_cycle()
    assert out["streams_by_status"].get(ca.ERROR, 0) == 0
    assert out["streams_by_status"].get(ca.ANALYSED, 0) >= 15


def test_crypto_analysis_uses_the_unchanged_engine_rulebooks_and_profiles():
    """Same engine, same rulebook manifests, same profile versions and config digest as a direct call:
    the U-1..U-11 decisions (tested in tests/elliott_wave/test_source_remediation.py and
    test_remediation_features.py) therefore apply unchanged to every crypto instrument."""
    from services.elliott_wave import ENGINE_VERSION
    from services.elliott_wave.engine import AnalysisEngine
    from services.elliott_wave.manifest import verify_rulebook
    from services.elliott_wave.records import Bar, StreamKey

    assert not verify_rulebook(), verify_rulebook()
    register({"BITCOIN": UNIVERSE["BITCOIN"]})
    put_stream("BITCOIN", "H1")
    analyzer(timeframes=("H1",)).run_cycle()
    snap = crypto_store.get_snapshot(crypto_store.get_stream(iid("BITCOIN"), "H1")["latest_snapshot_id"])
    bars = [Bar(i, t, 1.0 + i % 5, 2.0 + i % 5, 0.5 + i % 5, 1.5 + i % 5, available_at=t + 3600)
            for i, t in enumerate(range(0, 3600 * 200, 3600))]
    direct = AnalysisEngine().analyse(StreamKey("MT5", "NAS100", "H1"), ca.InstrumentSpec("NAS100", 0.01), bars,
                                      as_of=bars[-1].available_at, timeframe_seconds=3600,
                                      source_kind="SYNTHETIC_TEST")
    assert snap["engine_version"] == direct["engine_version"] == ENGINE_VERSION
    for key in ("manifests", "config_digest", "schema_version"):
        if key in direct:
            assert snap[key] == direct[key], key
    assert {p: v["version"] for p, v in snap["profiles"].items()} == \
        {p: v["version"] for p, v in direct["profiles"].items()}
    assert set(snap["profiles"]) == {"CLASSIC_PROFILE", "MODERN_PROFILE"}


def test_main_app_mounts_the_analysis_router_with_no_write_surface(monkeypatch):
    """Authorization: the analysis API is read-only, so no route needs (or accepts) the write key; every
    mutating verb is refused by the real application, with or without a key configured."""
    monkeypatch.setenv("TRADEPILOT_API_KEY", "test-key-not-a-secret")
    from api_crypto_analysis import router
    from main import app
    assert len(router.routes) >= 10 and {m for r in router.routes for m in r.methods} == {"GET"}
    c = TestClient(app)
    missing = c.get("/api/v1/crypto/analysis/CRY-0000000000000000")
    assert missing.status_code == 404 and missing.json()["detail"].startswith("Unknown instrument")   # mounted
    for verb in ("post", "put", "patch", "delete"):
        r = getattr(c, verb)("/api/v1/crypto/analysis/overview", headers={"X-API-Key": "test-key-not-a-secret"})
        assert r.status_code == 405, (verb, r.status_code)
    assert c.get("/api/v1/crypto/analysis/overview").status_code == 200


def test_existing_schema_2_elliott_database_upgrades_additively(tmp_path, monkeypatch):
    """Migration safety: a schema-2 file (no ew_ci_* tables, no ew_alerts.instrument_id) gains them on the
    first connection; existing rows are untouched and the version history records 2 then 3."""
    import sqlite3
    legacy = tmp_path / "legacy_elliott.db"
    old_schema = store.SCHEMA.split("-- Schema 3:")[0]
    old_alert_cols = [m for m in store.MIGRATIONS if m[1] != "instrument_id"]
    conn = sqlite3.connect(legacy)
    conn.executescript(old_schema)
    conn.executescript(store.AUDIT_SCHEMA)
    for table, column, ddl in old_alert_cols:
        if column not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")
    conn.execute("INSERT INTO ew_schema VALUES (2, '2026-12-01T00:00:00+00:00')")
    conn.execute("INSERT INTO ew_alerts (alert_key, condition_key, category, severity, symbol, condition, title, message, "
                 "created_at) VALUES ('k1', 'c1', 'SCENARIO', 'info', 'NAS100', 'x', 'legacy alert', 'm', '2026-12-01')")
    conn.commit()
    assert "instrument_id" not in {r[1] for r in conn.execute("PRAGMA table_info(ew_alerts)")}
    conn.close()
    monkeypatch.setenv(store.DB_ENV_VAR, str(legacy))
    with store.connect() as c:
        tables = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        cols = {r[1] for r in c.execute("PRAGMA table_info(ew_alerts)")}
        versions = [r[0] for r in c.execute("SELECT version FROM ew_schema ORDER BY version")]
        legacy_row = c.execute("SELECT symbol, title, instrument_id FROM ew_alerts WHERE alert_key='k1'").fetchone()
    assert {"ew_ci_streams", "ew_ci_snapshots", "ew_ci_scenarios", "ew_ci_events"} <= tables
    assert "instrument_id" in cols and versions == [2, store.SCHEMA_VERSION] and store.SCHEMA_VERSION == 3
    assert tuple(legacy_row) == ("NAS100", "legacy alert", None)
