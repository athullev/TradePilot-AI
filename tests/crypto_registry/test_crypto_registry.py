"""
Crypto instrument registry (Slice 1): classification evidence, stable IDs, exact symbols, contract
storage, hidden symbols, change history, flags (demo locked), read API and the single shared
discovery pass. Synthetic metadata and FakeMT5 only: no terminal, no symbol_select.
"""
import sqlite3

import pytest

from services.crypto_registry import classification as cls
from services.crypto_registry import registry, store


@pytest.fixture(autouse=True)
def isolated_registry(tmp_path, monkeypatch):
    monkeypatch.setenv(store.DB_ENV_VAR, str(tmp_path / "crypto_registry.db"))
    monkeypatch.delenv(registry.NAMESPACE_ENV_VAR, raising=False)
    store.reset_cache()
    yield
    store.reset_cache()


def sym(name, path="Crypto\\", description="", calc=2, visible=True, **over):
    meta = {"name": name, "path": path + name, "description": description or name, "currency_base": "USD",
            "currency_profit": "USD", "currency_margin": "USD", "trade_calc_mode": calc, "trade_mode": 4,
            "trade_exemode": 2, "digits": 2, "point": 0.01, "trade_tick_size": 0.01, "trade_tick_value": 0.01,
            "trade_tick_value_profit": 0.01, "trade_tick_value_loss": 0.01, "trade_contract_size": 1.0,
            "volume_min": 0.01, "volume_max": 10.0, "volume_step": 0.01, "trade_stops_level": 0,
            "trade_freeze_level": 0, "expiration_time": 0, "spread": 3000, "spread_float": True,
            "visible": visible, "custom": False, "exchange": "", "isin": "", "basis": ""}
    meta.update(over)
    return meta


def discovery(*symbols, complete=True):
    return {"ok": True, "symbols": list(symbols), "received": len(symbols), "total_reported": len(symbols),
            "complete": complete}


def by_symbol():
    return {i["symbol"]: i for i in registry.list_instruments(limit=2000)["items"]}


# ---------------- classification ----------------

def test_broker_crypto_group_with_cfd_mode_is_confirmed():
    v = cls.classify(sym("BITCOIN", description="Bitcoin vs US Dollar"))
    assert v["status"] == cls.CONFIRMED
    assert any(e["kind"] == "BROKER_GROUP" and e["authoritative"] for e in v["evidence"])


@pytest.mark.parametrize("path", ["Crypto\\", "CFD\\Cryptocurrencies\\", "Digital Assets\\", "Crypto CFD/"])
def test_crypto_group_variants_are_authoritative(path):
    assert cls.classify(sym("XYZUSD", path=path, description="Some instrument"))["status"] == cls.CONFIRMED


def test_name_or_description_alone_is_only_probable():
    v = cls.classify(sym("BTCUSD.m", path="CFD\\", description="Bitcoin"))
    assert v["status"] == cls.PROBABLE
    assert all(not e["authoritative"] for e in v["evidence"] if e["kind"] == "HINT")


def test_forex_calc_mode_with_crypto_wording_is_a_conflict_never_crypto():
    v = cls.classify(sym("BTCEUR", path="Forex\\", description="Bitcoin vs Euro", calc=0))
    assert v["status"] == cls.CONFLICT
    assert "FOREX" in v["reason"]


def test_crypto_group_but_forex_calc_mode_is_a_conflict():
    assert cls.classify(sym("ETHUSD", calc=0))["status"] == cls.CONFLICT
    assert cls.classify(sym("ETHUSD", calc=5))["status"] == cls.CONFLICT


@pytest.mark.parametrize("calc", [1, 32, 33, 34, 37])
def test_exchange_and_futures_modes_conflict(calc):
    assert cls.classify(sym("BTC-FUT", calc=calc))["status"] == cls.CONFLICT


def test_crypto_wording_in_a_non_crypto_group_conflicts():
    v = cls.classify(sym("COIN", path="Stocks\\Nasdaq\\", description="Coinbase Global (crypto exchange)",
                         calc=32))
    assert v["status"] == cls.CONFLICT and "STOCKS" in v["reason"]


def test_dated_contract_conflicts():
    assert cls.classify(sym("BTC-DEC26", expiration_time=1798675200))["status"] == cls.CONFLICT


def test_plain_forex_and_indices_are_not_candidates():
    assert cls.classify(sym("EURUSD", path="Forex\\", description="Euro vs US Dollar", calc=0)) is None
    assert cls.classify(sym("USTEC", path="Indices\\", description="US Tech 100", calc=3)) is None


@pytest.mark.parametrize("field,value", [("trade_tick_size", 0), ("volume_step", None), ("trade_contract_size", -1),
                                         ("digits", None), ("volume_min", float("nan")), ("currency_profit", "")])
def test_missing_essential_contract_metadata_is_unsupported(field, value):
    v = cls.classify(sym("LTCUSD", **{field: value}))
    assert v["status"] == cls.UNSUPPORTED and field in v["reason"]


def test_volume_max_below_min_is_unsupported():
    assert cls.classify(sym("LTCUSD", volume_min=1.0, volume_max=0.5))["status"] == cls.UNSUPPORTED


def test_conflict_takes_precedence_over_unsupported():
    assert cls.classify(sym("BTCX", calc=0, trade_tick_size=0))["status"] == cls.CONFLICT


def test_assets_come_from_broker_metadata_with_provenance_never_from_the_name():
    a = cls.assets(sym("BITCOIN"))                  # many brokers report base == profit == USD
    assert a["base"]["value"] is None and a["base"]["status"] == "UNVERIFIED"
    assert a["quote"] == {"value": "USD", "source": "symbol_info.currency_profit", "status": "BROKER_REPORTED"}
    b = cls.assets(sym("ETHUSD", currency_base="ETH"))
    assert b["base"] == {"value": "ETH", "source": "symbol_info.currency_base", "status": "BROKER_REPORTED"}
    assert cls.assets(sym("X", currency_base=None))["base"]["status"] == "UNVERIFIED"


# ---------------- registry: IDs, exact symbols, contract, hidden ----------------

def test_exact_symbols_suffixes_and_prefixes_are_preserved_with_distinct_stable_ids():
    names = ["BITCOIN", "BTCUSD", "BTCUSD.m", "#ETHUSD", "ethusd", "XRPUSD_i", "SOLUSD+"]
    out = registry.sync_discovery(discovery(*[sym(n) for n in names]))
    assert out["ok"] and out["added"] == len(names)
    items = by_symbol()
    assert set(items) == set(names)
    ids = {i["instrument_id"] for i in items.values()}
    assert len(ids) == len(names)
    for n in names:
        assert items[n]["instrument_id"] == registry.instrument_id("default", n)
    registry.sync_discovery(discovery(*[sym(n) for n in names]))
    assert {n: i["instrument_id"] for n, i in by_symbol().items()} == {n: items[n]["instrument_id"] for n in names}


def test_ids_are_namespaced():
    assert registry.instrument_id("a", "BTCUSD") != registry.instrument_id("b", "BTCUSD")


def test_contract_specifications_differ_per_instrument_and_are_stored():
    registry.sync_discovery(discovery(
        sym("BITCOIN", digits=2, trade_tick_size=0.01, trade_contract_size=1.0, volume_min=0.01, volume_step=0.01),
        sym("LTCUSD", digits=4, point=0.0001, trade_tick_size=0.0001, trade_contract_size=100.0, volume_min=0.1,
            volume_max=500.0, volume_step=0.1, trade_mode=3)))
    items = by_symbol()
    btc, ltc = items["BITCOIN"]["contract"], items["LTCUSD"]["contract"]
    assert (btc["digits"], btc["trade_tick_size"], btc["trade_contract_size"]) == (2, 0.01, 1.0)
    assert (ltc["digits"], ltc["trade_tick_size"], ltc["trade_contract_size"], ltc["volume_step"]) == (4, 0.0001, 100.0, 0.1)
    assert ltc["trade_mode_name"] == "CLOSE_ONLY"
    assert items["LTCUSD"]["symbol_tradeable"]["value"] is False
    assert items["BITCOIN"]["symbol_tradeable"]["value"] is True
    assert "NOT_CHECKED" in items["BITCOIN"]["symbol_tradeable"]["account_permission"]
    prov = items["BITCOIN"]["provenance"]
    assert "ReadOnlyMT5Port.discover()" in prov["source"] and "trade_tick_size" in prov["fields_reported"]


def test_hidden_crypto_symbols_are_recorded_as_discovered_not_selected():
    registry.sync_discovery(discovery(sym("BITCOIN", visible=True), sym("ETHEREUM", visible=False),
                                      sym("SOLANA", visible=None)))
    items = by_symbol()
    assert items["BITCOIN"]["selection_status"] == "IN_MARKET_WATCH"
    assert items["ETHEREUM"]["selection_status"] == "DISCOVERED_NOT_SELECTED"
    assert items["SOLANA"]["selection_status"] == "VISIBILITY_UNKNOWN"
    assert items["ETHEREUM"]["contract"]["trade_tick_size"] == 0.01        # metadata still recorded


def test_sessions_timeframes_availability_and_quality_are_honestly_unknown():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    i = by_symbol()["BITCOIN"]
    assert i["sessions"]["status"] == "UNVERIFIED"
    assert i["timeframes"] == {"target": ["M1", "M5", "M15", "M30", "H1", "H4", "D1"], "verified": []}
    assert set(i["data_availability"].values()) == {"NOT_CHECKED"}
    assert i["data_quality"] == {"status": "NOT_ASSESSED"}


def test_non_crypto_symbols_are_not_registered_but_conflicts_and_unsupported_are_listed():
    out = registry.sync_discovery(discovery(
        sym("EURUSD", path="Forex\\", description="Euro vs US Dollar", calc=0),
        sym("BTCEUR", path="Forex\\", description="Bitcoin vs Euro", calc=0),
        sym("LTCUSD", trade_tick_size=None), sym("BITCOIN")))
    items = by_symbol()
    assert set(items) == {"BTCEUR", "LTCUSD", "BITCOIN"}
    assert items["BTCEUR"]["classification"] == "CONFLICT"
    assert items["LTCUSD"]["classification"] == "UNSUPPORTED"
    assert out["by_classification"] == {"CONFIRMED": 1, "PROBABLE": 0, "CONFLICT": 1, "UNSUPPORTED": 1}


def test_duplicate_names_in_one_discovery_are_ignored_and_reported():
    out = registry.sync_discovery(discovery(sym("BITCOIN"), sym("BITCOIN", digits=3), sym("ETHEREUM")))
    assert out["duplicate_names_ignored"] == ["BITCOIN"]
    assert set(by_symbol()) == {"ETHEREUM"}


# ---------------- flags ----------------

def test_default_flags_analysis_only_for_confirmed_paper_off_demo_locked():
    registry.sync_discovery(discovery(sym("BITCOIN"), sym("BTCUSD.m", path="CFD\\", description="Bitcoin"),
                                      sym("BTCEUR", path="Forex\\", description="Bitcoin", calc=0),
                                      sym("LTCUSD", volume_step=None)))
    items = by_symbol()
    assert {n: i["analysis_enabled"] for n, i in items.items()} == {
        "BITCOIN": True, "BTCUSD.m": False, "BTCEUR": False, "LTCUSD": False}
    assert not any(i["paper_enabled"] for i in items.values())
    assert not any(i["demo_execution_enabled"] for i in items.values())
    assert all(i["eligibility"]["demo_execution"] is False for i in items.values())


def test_operator_can_enable_analysis_for_probable_but_not_conflict_or_unsupported():
    registry.sync_discovery(discovery(sym("BTCUSD.m", path="CFD\\", description="Bitcoin"),
                                      sym("BTCEUR", path="Forex\\", description="Bitcoin", calc=0),
                                      sym("LTCUSD", volume_step=None)))
    items = by_symbol()
    assert registry.set_flags(items["BTCUSD.m"]["instrument_id"], analysis=True)["analysis_enabled"] is True
    for n in ("BTCEUR", "LTCUSD"):
        with pytest.raises(registry.RegistryError):
            registry.set_flags(items[n]["instrument_id"], analysis=True)


def test_paper_only_for_confirmed_and_never_by_default():
    registry.sync_discovery(discovery(sym("BITCOIN"), sym("BTCUSD.m", path="CFD\\", description="Bitcoin")))
    items = by_symbol()
    with pytest.raises(registry.RegistryError):
        registry.set_flags(items["BTCUSD.m"]["instrument_id"], paper=True)
    out = registry.set_flags(items["BITCOIN"]["instrument_id"], paper=True)
    assert out["paper_enabled"] is True and out["demo_execution_enabled"] is False


def test_set_flags_has_no_demo_execution_parameter_and_unknown_id_is_refused():
    with pytest.raises(TypeError):
        registry.set_flags("CRY-X", demo_execution=True)            # type: ignore[call-arg]
    with pytest.raises(registry.RegistryError):
        registry.set_flags("CRY-UNKNOWN", analysis=True)
    with pytest.raises(registry.RegistryError):
        registry.set_flags("CRY-UNKNOWN")


def test_schema_refuses_demo_execution_even_by_direct_sql():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    with store.connect() as conn, pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE cr_instruments SET demo_execution_enabled = 1")


def test_operator_choice_survives_syncs_but_is_forced_off_when_ineligible_and_not_restored():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    iid = by_symbol()["BITCOIN"]["instrument_id"]
    registry.set_flags(iid, paper=True)
    registry.sync_discovery(discovery(sym("BITCOIN")))
    assert registry.get_instrument(iid)["paper_enabled"] is True
    registry.sync_discovery(discovery(sym("BITCOIN", calc=0)))                 # broker now says forex
    i = registry.get_instrument(iid)
    assert i["classification"] == "CONFLICT" and not i["paper_enabled"] and not i["analysis_enabled"]
    kinds = [e["kind"] for e in store.events(instrument_id=iid)]
    assert "FLAG_FORCED_OFF" in kinds and "CLASSIFICATION_CHANGED" in kinds
    registry.sync_discovery(discovery(sym("BITCOIN")))                         # eligible again
    i = registry.get_instrument(iid)
    assert i["paper_enabled"] is False                                          # never re-enabled automatically
    assert i["analysis_enabled"] is True                                        # analysis was still DEFAULT


def test_disabling_analysis_by_the_operator_is_kept():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    iid = by_symbol()["BITCOIN"]["instrument_id"]
    registry.set_flags(iid, analysis=False)
    registry.sync_discovery(discovery(sym("BITCOIN")))
    assert registry.get_instrument(iid)["analysis_enabled"] is False


# ---------------- change history ----------------

def test_additions_removals_reappearance_and_spec_changes_are_tracked():
    registry.sync_discovery(discovery(sym("BITCOIN"), sym("ETHEREUM")))
    ids = {n: i["instrument_id"] for n, i in by_symbol().items()}
    out = registry.sync_discovery(discovery(sym("BITCOIN", volume_min=0.1, trade_stops_level=50), sym("LITECOIN")))
    assert (out["added"], out["removed"], out["spec_changed"]) == (1, 1, 1)
    items = by_symbol()
    assert items["ETHEREUM"]["active"] is False and items["ETHEREUM"]["analysis_enabled"] is False
    assert "No longer returned" in items["ETHEREUM"]["status_reason"]
    spec = [e for e in store.events(instrument_id=ids["BITCOIN"]) if e["kind"] == "SPEC_CHANGED"][0]["detail"]
    assert spec["volume_min"] == {"from": 0.01, "to": 0.1} and spec["trade_stops_level"] == {"from": 0, "to": 50}
    out = registry.sync_discovery(discovery(sym("BITCOIN", volume_min=0.1, trade_stops_level=50), sym("LITECOIN"),
                                            sym("ETHEREUM")))
    assert out["reappeared"] == 1
    eth = registry.get_instrument(ids["ETHEREUM"])
    assert eth["active"] and eth["instrument_id"] == ids["ETHEREUM"] and eth["removed_at"] is None
    kinds = [e["kind"] for e in reversed(store.events(instrument_id=ids["ETHEREUM"]))]
    assert kinds == ["ADDED", "FLAG_DEFAULT_CHANGED", "REMOVED", "REAPPEARED", "FLAG_DEFAULT_CHANGED"]
    assert eth["analysis_enabled"] is True                       # DEFAULT analysis follows eligibility


def test_quote_driven_values_do_not_count_as_spec_changes():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    out = registry.sync_discovery(discovery(sym("BITCOIN", spread=4200, trade_tick_value=0.0093,
                                                trade_tick_value_profit=0.0093, trade_tick_value_loss=0.0094)))
    assert out["spec_changed"] == 0
    assert by_symbol()["BITCOIN"]["contract"]["quote_driven"]["spread"] == 4200


def test_selection_change_is_an_event():
    registry.sync_discovery(discovery(sym("ETHEREUM", visible=False)))
    out = registry.sync_discovery(discovery(sym("ETHEREUM", visible=True)))
    assert out["selection_changed"] == 1


def test_symbol_that_loses_crypto_evidence_is_deactivated_with_its_own_event():
    registry.sync_discovery(discovery(sym("ZCASH", path="Crypto\\", description="Zcash")))
    registry.sync_discovery(discovery(sym("ZCASH", path="Misc\\", description="Something else"), sym("BITCOIN")))
    i = by_symbol()["ZCASH"]
    assert i["active"] is False and "no longer shows crypto evidence" in i["status_reason"]
    assert store.events(instrument_id=i["instrument_id"])[0]["kind"] == "NO_LONGER_CRYPTO"


@pytest.mark.parametrize("result", [discovery(), discovery(sym("BITCOIN"), complete=False)])
def test_empty_or_incomplete_discovery_never_marks_instruments_removed(result):
    registry.sync_discovery(discovery(sym("BITCOIN"), sym("ETHEREUM")))
    out = registry.sync_discovery(result)
    assert out["removed"] == 0 and out["removals_skipped"]
    assert all(i["active"] for i in by_symbol().values())


def test_failed_discovery_changes_nothing():
    registry.sync_discovery(discovery(sym("BITCOIN")))
    before = store.events()
    out = registry.sync_discovery({"ok": False, "error": {"code": "X"}, "symbols": []})
    assert out["ok"] is False and store.events() == before


def test_metadata_update_timestamp_moves_only_on_real_changes(monkeypatch):
    stamps = iter(["2026-12-25T10:00:00+00:00", "2026-12-25T11:00:00+00:00", "2026-12-25T12:00:00+00:00"])
    monkeypatch.setattr(registry, "_now", lambda: next(stamps))
    registry.sync_discovery(discovery(sym("BITCOIN")))
    registry.sync_discovery(discovery(sym("BITCOIN")))
    i = by_symbol()["BITCOIN"]
    assert i["last_metadata_update"] == "2026-12-25T10:00:00+00:00" and i["last_seen_at"].startswith("2026-12-25T11")
    registry.sync_discovery(discovery(sym("BITCOIN", digits=3)))
    assert by_symbol()["BITCOIN"]["last_metadata_update"].startswith("2026-12-25T12")


# ---------------- reads ----------------

def test_list_filters_and_summary():
    registry.sync_discovery(discovery(sym("BITCOIN", description="Bitcoin vs US Dollar"),
                                      sym("ETHUSD", currency_base="ETH", visible=False),
                                      sym("BTCEUR", path="Forex\\", description="Bitcoin", calc=0)))
    assert [i["symbol"] for i in registry.list_instruments(classification="confirmed")["items"]] == ["BITCOIN", "ETHUSD"]
    assert [i["symbol"] for i in registry.list_instruments(asset="eth")["items"]] == ["ETHUSD"]
    assert [i["symbol"] for i in registry.list_instruments(selection_status="DISCOVERED_NOT_SELECTED")["items"]] == ["ETHUSD"]
    assert [i["symbol"] for i in registry.list_instruments(search="us dollar")["items"]] == ["BITCOIN"]
    assert registry.list_instruments(analysis_enabled=True)["total"] == 2
    page = registry.list_instruments(limit=1, offset=1)
    assert page["total"] == 3 and [i["symbol"] for i in page["items"]] == ["BTCEUR"]
    s = registry.summary()
    assert s["active_by_classification"]["CONFLICT"] == 1 and s["demo_execution_enabled"] == 0
    assert s["last_sync"]["candidates"] == 3


def test_api_reads_and_flag_updates(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app

    monkeypatch.delenv("TRADEPILOT_API_KEY", raising=False)
    registry.sync_discovery(discovery(sym("BITCOIN"), sym("BTCEUR", path="Forex\\", description="Bitcoin", calc=0)))
    client = TestClient(app)
    listing = client.get("/api/v1/crypto/instruments").json()
    assert listing["total"] == 2
    iid = {i["symbol"]: i["instrument_id"] for i in listing["items"]}
    assert client.get(f"/api/v1/crypto/instruments/{iid['BITCOIN']}").json()["symbol"] == "BITCOIN"
    assert client.get("/api/v1/crypto/instruments/CRY-NOPE").status_code == 404
    assert client.get("/api/v1/crypto/instruments/summary").json()["instruments"] == 2
    assert client.get(f"/api/v1/crypto/instruments/{iid['BITCOIN']}/events").json()["items"][0]["kind"] == "ADDED"
    r = client.put(f"/api/v1/crypto/instruments/{iid['BITCOIN']}/flags", json={"paper_enabled": True})
    assert r.status_code == 200 and r.json()["paper_enabled"] is True
    assert client.put(f"/api/v1/crypto/instruments/{iid['BTCEUR']}/flags",
                      json={"analysis_enabled": True}).status_code == 409
    demo = client.put(f"/api/v1/crypto/instruments/{iid['BITCOIN']}/flags", json={"demo_execution_enabled": True})
    assert demo.status_code == 422
    assert registry.get_instrument(iid["BITCOIN"])["demo_execution_enabled"] is False


def test_api_flag_update_requires_the_key_when_write_protection_is_on(monkeypatch):
    from fastapi.testclient import TestClient
    from main import app

    monkeypatch.setenv("TRADEPILOT_API_KEY", "k" * 32)
    registry.sync_discovery(discovery(sym("BITCOIN")))
    iid = by_symbol()["BITCOIN"]["instrument_id"]
    client = TestClient(app)
    assert client.put(f"/api/v1/crypto/instruments/{iid}/flags", json={"paper_enabled": True}).status_code == 401
    assert client.get("/api/v1/crypto/instruments").status_code == 200
    assert registry.get_instrument(iid)["paper_enabled"] is False


# ---------------- one shared discovery pass ----------------

def test_scanner_discovery_feeds_the_registry_with_one_enumeration_and_no_selection(tmp_path, monkeypatch):
    from fake_mt5 import FakeMT5, make_symbol
    from services.elliott_wave import store as ew_store
    from services.elliott_wave.mt5_port import ReadOnlyMT5Port
    from services.elliott_wave.scanner import Scanner, ScannerConfig
    from services.mt5_gateway import MT5Gateway

    monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(tmp_path / "ew.db"))
    ew_store.reset_cache()
    fake = FakeMT5()
    fake.calls = []
    fake.symbols["BITCOIN"] = make_symbol("BITCOIN", path="Crypto\\", digits=2, point=0.01, tick_size=0.01,
                                          tick_value=0.01, calc=2, description="Bitcoin vs US Dollar")
    fake.symbols["ETHEREUM"] = make_symbol("ETHEREUM", path="Crypto\\", digits=2, point=0.01, tick_size=0.01,
                                           tick_value=0.01, calc=2)._replace(visible=False)
    fake.symbols["BTCEUR"] = make_symbol("BTCEUR", description="Bitcoin vs Euro")         # Forex group, calc 0

    calls = []

    class Counting:
        def __getattr__(self, name):
            attr = getattr(fake, name)
            if callable(attr):
                def wrapped(*a, **k):
                    calls.append(name)
                    return attr(*a, **k)
                return wrapped
            return attr

    port = ReadOnlyMT5Port(MT5Gateway(client=Counting(), offset_provider=lambda: 2.0), allow_symbol_select=False)
    out = Scanner(port=port, config=ScannerConfig(timeframes=("H1",))).discover()
    assert out["ok"] and out["crypto_registry"]["ok"]
    assert calls.count("symbols_get") == 1 and "symbol_select" not in calls
    items = by_symbol()
    assert set(items) == {"BITCOIN", "ETHEREUM", "BTCEUR"}
    assert items["BITCOIN"]["classification"] == "CONFIRMED"
    assert items["ETHEREUM"]["selection_status"] == "DISCOVERED_NOT_SELECTED"
    assert items["BTCEUR"]["classification"] == "CONFLICT"
    assert ew_store.get_instrument("BITCOIN") is not None               # Elliott scan state kept separately
    with sqlite3.connect(str(tmp_path / "ew.db")) as conn:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert not any(t.startswith("cr_") for t in tables)
    ew_store.reset_cache()


def test_registry_can_be_disabled_without_affecting_discovery(monkeypatch):
    from services.elliott_wave.scanner import sync_crypto_registry

    monkeypatch.setenv("TRADEPILOT_CRYPTO_REGISTRY", "0")
    assert sync_crypto_registry(discovery(sym("BITCOIN")))["ok"] is False
    assert registry.list_instruments()["total"] == 0
