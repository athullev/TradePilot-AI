"""
Regression tests for defects found in the final audit of Slices 1-2 (synthetic data only):

1. Reads (API GETs) must not create the registry or data-engine database files.
2. An outage longer than the backfill cap must not leave a stream permanently DEGRADED: the
   unrecoverable stretch is a labelled history discontinuity, not missing data.
3. When collection stops (removal, hidden, ineligible) the instrument's streams must say so instead of
   keeping their last status; re-addition resumes them with an event.
4. Once enough quote samples exist, the spread baseline uses quotes (the measured quantity), not bar
   spreads, which MT5 may record differently.
5. The operator runner stops when an exact-path one-shot gateway is spent instead of looping.
Plus: registry write restrictions and the registry API's write surface.
"""
from datetime import datetime, timezone

import pytest

from services.crypto_data import store as data_store
from services.crypto_data.engine import CryptoDataEngine, DataEngineConfig, stream_score
from services.crypto_registry import registry
from services.crypto_registry import store as reg_store
from synthetic_market import SyntheticInstrument, SyntheticSource, registry_meta

WED_NOON = int(datetime(2026, 12, 16, 12, 0, 30, tzinfo=timezone.utc).timestamp())


@pytest.fixture(autouse=True)
def isolated_stores(tmp_path, monkeypatch):
    monkeypatch.setenv(reg_store.DB_ENV_VAR, str(tmp_path / "registry.db"))
    monkeypatch.setenv(data_store.DB_ENV_VAR, str(tmp_path / "data.db"))
    monkeypatch.delenv(registry.NAMESPACE_ENV_VAR, raising=False)
    reg_store.reset_cache()
    data_store.reset_cache()
    yield tmp_path
    reg_store.reset_cache()
    data_store.reset_cache()


class Clock:
    def __init__(self, t):
        self.t = t

    def __call__(self):
        return self.t


def cfg(**over):
    c = DataEngineConfig(history_bars={"M1": 300, "M5": 300, "M15": 300, "M30": 300, "H1": 1008, "H4": 300, "D1": 200})
    for k, v in over.items():
        setattr(c, k, v)
    return c


def iid(s):
    return registry.instrument_id("default", s)


def sync(*insts, extra=()):
    registry.sync_discovery({"ok": True, "complete": True,
                             "symbols": [registry_meta(i.symbol, i) for i in insts] + list(extra)})


# ---------------- 1. reads never create databases ----------------

def test_get_endpoints_do_not_create_database_files(isolated_stores):
    from fastapi.testclient import TestClient
    from main import app

    client = TestClient(app)
    for path in ("/api/v1/crypto/instruments", "/api/v1/crypto/instruments/summary", "/api/v1/crypto/instruments/events",
                 "/api/v1/crypto/data/health", "/api/v1/crypto/data/quality", "/api/v1/crypto/data/events"):
        r = client.get(path)
        assert r.status_code == 200, path
    assert client.get("/api/v1/crypto/instruments/CRY-X").status_code == 404
    assert client.get("/api/v1/crypto/data/CRY-X/health").status_code == 404
    assert not (isolated_stores / "registry.db").exists()
    assert not (isolated_stores / "data.db").exists()
    assert client.get("/api/v1/crypto/instruments").json()["total"] == 0
    assert client.get("/api/v1/crypto/data/health").json()["total"] == 0


def test_flag_update_on_a_missing_registry_does_not_create_it(isolated_stores):
    with pytest.raises(registry.RegistryError):
        registry.set_flags("CRY-X", analysis=True)
    assert not (isolated_stores / "registry.db").exists()


# ---------------- 2. long outages ----------------

def test_outage_longer_than_the_backfill_cap_is_a_labelled_discontinuity_not_missing_data():
    btc = SyntheticInstrument("BITCOIN", 95000.0, 0.01, 2)
    sync(btc)
    clock = Clock(WED_NOON)
    source = SyntheticSource({"BITCOIN": btc}, clock)
    engine = CryptoDataEngine(source, cfg(max_backfill_bars=600), clock=clock)
    engine.run_cycle()
    source.faults["BITCOIN"] = {"error": True}
    clock.t += 24 * 3600                                    # 1440 M1 bars: beyond the 600-bar cap
    engine.run_cycle()
    del source.faults["BITCOIN"]
    clock.t += 60
    engine.run_cycle()
    m1 = data_store.get_stream(iid("BITCOIN"), "M1")
    assert m1["status"] == "RECOVERED", m1["reasons"]
    assert m1["metrics"]["gaps"]["missing_bars"] == 0
    disc = m1["metrics"]["discontinuity"]
    assert disc["unrecovered_bars"] > 0 and disc["continuity_from"] > disc["last_bar_before"]
    assert "HISTORY_DISCONTINUITY" in {r["code"] for r in m1["reasons"]}
    assert data_store.events(iid("BITCOIN"), kind="HISTORY_DISCONTINUITY")
    clock.t += 60
    engine.run_cycle()
    m1 = data_store.get_stream(iid("BITCOIN"), "M1")
    assert m1["status"] == "HEALTHY" and m1["metrics"]["gaps"]["missing_bars"] == 0   # stays clean afterwards
    assert m1["metrics"]["discontinuity"]["continuity_from"] == disc["continuity_from"]
    h1 = data_store.get_stream(iid("BITCOIN"), "H1")
    assert h1["status"] in ("HEALTHY", "RECOVERED") and "discontinuity" not in h1["metrics"]  # 24 H1 bars fit


def test_genuine_missing_bars_after_a_discontinuity_are_still_detected():
    btc = SyntheticInstrument("BITCOIN", 95000.0, 0.01, 2)
    sync(btc)
    clock = Clock(WED_NOON)
    source = SyntheticSource({"BITCOIN": btc}, clock)
    engine = CryptoDataEngine(source, cfg(max_backfill_bars=600), clock=clock)
    engine.run_cycle()
    source.faults["BITCOIN"] = {"error": True}
    clock.t += 24 * 3600
    engine.run_cycle()
    source.faults["BITCOIN"] = {"drop": {(clock.t // 60) * 60 - 600 + 60 * k for k in range(3)}}
    clock.t += 60
    engine.run_cycle()
    m1 = data_store.get_stream(iid("BITCOIN"), "M1")
    assert m1["metrics"]["gaps"]["missing_bars"] == 3 and m1["status"] == "DEGRADED"


# ---------------- 3. stopped collection is visible on streams ----------------

def test_removed_instrument_streams_report_not_collected_and_resume_on_readdition():
    btc, eth = SyntheticInstrument("BITCOIN", 95000.0, 0.01, 2), SyntheticInstrument("ETHUSD.m", 3400.0, 0.01, 2)
    sync(btc, eth)
    clock = Clock(WED_NOON)
    source = SyntheticSource({"BITCOIN": btc, "ETHUSD.m": eth}, clock)
    engine = CryptoDataEngine(source, cfg(), clock=clock)
    engine.run_cycle()
    sync(eth)                                                     # BITCOIN removed by the broker
    clock.t += 3600
    engine.run_cycle()
    streams = {s["timeframe"]: s for s in data_store.streams(iid("BITCOIN"))}
    assert len(streams) == 7
    assert all(s["status"] == "NOT_COLLECTED" and s["score"] is None for s in streams.values())
    assert all(s["reasons"][0]["code"] == "INACTIVE" for s in streams.values())
    assert data_store.get_stream(iid("ETHUSD.m"), "M1")["status"] == "HEALTHY"
    sync(btc, eth)                                                # re-added: same instrument ID
    clock.t += 3600
    engine.run_cycle()
    m1 = data_store.get_stream(iid("BITCOIN"), "M1")
    assert m1["status"] == "HEALTHY", m1["reasons"]
    assert m1["metrics"]["gaps"]["missing_bars"] == 0             # the removal window was backfilled
    assert "COLLECTION_RESUMED" in {r["code"] for r in m1["reasons"]}
    assert data_store.events(iid("BITCOIN"), kind="COLLECTION_RESUMED")
    assert registry.get_instrument(iid("BITCOIN"))["active"] is True


def test_hidden_instrument_has_no_stream_rows_and_scores_none():
    sync(extra=[registry_meta("HIDDENCOIN", visible=False)])
    clock = Clock(WED_NOON)
    engine = CryptoDataEngine(SyntheticSource({}, clock), cfg(), clock=clock)
    engine.run_cycle()
    h = data_store.get_health(iid("HIDDENCOIN"))
    assert h["status"] == "SELECTION_REQUIRED" and h["score"] is None
    assert data_store.streams(iid("HIDDENCOIN")) == []
    assert stream_score("NOT_COLLECTED", {}) is None and stream_score("SELECTION_REQUIRED", {}) is None


# ---------------- 4. spread baseline ----------------

def test_quote_samples_become_the_spread_baseline_once_sufficient():
    # Bar spreads recorded at 10 points while quotes run at 30: a bar baseline would flag every quote.
    class LowBarSpread(SyntheticSource):
        def fetch_bars(self, symbol, timeframe, count):
            r = super().fetch_bars(symbol, timeframe, count)
            r.rows = [{**row, "spread": 10} for row in r.rows]
            return r

    coin = SyntheticInstrument("COIN", 50.0, 0.01, 2, spread_points=30)
    sync(coin)
    clock = Clock(WED_NOON)
    engine = CryptoDataEngine(LowBarSpread({"COIN": coin}, clock), cfg(spread_min_samples=3), clock=clock)
    seen = []
    for _ in range(6):
        engine.run_cycle()
        sp = data_store.get_health(iid("COIN"))["detail"]["spread"]
        seen.append((sp["status"], sp["baseline_source"]))
        clock.t += 60
    assert seen[-1] == ("OK", "recent quote samples")
    assert all(src == "recent quote samples" for _, src in seen[4:])


# ---------------- 5. runner and one-shot ----------------

def test_runner_stops_when_the_one_shot_gateway_is_spent(monkeypatch):
    from services.crypto_data import run

    calls = {"cycles": 0}

    class FakePort:
        def __init__(self, **kw):
            assert kw == {"allow_symbol_select": False}

        def isolation_health(self):
            return {"one_shot": {"max_worker_starts": 1, "attempts": 1}, "worker_pid_running": False}

    class FakeEngine:
        def __init__(self, source):
            pass

        def run_cycle(self):
            calls["cycles"] += 1
            return {"instruments": 0, "collected": 0, "by_status": {}}

    import services.elliott_wave.mt5_port as port_mod
    import services.elliott_wave.mt5_isolation as iso_mod
    import services.crypto_data.engine as eng_mod
    monkeypatch.setenv(run.ENABLE_ENV_VAR, "1")
    monkeypatch.setattr(port_mod, "ReadOnlyMT5Port", FakePort)
    monkeypatch.setattr(iso_mod, "close_shared_gateway", lambda: None)
    monkeypatch.setattr(eng_mod, "CryptoDataEngine", FakeEngine)
    monkeypatch.setattr(run.time, "sleep", lambda s: pytest.fail("must not loop on a spent one-shot gateway"))
    assert run.main(["--interval", "5"]) == 3
    assert calls["cycles"] == 1


@pytest.mark.parametrize("value", ["", "0", "false", "no", "off", "yes please", "2"])
def test_runner_activation_requires_exactly_an_enabling_value(monkeypatch, value):
    from services.crypto_data import run

    monkeypatch.setenv(run.ENABLE_ENV_VAR, value)
    assert run.enabled() is False


# ---------------- registry write restrictions and API write surface ----------------

def test_data_status_write_back_cannot_touch_classification_contract_or_flags():
    sync(extra=[registry_meta("BITCOIN")])
    before = registry.get_instrument(iid("BITCOIN"))
    assert registry.record_data_status(iid("BITCOIN"), ["H1", "BOGUS"], {"H1": "AVAILABLE"},
                                       {"status": "HEALTHY", "score": 99.0}) is True
    after = registry.get_instrument(iid("BITCOIN"))
    assert after["timeframes"]["verified"] == ["H1"]                    # unknown timeframe ignored
    for k in ("classification", "contract", "analysis_enabled", "paper_enabled", "demo_execution_enabled", "active",
              "symbol", "assets", "evidence", "selection_status"):
        assert after[k] == before[k]
    assert registry.record_data_status("CRY-NOPE", [], {}, {}) is False


def test_registry_api_write_surface_is_only_the_analysis_and_paper_flags():
    from api_crypto_registry import router as reg_router
    from api_crypto_data import router as data_router

    writes = [(r.path, sorted(r.methods)) for r in reg_router.routes if set(r.methods) - {"GET", "HEAD"}]
    assert writes == [("/api/v1/crypto/instruments/{instrument_id}/flags", ["PUT"])]
    assert {m for r in data_router.routes for m in r.methods} == {"GET"}


def test_discontinuity_survives_a_later_short_interruption():
    btc = SyntheticInstrument("BITCOIN", 95000.0, 0.01, 2)
    sync(btc)
    clock = Clock(WED_NOON)
    source = SyntheticSource({"BITCOIN": btc}, clock)
    engine = CryptoDataEngine(source, cfg(max_backfill_bars=600), clock=clock)
    engine.run_cycle()
    source.faults["BITCOIN"] = {"error": True}
    clock.t += 24 * 3600                                    # long outage -> discontinuity
    engine.run_cycle()
    del source.faults["BITCOIN"]
    clock.t += 60
    engine.run_cycle()
    marker = data_store.get_stream(iid("BITCOIN"), "M1")["metrics"]["discontinuity"]
    source.faults["BITCOIN"] = {"error": True}
    clock.t += 600                                          # short outage (NO_DATA rewrites the metrics)
    engine.run_cycle()
    assert data_store.get_stream(iid("BITCOIN"), "M1")["metrics"]["discontinuity"] == marker
    del source.faults["BITCOIN"]
    clock.t += 60
    engine.run_cycle()
    m1 = data_store.get_stream(iid("BITCOIN"), "M1")
    assert m1["status"] == "RECOVERED" and m1["metrics"]["gaps"]["missing_bars"] == 0, m1["reasons"]
