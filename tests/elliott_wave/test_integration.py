"""
Scanner, MT5 port, store, alerts and API against the in-memory FakeMT5 (SYNTHETIC).
No real terminal is touched (conftest blocks MetaTrader5 initialize/login/order calls).
"""

import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from services.elliott_wave import alerts, mt5_port, scanner, store
from services.elliott_wave.mt5_port import ForbiddenCallError, ReadOnlyMT5Port
from services.elliott_wave.scanner import Scanner, ScannerConfig
from services.mt5_gateway import MT5Gateway

from fake_mt5 import FakeMT5, make_symbol
from synthetic import bars_through, nested_impulse

H1, H4 = 16385, 16388
FORBIDDEN = ("order_send", "order_check", "positions_get", "orders_get", "initialize", "login", "account_info")


class SpyFake(FakeMT5):
    """Records every attribute access to forbidden functions, including indirect calls."""

    def __init__(self):
        super().__init__()
        self.forbidden_hits = []

    def __getattribute__(self, name):
        if name in FORBIDDEN:
            object.__getattribute__(self, "forbidden_hits").append(name)
        return object.__getattribute__(self, name)


def _rates(fake, symbol, tf_value, seconds, points, tick=0.01, seed=1):
    bars = bars_through(points, bars_per_leg=6, seed=seed, tick=tick)
    end = (int(time.time()) // seconds) * seconds
    start = end - (len(bars) - 1) * seconds
    fake.set_rates(symbol, tf_value, [(start + i * seconds, b.open, b.high, b.low, b.close, 100)
                                      for i, b in enumerate(bars)])


@pytest.fixture
def fake():
    f = SpyFake()
    path = nested_impulse(100, 200, 2) + [170, 185, 150]
    for sym in ("EURUSD", "USTEC", "AAPL"):
        _rates(f, sym, H1, 3600, path)
        _rates(f, sym, H4, 14400, path)
    _rates(f, "US30", H1, 3600, [100, 101], seed=2)   # insufficient history on H1
    return f


@pytest.fixture
def sc(fake):
    gw = MT5Gateway(client=fake, offset_provider=lambda: 2.0)
    port = ReadOnlyMT5Port(gw, allow_symbol_select=False)
    cfg = ScannerConfig(timeframes=("H4", "H1"), history_bars=400, min_bars=100, batch_size=2,
                        hidden_symbol_history=True)  # these fakes keep every symbol outside Market Watch
    s = Scanner(port=port, config=cfg)
    yield s
    s.stop()


def test_full_universe_discovery_including_symbols_outside_market_watch(sc, fake):
    assert all(not s.visible for s in fake.symbols.values())     # none are in Market Watch
    out = sc.discover()
    assert out["ok"] and out["received"] == 4 and out["complete"]
    names = {i["symbol"] for i in store.list_instruments()["items"]}
    assert names == set(fake.symbols)
    assert ("symbol_select", "EURUSD") not in fake.calls          # no selection side effect


def test_full_scan_states_fault_isolation_and_coverage(sc, fake):
    original = fake.copy_rates_from_pos

    def flaky(symbol, *a):
        if symbol == "USTEC":
            raise RuntimeError("terminal hiccup")
        return original(symbol, *a)

    fake.copy_rates_from_pos = flaky
    result = sc.run_full()
    assert result["ok"] and result["batches"] == 2               # batch_size 2 over 4 symbols: resumable cursor
    states = {i["symbol"]: i["state"] for i in store.list_instruments()["items"]}
    assert states["USTEC"] == "ERROR"                            # isolated
    assert states["EURUSD"] == "ANALYSED" and states["AAPL"] == "ANALYSED"
    assert states["US30"] in ("SELECTION_REQUIRED", "INSUFFICIENT_HISTORY", "WAITING_FOR_HISTORY")
    cov = scanner.coverage()
    assert cov["total_discovered"] == 4 and cov["failed"] == 1 and cov["analysed"] == 2
    assert cov["coverage_pct"] == pytest.approx(50.0)
    assert set(cov["by_timeframe"]) <= {"H4", "H1"}
    assert fake.forbidden_hits == []


def test_snapshot_published_and_mtf_join(sc):
    sc.run_full()
    h1 = store.latest_snapshot("EURUSD", "H1")
    h4 = store.latest_snapshot("EURUSD", "H4")
    assert h1 and h4 and h1["source_kind"] == "MT5_LIVE" and h1["time_basis"] == "UTC"
    for prof in h1["profiles"].values():
        for link in prof["alignment_links"]:
            assert link["higher_timeframe"] in ("H4",)
    assert h4["knowledge_time"] <= h1["knowledge_time"] + 14400


def test_incremental_rescan_reuses_snapshot_without_new_bar(sc):
    sc.run_full()
    first = store.get_stream("MT5|EURUSD|H1|BID")["latest_snapshot_id"]
    sc.config.timeframes = ("H1",)
    sc.scan_symbol("EURUSD")
    assert store.get_stream("MT5|EURUSD|H1|BID")["latest_snapshot_id"] == first


def test_new_symbol_appears_and_removed_symbol_stays_visible(sc, fake):
    sc.discover()
    fake.symbols["XAUUSD"] = make_symbol("XAUUSD", path="Metals\\", digits=2, point=0.01, tick_size=0.01)
    fake.symbols.pop("US30")
    out = sc.discover()
    assert out["changes"]["new"] == ["XAUUSD"] and out["changes"]["removed"] == ["US30"]
    gone = store.get_instrument("US30")
    assert gone["state"] == "UNAVAILABLE" and gone["present"] == 0
    assert store.get_instrument("XAUUSD")["category"] == "METALS"
    feed = alerts.feed(category="DATA_HEALTH")
    assert any("universe changed" in a["title"] for a in feed["items"])


def test_ambiguous_aliases_are_reported_never_merged(sc, fake):
    fake.symbols["EURUSD.m"] = make_symbol("EURUSD.m")
    sc.discover()
    conflicts = store.get_setting("alias_conflicts")
    assert ["EURUSD", "EURUSD.m"] in conflicts.values()
    assert store.get_instrument("EURUSD") and store.get_instrument("EURUSD.m")


def test_stale_quote_is_market_closed(sc, fake):
    sc.discover()
    fake.tick_age["EURUSD"] = 10 * 3600
    assert sc.scan_symbol("EURUSD")["state"] == "MARKET_CLOSED"
    fake.quotes.pop("AAPL")
    assert sc.scan_symbol("AAPL")["state"] == "NO_LIVE_QUOTE"


def test_exclusion_and_category_filters(sc, fake):
    sc.config.exclude = ("US*",)
    sc.discover()
    assert store.get_instrument("USTEC")["state"] == "EXCLUDED"
    assert sc.scan_symbol("USTEC")["state"] == "EXCLUDED"


# ---------------------------------------------------------------- port safety

@pytest.mark.parametrize("name", ["order_send", "order_check", "positions_get", "orders_get", "initialize",
                                  "account_info", "shutdown", "login", "something_new"])
def test_port_blocks_forbidden_and_unknown_calls(name, fake):
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0))
    with pytest.raises(ForbiddenCallError):
        port._call(name)
    assert fake.forbidden_hits == []


def test_symbol_select_gated(fake):
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0), allow_symbol_select=False)
    with pytest.raises(ForbiddenCallError):
        port.select("EURUSD")
    allowed = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0), allow_symbol_select=True)
    assert allowed.select("EURUSD") is True


def test_disconnected_terminal_never_initialised_by_port(fake):
    fake.connected = False
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0))
    assert port.status()["state"] == "DISCONNECTED"
    assert "initialize" not in fake.calls and fake.forbidden_hits == []


def test_timeframe_resolution_w1_mn1_and_unverified(fake):
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0))
    r = port.resolve_timeframe("MN1")
    assert r["supported"] and r["value"] == 49153 and r["verified"] is False
    fake.TIMEFRAME_W1 = 32769
    assert port.resolve_timeframe("W1")["verified"] is True
    assert port.resolve_timeframe("M2")["supported"] is False


def test_rates_drop_forming_bar_and_convert_server_time(fake):
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0))
    r = port.rates("EURUSD", "H1", 50)
    assert r.forming is not None and not r.forming.final and len(r.bars) == 49
    assert r.time_basis == "UTC" and r.bars[-1].time % 3600 == 0
    assert r.bars[-1].time < time.time()
    no_offset = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: None)).rates("EURUSD", "H1", 50)
    assert no_offset.time_basis == "BROKER_SERVER_CLOCK"


def test_quality_separates_weekend_closures_from_gaps():
    from services.elliott_wave.records import Bar

    fri = 1_766_102_400            # 2025-12-19 00:00 UTC, a Friday
    day = 86400
    times = [fri - day, fri, fri + 3 * day, fri + 4 * day, fri + 6 * day]   # Thu, Fri, Mon, Tue, Thu (Wed missing)
    bars = [Bar(i, t, 1, 2, 0.5, 1.5) for i, t in enumerate(times)]
    q = mt5_port.quality_report(mt5_port.RatesResult("X", "D1", bars, None, 5, 5, "UTC"))
    assert q["weekend_closures"] == 1 and q["gaps"] == 1 and q["gap_sample"][0]["missing_bars"] == 1


def test_error_classification_redacts_numbers():
    e = mt5_port.classify_error((-10004, "No IPC connection for account 12345678"))
    assert e["class"] == "IPC_NO_CONNECTION" and e["transient"] and "12345678" not in e["message"]


@pytest.mark.parametrize("meta,cat", [
    ({"name": "EURUSD", "path": "Forex\\EURUSD", "trade_calc_mode": 0}, "FX"),
    ({"name": "XAUUSD", "path": "Metals\\XAUUSD"}, "METALS"),
    ({"name": "BTCUSD", "path": "Crypto\\BTCUSD"}, "CRYPTO"),
    ({"name": "AAPL", "path": "Nasdaq\\AAPL", "trade_calc_mode": 32}, "EQUITIES"),
    ({"name": "SPY", "path": "NYSE\\SPY", "trade_calc_mode": 32, "description": "SPDR S&P 500 ETF"}, "ETFS"),
    ({"name": "ESZ6", "path": "CME\\ESZ6", "expiration_time": 1800000000}, "FUTURES"),
    ({"name": "US30", "path": "Indices\\US30", "trade_calc_mode": 2}, "INDICES"),
    ({"name": "UKOIL", "path": "Energies\\UKOIL"}, "ENERGY"),
    ({"name": "XYZ", "path": "Misc\\XYZ"}, "UNKNOWN"),
])
def test_symbol_classification(meta, cat):
    assert mt5_port.classify_symbol(meta)["category"] == cat


# ---------------------------------------------------------------- store invariants

def test_store_refuses_market_and_trading_databases(monkeypatch, tmp_path):
    monkeypatch.setenv(store.DB_ENV_VAR, str(tmp_path / "tradepilot.db"))
    with pytest.raises(RuntimeError):
        with store.connect():
            pass
    monkeypatch.setenv(store.DB_ENV_VAR, str(tmp_path / "trading.db"))
    with pytest.raises(RuntimeError):
        with store.connect():
            pass


def test_snapshots_and_scenario_revisions_are_immutable(sc):
    sc.run_full()
    sid = store.get_stream("MT5|EURUSD|H1|BID")["latest_snapshot_id"]
    with pytest.raises(sqlite3.IntegrityError):
        with store.connect() as c:
            c.execute("UPDATE ew_snapshots SET payload='{}' WHERE snapshot_id=?", (sid,))
    with pytest.raises(sqlite3.IntegrityError):
        with store.connect() as c:
            c.execute("DELETE FROM ew_scenarios")
    snap = store.get_snapshot(sid)
    assert store.save_snapshot("MT5|EURUSD|H1|BID", snap) is False      # idempotent


# ---------------------------------------------------------------- alerts

def _event(**over):
    e = alerts.data_event("DATA_HEALTH", "info", "Gap detected.", "Gap", symbol="EURUSD", timeframe="H1",
                          key_parts=("gap",))
    e.update(over)
    return e


def test_alert_dedupe_cooldown_and_escalation():
    first = alerts.emit(_event(snapshot_id="s1"))
    assert first["emitted"]
    assert alerts.emit(_event(snapshot_id="s1"))["reason"].startswith("Duplicate")
    folded = [alerts.emit(_event(snapshot_id=f"s{i}")) for i in range(2, 5)]
    assert all(not f["emitted"] for f in folded) and folded[-1]["repeat_count"] == 3
    item = alerts.feed()["items"][0]
    assert item["repeat_count"] == 3 and item["severity"] == "warning"


def test_preview_alerts_independently_disabled_and_labelled():
    alerts.set_prefs("global", {"preview_enabled": False})
    assert alerts.emit(_event(preview=True, condition_key="p1"))["reason"] == "Preview alerts disabled."
    alerts.set_prefs("global", {"preview_enabled": True})
    assert alerts.emit(_event(preview=True, condition_key="p2"))["emitted"]
    assert alerts.feed(include_preview=False)["total"] == 0


def test_symbol_scope_overrides_global_and_quiet_hours():
    alerts.set_prefs("symbol:EURUSD", {"enabled": False})
    assert not alerts.emit(_event(condition_key="x"))["emitted"]
    assert alerts.emit(_event(symbol="AAPL", condition_key="y"))["emitted"]
    with pytest.raises(ValueError):
        alerts.set_prefs("global", {"probability_threshold": 0.9})


def test_delivery_via_notification_service_idempotent_and_failure_retry():
    from services import notification_service

    alerts.emit(_event(condition_key="d1"))
    assert alerts.deliver_pending()["delivered"] == 1
    assert alerts.deliver_pending()["delivered"] == 0                # nothing re-sent after restart/retry
    notes = [n for n in notification_service.list_notifications() if n["kind"] == "elliott_wave"]
    assert len(notes) == 1 and notes[0]["data"]["symbol"] == "EURUSD"

    alerts.emit(_event(condition_key="d2"))

    def broken(_alert):
        raise ConnectionError("channel down")

    t = time.time()
    for i in range(alerts.MAX_ATTEMPTS):
        alerts.deliver_pending(publisher=broken, now=t + 10_000 * (i + 1))
    diag = alerts.delivery_diagnostics()
    assert diag["outbox"].get("FAILED") == 1 and "channel down" in diag["recent_problems"][0]["last_error"]
    assert diag["channels"]["email"] == "not configured"


def test_ack_snooze_resolve():
    a = alerts.emit(_event(condition_key="s"))["alert_id"]
    assert alerts.mark_read([a]) == 1
    assert alerts.acknowledge([a]) == 1
    assert alerts.snooze([a], 30) == 1
    assert alerts.feed()["total"] == 0                                # snoozed out of the feed
    assert alerts.resolve([a]) == 1
    with pytest.raises(ValueError):
        alerts.snooze([a], 0)


def test_scan_generates_formation_alerts(sc):
    """Phase 2: a first scan records formations as BASELINE (auditable), not as unread notifications."""
    sc.run_full()
    feed = alerts.feed(category="PATTERN_FORMATION", state="BASELINE")
    assert feed["total"] > 0 and all("Analysis only" in a["message"] for a in feed["items"])
    assert all(a["baseline"] == 1 and a["delivery_state"] == "BASELINE_NOT_SENT" for a in feed["items"])
    assert alerts.feed(category="PATTERN_FORMATION")["total"] == 0      # nothing active from the baseline


# ---------------------------------------------------------------- API

@pytest.fixture
def client(sc, monkeypatch):
    monkeypatch.setattr(scanner, "_scanner", sc)
    import main

    return TestClient(main.app)


def test_api_end_to_end(client, fake):
    r = client.get("/api/v1/elliott-wave/status")
    assert r.status_code == 200 and r.json()["mode"] == "ANALYSIS_ONLY" and r.json()["rulebook_problems"] == []
    r = client.post("/api/v1/elliott-wave/scanner/run", json={"full": True})
    assert r.status_code == 200 and r.json()["ok"]
    inst = client.get("/api/v1/elliott-wave/instruments").json()
    assert inst["total"] == 4
    res = client.get("/api/v1/elliott-wave/scanner/results", params={"timeframe": "H1"}).json()
    assert {row["symbol"] for row in res["items"]} >= {"EURUSD", "AAPL"}
    snap = client.get("/api/v1/elliott-wave/analysis/EURUSD/H1").json()
    assert snap["stream"]["symbol"] == "EURUSD" and "chart" in snap
    assert client.get("/api/v1/elliott-wave/analysis/EURUSD/M2").status_code == 422
    assert client.get("/api/v1/elliott-wave/analysis/NOPE/H1").status_code == 404
    mtf = client.get("/api/v1/elliott-wave/mtf/EURUSD").json()
    assert len(mtf["rows"]) == 9 and next(r for r in mtf["rows"] if r["timeframe"] == "D1")["state"] == "NOT_AVAILABLE"
    scen = client.get("/api/v1/elliott-wave/scenarios", params={"symbol": "EURUSD"}).json()
    if scen["items"]:
        sid = scen["items"][0]["scenario_id"]
        assert client.get(f"/api/v1/elliott-wave/scenarios/{sid}/revisions").status_code == 200
    feed = client.get("/api/v1/elliott-wave/alerts").json()
    assert feed["total"] > 0
    ids = [feed["items"][0]["id"]]
    assert client.post("/api/v1/elliott-wave/alerts/acknowledge", json={"ids": ids}).json()["updated"] == 1
    assert client.get("/api/v1/elliott-wave/diagnostics").status_code == 200
    assert client.get("/api/v1/elliott-wave/scanner/coverage").json()["total_discovered"] == 4
    assert fake.forbidden_hits == []


def test_api_config_validation(client):
    assert client.put("/api/v1/elliott-wave/scanner/config", json={"timeframes": ["H7"]}).status_code == 422
    ok = client.put("/api/v1/elliott-wave/scanner/config", json={"timeframes": ["D1", "H1"], "batch_size": 10})
    assert ok.status_code == 200 and ok.json()["timeframes"] == ["D1", "H1"]


def test_api_adhoc_synthetic(client):
    bars = bars_through(nested_impulse(100, 200, 2), bars_per_leg=6)
    body = {"symbol": "SYN", "timeframe": "H1", "tick_size": 0.01,
            "bars": [{"time": b.time, "open": b.open, "high": b.high, "low": b.low, "close": b.close} for b in bars]}
    r = client.post("/api/v1/elliott-wave/analysis/adhoc", json=body)
    assert r.status_code == 200 and r.json()["source_kind"] == "HISTORICAL_FIXTURE"


def test_api_write_protection(client, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_API_KEY", "test-key-not-secret")
    assert client.post("/api/v1/elliott-wave/scanner/run", json={}).status_code in (401, 403)
    assert client.get("/api/v1/elliott-wave/status").status_code == 200


def test_feature_off_switch(client, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_WAVE", "0")
    assert client.get("/api/v1/elliott-wave/status").status_code == 503
    assert scanner.scanner_enabled() is False
    assert client.get("/platform/status").status_code == 200        # other features unaffected


def test_scanner_opt_in_default_off(monkeypatch, sc):
    monkeypatch.delenv("TRADEPILOT_ELLIOTT_SCANNER", raising=False)
    assert sc.start() is False
