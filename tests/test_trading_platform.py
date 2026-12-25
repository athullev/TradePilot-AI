"""
Trading platform: account verification, instruments, candles, AMT,
signals, risk, demo execution, reconciliation, notifications, analytics
and API. Everything runs against an in-memory fake MT5 terminal and a
temporary trading database; no real terminal or order is ever used.
"""

import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from fake_mt5 import SERVER_OFFSET_HOURS, FakeMT5, make_symbol, server_msc
from services import notification_service, risk_controls, signal_service, trading_store
from services.account_service import AccountService
from services.amt_service import AMTService, build_bar_profile, value_migration
from services.analytics_service import AnalyticsService
from services.candle_service import CandleError, CandleService
from services.execution_service import MAGIC_NUMBER, ExecutionService, resolve_mode
from services.instrument_service import InstrumentService
from services.mt5_gateway import MT5Gateway
from services.trading_pipeline import TradingPipeline, set_strategy_enabled


M30, M5, D1 = 30, 5, 16408


@pytest.fixture(autouse=True)
def isolated_trading_store(monkeypatch):
    monkeypatch.delenv(trading_store.TRADING_DB_ENV_VAR, raising=False)
    trading_store.reset_initialisation_cache()
    yield


@pytest.fixture
def fake():
    return FakeMT5()


@pytest.fixture
def gw(fake):
    return MT5Gateway(client=fake, offset_provider=lambda: SERVER_OFFSET_HOURS)


@pytest.fixture
def accounts(gw):
    return AccountService(gw)


def demo_execution(gw, accounts):
    return ExecutionService(gw, accounts, mode="DEMO_AUTO")


def eligible_signal(symbol="EURUSD", direction="bullish", entry=1.1001, stop=1.0990, target=1.1030):
    signal, _ = signal_service.record_detection({
        "dedupe_key": f"test|{symbol}|{direction}|{entry}", "strategy": "mean_reversion", "symbol": symbol,
        "direction": direction, "entry": entry, "stop_loss": stop, "take_profit": target, "reasons": [],
    })
    for status in ("CONFIRMED", "RISK_VALIDATED", "PUBLISHED", "EXECUTION_ELIGIBLE"):
        signal = signal_service.transition(signal["id"], status, "test")
    return signal


def notifications_of(kind):
    return [n for n in notification_service.list_notifications(500) if n["kind"] == kind]


# ======================================================================
# TRADING STORE
# ======================================================================

def test_trading_store_is_separate_from_market_database():
    from services import market_data_store

    path = trading_store.trading_db_path()
    assert path.name == "trading.db"
    assert path.resolve() != Path(market_data_store.DATABASE_PATH).resolve()


def test_trading_store_refuses_market_database(monkeypatch):
    from services import market_data_store

    monkeypatch.setenv(trading_store.TRADING_DB_ENV_VAR, str(market_data_store.DATABASE_PATH))
    with pytest.raises(RuntimeError, match="must not use the market database"):
        with trading_store.connect():
            pass


# ======================================================================
# ACCOUNT VERIFICATION
# ======================================================================

def test_demo_account_verified(accounts):
    snapshot = accounts.read()
    assert snapshot["account_type"] == "demo"
    assert snapshot["verification"]["verified_demo"] is True
    assert snapshot["login_masked"] == "12****78"
    assert "12345678" not in str(snapshot)


def test_real_account_never_verified(fake, accounts):
    fake.account = fake.account._replace(trade_mode=2, server="Broker-Live")
    verification = accounts.read()["verification"]
    assert verification["verified_demo"] is False
    assert "not a demo account" in verification["reasons"][0]


def test_contest_account_not_treated_as_demo(fake, accounts):
    fake.account = fake.account._replace(trade_mode=1)
    assert accounts.read()["verification"]["verified_demo"] is False


def test_demo_server_name_does_not_override_trade_mode(fake, accounts):
    fake.account = fake.account._replace(trade_mode=2, server="Something-Demo")
    assert accounts.read()["verification"]["verified_demo"] is False


def test_account_identity_change_blocks_verification(fake, accounts):
    assert accounts.read()["verification"]["verified_demo"] is True
    fake.account = fake.account._replace(login=99999999)
    verification = accounts.read()["verification"]
    assert verification["identity"] == "changed"
    assert verification["verified_demo"] is False
    # Switching back restores the locked identity; the lock never moves.
    fake.account = fake.account._replace(login=12345678)
    assert accounts.read()["verification"]["verified_demo"] is True


def test_disconnected_terminal(fake, accounts):
    fake.connected = False
    snapshot = accounts.read()
    assert snapshot["status"] == "disconnected"
    assert snapshot["verification"]["verified_demo"] is False


def test_account_balances_and_permissions(fake, accounts):
    fake.account = fake.account._replace(balance=1000.0, equity=990.0, profit=-10.0, margin=50.0, margin_free=940.0,
                                         margin_level=1980.0)
    fake.terminal = fake.terminal._replace(trade_allowed=False)
    snapshot = accounts.read()
    assert snapshot["equity"] == 990.0 and snapshot["floating_profit"] == -10.0
    assert snapshot["margin_level"] == 1980.0
    assert snapshot["trading_permissions"]["terminal_algo_trading_enabled"] is False


# ======================================================================
# INSTRUMENTS / WATCHLIST / QUOTES
# ======================================================================

def test_discovery_categories_and_tradability(gw):
    result = InstrumentService(gw).search()
    assert result["total_discovered"] == 4
    assert result["categories"]["Indexes"] == {"count": 2, "tradable": 0}
    by_symbol = {i["symbol"]: i for i in result["instruments"]}
    assert by_symbol["USTEC"]["tradable"] is False and by_symbol["USTEC"]["trade_mode"] == "disabled"
    assert by_symbol["EURUSD"]["tradable"] is True


def test_search_by_description_and_filters(gw):
    service = InstrumentService(gw)
    assert [i["symbol"] for i in service.search("apple")["instruments"]] == ["AAPL"]
    assert {i["symbol"] for i in service.search(tradable_only=True)["instruments"]} == {"EURUSD", "AAPL"}
    assert {i["symbol"] for i in service.search(category="indexes")["instruments"]} == {"USTEC", "US30"}


def test_discovery_is_cached(fake, gw):
    service = InstrumentService(gw)
    service.discover()
    fake.symbols["NEW"] = make_symbol("NEW")
    assert len(service.discover()) == 4
    assert len(service.discover(force=True)) == 5


def test_details_report_sessions_unavailable(gw):
    details = InstrumentService(gw).details("EURUSD")
    assert details["tick_value"] == 1.0 and details["volume_step"] == 0.01
    assert details["sessions"]["available"] is False


def test_watchlist_seed_add_favourite_remove(gw):
    service = InstrumentService(gw)
    assert [r["symbol"] for r in service.watchlist()] == ["USTEC", "US30"]
    service.add_to_watchlist("EURUSD")
    service.set_favourite("EURUSD", True)
    rows = {r["symbol"]: r for r in service.watchlist()}
    assert rows["EURUSD"]["favourite"] is True
    service.remove_from_watchlist("USTEC")
    assert "USTEC" not in {r["symbol"] for r in service.watchlist()}
    # Removal is remembered; the default seed is not re-added.
    assert "USTEC" not in {r["symbol"] for r in InstrumentService(gw).watchlist()}


def test_watchlist_rejects_unknown_symbol(gw):
    with pytest.raises(LookupError):
        InstrumentService(gw).add_to_watchlist("NOPE")


def test_quotes_only_for_watchlist_and_utc_converted(fake, gw):
    service = InstrumentService(gw)
    fake.set_rates("USTEC", D1, [(time.time() - 86400, 1, 1, 1, 20900.0, 1), (time.time(), 1, 1, 1, 21000.0, 1)])
    service.refresh_quotes()
    quotes = {q["symbol"]: q for q in service.quotes()}
    assert set(quotes) == {"USTEC", "US30"}
    ustec = quotes["USTEC"]
    assert ustec["status"] == "fresh" and 0 <= ustec["age_seconds"] < 5
    assert ustec["spread_points"] == 140
    assert ustec["previous_daily_close"] == 20900.0
    assert ustec["change"] == pytest.approx(21000.7 - 20900.0)
    assert ("symbol_select", "USTEC") in fake.calls
    assert not any(c == ("symbol_select", "AAPL") for c in fake.calls)


def test_stale_quote_flagged(fake, gw):
    fake.tick_age["USTEC"] = 600
    service = InstrumentService(gw)
    service.refresh_quotes()
    assert {q["symbol"]: q for q in service.quotes()}["USTEC"]["status"] == "stale"


def test_disconnected_quotes(fake, gw):
    fake.connected = False
    service = InstrumentService(gw)
    service._quotes = {}
    service.refresh_quotes()
    assert all(q["status"] == "disconnected" for q in service.quotes())


# ======================================================================
# CANDLES
# ======================================================================

def _bars(n, start, step, base=100.0):
    return [(start + i * step, base + i, base + i + 1, base + i - 1, base + i + 0.5, 10 + i) for i in range(n)]


def test_candles_converted_to_utc_and_labelled(fake, gw):
    start = 1_798_000_000 - (1_798_000_000 % 300)
    fake.set_rates("EURUSD", M5, _bars(10, start, 300))
    result = CandleService(gw).get_candles("EURUSD", "M5", 10)
    assert result["status"] == "success" and result["data_kind"] == "broker_ohlc"
    assert result["bars"][0]["time"] == start
    assert result["real_volume_available"] is False
    assert result["gaps"]["count"] == 0


def test_candles_incremental_updates(fake, gw):
    start = 1_798_000_000 - (1_798_000_000 % 300)
    fake.set_rates("EURUSD", M5, _bars(10, start, 300))
    service = CandleService(gw)
    service.get_candles("EURUSD", "M5", 10)
    fake.set_rates("EURUSD", M5, _bars(11, start, 300))
    service._cache[("EURUSD", "M5")]["fetched_at"] -= 5
    result = service.get_candles("EURUSD", "M5", 11)
    counts = [c[3] for c in fake.calls if isinstance(c, tuple) and c[0] == "copy_rates_from_pos"]
    assert counts == [10, 11]  # first full load, then a new load because more bars were requested
    service._cache[("EURUSD", "M5")]["fetched_at"] -= 5
    service.get_candles("EURUSD", "M5", 11)
    counts = [c[3] for c in fake.calls if isinstance(c, tuple) and c[0] == "copy_rates_from_pos"]
    assert counts[-1] == 3  # incremental: only the last bars
    assert result["bar_count"] == 11


def test_candle_gaps_reported_not_filled(fake, gw):
    start = 1_798_000_000 - (1_798_000_000 % 300)
    bars = _bars(3, start, 300) + _bars(2, start + 300 * 10, 300)
    fake.set_rates("EURUSD", M5, bars)
    result = CandleService(gw).get_candles("EURUSD", "M5", 5)
    assert result["bar_count"] == 5
    assert result["gaps"]["count"] == 1 and result["gaps"]["largest"]["missing_bars"] == 7


def test_candles_invalid_timeframe_and_no_data(gw):
    with pytest.raises(CandleError):
        CandleService(gw).get_candles("EURUSD", "M2", 10)
    assert CandleService(gw).get_candles("EURUSD", "H1", 10)["status"] == "no_data"


# ======================================================================
# AMT
# ======================================================================

def test_bar_profile_poc_and_value_area():
    bars = [{"high": 105, "low": 100}, {"high": 103, "low": 101}, {"high": 102, "low": 101}, {"high": 110, "low": 104}]
    profile = build_bar_profile(bars, tick_size=1, row_size=1)
    # Rows 101 and 102 both have 3 TPOs; the tie goes to the row nearest the centre (105).
    assert profile["poc_row"] == {"low": 102, "high": 103}
    assert profile["tpo_total"] == sum(r["tpo_count"] for r in profile["rows"])
    covered = sum(r["tpo_count"] for r in profile["rows"] if r["in_value_area"])
    assert covered >= 0.7 * profile["tpo_total"]
    assert profile["val"] <= profile["poc"] <= profile["vah"]


def test_bar_profile_poc_tie_prefers_centre():
    bars = [{"high": 101, "low": 100}, {"high": 105, "low": 104}, {"high": 103, "low": 102}, {"high": 103, "low": 102}]
    profile = build_bar_profile(bars, tick_size=1, row_size=1)
    assert profile["poc_row"]["low"] in (102, 103)


def test_bar_profile_requires_tick_size():
    with pytest.raises(ValueError):
        build_bar_profile([{"high": 2, "low": 1}], tick_size=0)


@pytest.mark.parametrize("current, previous, state", [
    ({"val": 111, "vah": 120, "poc": 115}, {"val": 100, "vah": 110, "poc": 105}, "higher_separated"),
    ({"val": 80, "vah": 99, "poc": 90}, {"val": 100, "vah": 110, "poc": 105}, "lower_separated"),
    ({"val": 102, "vah": 112, "poc": 107}, {"val": 100, "vah": 110, "poc": 105}, "higher_overlapping"),
    ({"val": 98, "vah": 108, "poc": 103}, {"val": 100, "vah": 110, "poc": 105}, "lower_overlapping"),
    ({"val": 100, "vah": 110, "poc": 105}, {"val": 100, "vah": 110, "poc": 105}, "unchanged"),
])
def test_value_migration(current, previous, state):
    assert value_migration(current, previous)["state"] == state


def _two_sessions(fake, symbol="EURUSD", base=1.1000):
    from services.session_calendar import analytical_day_window, analytical_session_date

    today = analytical_session_date(datetime.now(timezone.utc))
    prev_start, _ = analytical_day_window(today - timedelta(days=1))
    start, _ = analytical_day_window(today)
    bars = []
    for i in range(20):
        t = prev_start.timestamp() + i * 1800
        bars.append((t, base, base + 0.0010, base - 0.0010, base + 0.0002, 100))
    now = time.time()
    t = start.timestamp()
    while t < now - 1800:
        bars.append((t, base, base + 0.0004, base - 0.0004, base - 0.0009, 100))
        t += 1800
    fake.set_rates(symbol, M30, bars)


def test_amt_analysis_marks_order_flow_unavailable(fake, gw):
    _two_sessions(fake)
    analysis = AMTService(gw, CandleService(gw)).analyse("EURUSD")
    assert analysis["status"] == "ok"
    assert analysis["order_flow"]["genuine_trade_data"] is False
    flow = {p["metric"]: p for p in analysis["provenance"] if p["metric"] in ("cvd", "footprint", "volume_profile", "delta")}
    assert all(not p["available"] and p["validation"] == "unavailable" for p in flow.values())
    assert "never derived from quotes" in flow["cvd"]["reason"]
    profile_prov = next(p for p in analysis["provenance"] if p["metric"] == "previous_profile")
    assert profile_prov["available"] and "M30" in profile_prov["source"]
    for result in analysis["strategies"].values():
        assert result["eligible"] is False


def test_amt_detects_genuine_trade_ticks(fake, gw):
    fake.trade_ticks["AAPL"] = [{"flags": 32 | 8, "volume": 5}, {"flags": 64 | 8, "volume": 3}]
    capability = AMTService(gw, CandleService(gw)).order_flow_capability("AAPL")
    assert capability["genuine_trade_data"] is True and capability["aggressor_flagged_ticks"] == 2


# ======================================================================
# SIGNALS
# ======================================================================

def test_lifecycle_valid_and_invalid_transitions():
    signal, created = signal_service.record_detection({"dedupe_key": "k1", "strategy": "mean_reversion", "symbol": "X"})
    assert created and signal["status"] == "DETECTED"
    with pytest.raises(signal_service.LifecycleError):
        signal_service.transition(signal["id"], "PUBLISHED")
    signal = signal_service.transition(signal["id"], "CONFIRMED")
    assert [h["status"] for h in signal["history"]] == ["DETECTED", "CONFIRMED"]


def test_duplicate_detection_prevented():
    fields = {"dedupe_key": "dup", "strategy": "mean_reversion", "symbol": "X"}
    first, created1 = signal_service.record_detection(fields)
    second, created2 = signal_service.record_detection(fields)
    assert created1 and not created2 and first["id"] == second["id"]
    assert len(signal_service.list_signals()) == 1


@pytest.mark.parametrize("strategy, direction", [("mean_reversion", "bullish"), ("mean_reversion", "bearish"),
                                                 ("trend_following", "bullish"), ("trend_following", "bearish")])
def test_risk_plan_sides(strategy, direction):
    profile = {"vah": 110.0, "val": 100.0, "poc": 105.0, "row_size": 1.0}
    entry = {"mean_reversion": {"bullish": 100.5, "bearish": 109.5},
             "trend_following": {"bullish": 111.0, "bearish": 99.0}}[strategy][direction]
    plan = signal_service.risk_plan(strategy, direction, entry, profile, "EURUSD", 2.0)
    if direction == "bullish":
        assert plan["stop_loss"] < entry < plan["take_profit"]
    else:
        assert plan["take_profit"] < entry < plan["stop_loss"]


# ======================================================================
# RISK CONTROLS
# ======================================================================

def test_sizing_uses_broker_tick_value_and_rounds_down():
    spec = {"trade_tick_size": 0.00001, "trade_tick_value_loss": 1.0, "volume_step": 0.01, "volume_min": 0.01, "volume_max": 100}
    result = risk_controls.size_position(equity=100000, risk_percent=0.5, entry=1.1000, stop=1.0990, spec=spec)
    # 500 USD / (100 ticks * 1 USD) = 5.00 lots
    assert result["volume"] == 5.0
    result = risk_controls.size_position(equity=100000, risk_percent=0.5, entry=1.1000, stop=1.0987, spec=spec)
    assert result["volume"] == 3.84 and result["actual_risk_money"] <= 500


def test_sizing_refuses_below_minimum_and_missing_spec():
    spec = {"trade_tick_size": 0.01, "trade_tick_value_loss": 0.01, "volume_step": 1, "volume_min": 1, "volume_max": 10}
    with pytest.raises(risk_controls.RiskRejection, match="below the broker minimum"):
        risk_controls.size_position(equity=100, risk_percent=0.1, entry=100, stop=50, spec=spec)
    with pytest.raises(risk_controls.RiskRejection, match="specification missing"):
        risk_controls.size_position(equity=1000, risk_percent=1, entry=100, stop=99,
                                    spec={"trade_tick_size": 0.01, "volume_step": 1, "volume_min": 1, "volume_max": 10})


def test_risk_settings_validation():
    assert risk_controls.update_risk_settings({"max_open_positions": 2})["max_open_positions"] == 2
    with pytest.raises(ValueError):
        risk_controls.update_risk_settings({"risk_per_trade_percent": 5})
    with pytest.raises(ValueError):
        risk_controls.update_risk_settings({"unknown": 1})
    with pytest.raises(ValueError):
        risk_controls.update_risk_settings({"allowed_hours_utc": [5, 5]})


def test_allowed_hours_window():
    settings = {"allowed_hours_utc": [22, 6]}
    assert risk_controls.within_allowed_hours(settings, datetime(2026, 1, 1, 23, tzinfo=timezone.utc))
    assert not risk_controls.within_allowed_hours(settings, datetime(2026, 1, 1, 12, tzinfo=timezone.utc))


# ======================================================================
# EXECUTION
# ======================================================================

@pytest.mark.parametrize("raw, effective", [(None, "SIGNAL_ONLY"), ("demo_auto", "DEMO_AUTO"),
                                             ("LIVE_AUTO", "SIGNAL_ONLY"), ("bogus", "SIGNAL_ONLY")])
def test_mode_resolution(raw, effective):
    assert resolve_mode(raw)["effective"] == effective


def test_live_auto_is_refused(gw, accounts, fake):
    service = ExecutionService(gw, accounts, mode="LIVE_AUTO")
    assert service.status()["live_auto"]["available"] is False
    result = service.execute_signal(eligible_signal())
    assert result["status"] == "BLOCKED" and fake.sent == []


def test_signal_only_never_sends(gw, accounts, fake):
    result = ExecutionService(gw, accounts, mode="SIGNAL_ONLY").execute_signal(eligible_signal())
    assert result["status"] == "BLOCKED" and "SIGNAL_ONLY" in result["message"]
    assert fake.sent == []


def test_demo_auto_executes_with_protective_stop(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    signal = eligible_signal()
    order = service.execute_signal(signal)
    assert order["status"] == "FILLED"
    request = fake.sent[0]
    assert request["sl"] == 1.099 and request["tp"] == 1.103 and request["magic"] == MAGIC_NUMBER
    assert request["price"] == 1.1001  # ask for a buy
    assert request["volume"] == pytest.approx(4.54)  # 500 USD / (110 ticks x 1 USD), rounded down
    assert signal_service.get_signal(signal["id"])["status"] == "MONITORED"
    assert notifications_of("order_filled")


def test_duplicate_order_prevented(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    signal = eligible_signal()
    service.execute_signal(signal)
    second = service.execute_signal(signal)
    assert second.get("duplicate") is True and len(fake.sent) == 1


@pytest.mark.parametrize("mutate, message", [
    (lambda f: setattr(f, "account", f.account._replace(trade_mode=2)), "not positively verified as demo"),
    (lambda f: setattr(f, "terminal", f.terminal._replace(trade_allowed=False)), "Algo Trading is disabled"),
    (lambda f: setattr(f, "terminal", f.terminal._replace(tradeapi_disabled=True)), "trading API disabled"),
    (lambda f: setattr(f, "account", f.account._replace(trade_expert=False)), "does not allow automated"),
    (lambda f: f.tick_age.__setitem__("EURUSD", 120), "not fresh"),
    (lambda f: f.quotes.__setitem__("EURUSD", (1.1000, 1.1003)), "Spread"),
    (lambda f: setattr(f, "margin_per_lot", 1e9), "margin"),
    (lambda f: f.symbols.__setitem__("EURUSD", f.symbols["EURUSD"]._replace(trade_mode=0)), "not tradable"),
    (lambda f: f.symbols.__setitem__("EURUSD", f.symbols["EURUSD"]._replace(trade_tick_value_loss=0, trade_tick_value=0)), "specification missing"),
    (lambda f: f.symbols.__setitem__("EURUSD", f.symbols["EURUSD"]._replace(trade_stops_level=500)), "minimum distance"),
])
def test_execution_gates_block(gw, accounts, fake, mutate, message):
    mutate(fake)
    result = demo_execution(gw, accounts).execute_signal(eligible_signal())
    assert result["status"] == "BLOCKED" and message in result["message"]
    assert fake.sent == []


def test_wrong_side_stop_blocked(gw, accounts, fake):
    result = demo_execution(gw, accounts).execute_signal(eligible_signal(stop=1.1050, target=1.1100))
    assert result["status"] == "BLOCKED" and "Stop loss must be below" in result["message"]


def test_kill_switch_blocks_and_notifies(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    service.activate_kill_switch("Test emergency.")
    result = service.execute_signal(eligible_signal())
    assert "kill switch" in result["message"] and fake.sent == []
    assert notifications_of("kill_switch") and notifications_of("execution_stopped")
    service.deactivate_kill_switch("Test over.")
    assert risk_controls.kill_switch_state()["active"] is False


def test_max_open_positions_and_per_symbol(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    risk_controls.update_risk_settings({"max_positions_per_symbol": 1})
    service.execute_signal(eligible_signal(entry=1.1001))
    result = service.execute_signal(eligible_signal(entry=1.1002))
    assert "Maximum positions for EURUSD" in result["message"] and len(fake.sent) == 1


def test_daily_loss_limit_blocks(gw, accounts, fake):
    fake.account = fake.account._replace(equity=97000.0, profit=-3000.0)
    result = demo_execution(gw, accounts).execute_signal(eligible_signal())
    assert "daily loss" in result["message"] and notifications_of("risk_limit_reached")


def test_order_check_and_send_rejections(gw, accounts, fake):
    fake.check_retcode = 10019
    order = demo_execution(gw, accounts).execute_signal(eligible_signal(entry=1.1001))
    assert order["status"] == "REJECTED" and "order_check failed" in order["message"] and fake.sent == []
    fake.check_retcode, fake.send_retcode = 0, 10006
    order = demo_execution(gw, accounts).execute_signal(eligible_signal(entry=1.1003))
    assert order["status"] == "REJECTED" and "retcode 10006" in order["message"]


# ======================================================================
# RECONCILIATION / RESTART RECOVERY
# ======================================================================

@pytest.mark.parametrize("reason, kind", [(4, "stop_loss_hit"), (5, "take_profit_hit"), (0, "manual_close_detected")])
def test_closure_detected_with_reason(gw, accounts, fake, reason, kind):
    service = demo_execution(gw, accounts)
    signal = eligible_signal()
    order = service.execute_signal(signal)
    fake.close_position(order["position_ticket"], 1.0990, -495.0, reason)
    service.reconcile()
    stored = service.list_orders()[0]
    assert stored["status"] == "CLOSED" and stored["profit"] == -495.0
    assert signal_service.get_signal(signal["id"])["status"] == "ANALYSED"
    assert notifications_of(kind)


def test_restart_recovery_reconciles_existing_orders(gw, accounts, fake):
    order = demo_execution(gw, accounts).execute_signal(eligible_signal())
    fake.close_position(order["position_ticket"], 1.1030, 1350.0, 5)
    restarted = ExecutionService(gw, AccountService(gw), mode="SIGNAL_ONLY")
    summary = restarted.reconcile()
    assert summary["closed_detected"] == 1
    assert restarted.list_orders()[0]["close_reason"] == "take_profit"


def test_missing_stop_restored_in_demo_auto(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    order = service.execute_signal(eligible_signal())
    fake.positions = [p._replace(sl=0.0) for p in fake.positions]
    service.reconcile()
    assert fake.positions[0].sl == 1.099
    assert notifications_of("protective_stop_missing")


def test_position_missing_without_history_waits(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    order = service.execute_signal(eligible_signal())
    fake.positions = []
    service.reconcile()
    assert service.list_orders()[0]["status"] == "FILLED"


# ======================================================================
# PIPELINE
# ======================================================================

def _analysis(status="eligible", direction="bullish", genuine=True):
    return {
        "session": {"date": "2026-12-24"}, "last_close": 1.1001,
        "previous_profile": {"vah": 1.1010, "val": 1.1000, "poc": 1.1030, "row_size": 0.0010},
        "regime": {"regime": "balanced"}, "order_flow": {"genuine_trade_data": genuine},
        "strategies": {"mean_reversion": {"strategy": "mean_reversion", "status": status, "direction": direction,
                                          "eligible": status == "eligible", "reasons": ["test"]}},
    }


def test_unconfirmed_setup_is_detected_but_never_published(gw, accounts, fake):
    pipeline = TradingPipeline(AMTService(gw, CandleService(gw)), demo_execution(gw, accounts))
    outcome = pipeline.process_symbol("EURUSD", _analysis(status="awaiting_confirmation", genuine=False))
    assert len(outcome["detected"]) == 1 and outcome["published"] == []
    assert signal_service.list_signals()[0]["status"] == "DETECTED"
    assert notification_service.list_notifications() == [] and fake.sent == []


def test_confirmed_signal_published_and_executed_in_demo_auto(gw, accounts, fake):
    pipeline = TradingPipeline(AMTService(gw, CandleService(gw)), demo_execution(gw, accounts))
    outcome = pipeline.process_symbol("EURUSD", _analysis())
    assert len(outcome["published"]) == 1
    signal = signal_service.get_signal(outcome["published"][0])
    assert signal["status"] == "MONITORED"
    assert [h["status"] for h in signal["history"]][:5] == ["DETECTED", "CONFIRMED", "RISK_VALIDATED", "PUBLISHED", "EXECUTION_ELIGIBLE"]
    assert notifications_of("signal_confirmed") and len(fake.sent) == 1
    # Same analysis again: no duplicate signal or order.
    pipeline.process_symbol("EURUSD", _analysis())
    assert len(signal_service.list_signals()) == 1 and len(fake.sent) == 1


def test_confirmed_signal_in_signal_only_not_executed(gw, accounts, fake):
    pipeline = TradingPipeline(AMTService(gw, CandleService(gw)), ExecutionService(gw, accounts, mode="SIGNAL_ONLY"))
    outcome = pipeline.process_symbol("EURUSD", _analysis())
    assert signal_service.get_signal(outcome["published"][0])["status"] == "PUBLISHED" and fake.sent == []


def test_disabled_strategy_skipped(gw, accounts):
    set_strategy_enabled("mean_reversion", False)
    pipeline = TradingPipeline(AMTService(gw, CandleService(gw)), demo_execution(gw, accounts))
    assert pipeline.process_symbol("EURUSD", _analysis())["detected"] == []


def test_risk_template_rejection(gw, accounts, fake):
    analysis = _analysis()
    analysis["previous_profile"]["poc"] = 1.1002  # target too close: reward/risk below minimum
    pipeline = TradingPipeline(AMTService(gw, CandleService(gw)), demo_execution(gw, accounts))
    outcome = pipeline.process_symbol("EURUSD", analysis)
    assert outcome["published"] == [] and fake.sent == []
    assert signal_service.list_signals()[0]["status"] == "REJECTED"


# ======================================================================
# NOTIFICATIONS
# ======================================================================

def test_notifications_dedupe_list_and_read():
    first = notification_service.publish("system", "Hello", "World", dedupe_key="same")
    assert notification_service.publish("system", "Hello", "World", dedupe_key="same") is None
    notification_service.publish("mt5_disconnected", "Down", "Lost", severity="critical", dedupe_key="other")
    assert notification_service.unread_count() == 2
    assert [n["id"] for n in notification_service.list_notifications(since_id=first["id"])] == [first["id"] + 1]
    notification_service.mark_read([first["id"]])
    assert notification_service.unread_count() == 1
    with pytest.raises(ValueError):
        notification_service.publish("bogus", "x", "y")


# ======================================================================
# ANALYTICS
# ======================================================================

def test_analytics_empty_account(gw):
    summary = AnalyticsService(gw).summary()
    assert summary["trade_count"] == 0 and summary["metrics"] is None


def test_analytics_from_genuine_deals(gw, accounts, fake):
    service = demo_execution(gw, accounts)
    win = service.execute_signal(eligible_signal(entry=1.1001))
    risk_controls.update_risk_settings({"max_positions_per_symbol": 2})
    loss = service.execute_signal(eligible_signal(entry=1.1002))
    fake.close_position(win["position_ticket"], 1.1030, 1000.0, 5)
    fake.close_position(loss["position_ticket"], 1.0990, -500.0, 4)
    summary = AnalyticsService(gw).summary()
    metrics = summary["metrics"]
    assert summary["trade_count"] == 2
    assert metrics["win_rate_percent"] == 50.0 and metrics["profit_factor"] == 2.0
    assert metrics["net_profit"] == 500.0 and metrics["r_multiple_trades"] == 2
    assert all(t["source"] == "tradepilot" for t in summary["trades"])


# ======================================================================
# API
# ======================================================================

@pytest.fixture
def api(fake, monkeypatch):
    from services import mt5_gateway
    from services.account_service import account_service

    monkeypatch.setattr(mt5_gateway.gateway, "client", fake)
    monkeypatch.setattr(mt5_gateway.gateway, "_offset_provider", lambda: SERVER_OFFSET_HOURS)
    account_service.reset_identity_lock()
    import main

    yield TestClient(main.app)
    account_service.reset_identity_lock()


def test_api_account_instruments_watchlist(api):
    assert api.get("/account").json()["verification"]["verified_demo"] is True
    assert api.get("/instruments", params={"query": "eur"}).json()["instruments"][0]["symbol"] == "EURUSD"
    assert api.get("/instruments/NOPE").status_code == 404
    assert api.post("/watchlist", json={"symbol": "EURUSD"}).status_code == 200
    assert api.post("/watchlist", json={"symbol": "NOPE"}).status_code == 404
    assert "EURUSD" in [r["symbol"] for r in api.get("/watchlist").json()["watchlist"]]


def test_api_candles_validation(api):
    assert api.get("/candles/EURUSD", params={"timeframe": "M2"}).status_code == 422


def test_api_execution_defaults_to_signal_only(api):
    status = api.get("/execution/status").json()
    assert status["mode"]["effective"] == "SIGNAL_ONLY"
    assert status["live_auto"]["available"] is False


def test_api_kill_switch_activate_always_allowed(api, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_API_KEY", "secret-key-for-tests")
    assert api.post("/execution/kill-switch", json={"active": True, "reason": "test"}).json()["active"] is True
    assert api.post("/execution/kill-switch/release", json={"active": False}).status_code == 401
    released = api.post("/execution/kill-switch/release", json={"active": False, "reason": "ok"},
                        headers={"X-API-Key": "secret-key-for-tests"})
    assert released.json()["active"] is False


def test_api_risk_changes_need_key_in_demo_auto(api, monkeypatch):
    from services.execution_service import execution_service

    monkeypatch.setattr(execution_service, "mode", resolve_mode("DEMO_AUTO"))
    response = api.put("/risk/settings", json={"max_open_positions": 2})
    assert response.status_code == 403 and "TRADEPILOT_API_KEY" in response.json()["detail"]


def test_api_account_summary(api):
    summary = api.get("/account/summary").json()
    assert summary["account"]["verification"]["verified_demo"] is True
    assert summary["open_positions"] == 0
    assert summary["execution_mode"]["effective"] == "SIGNAL_ONLY"
    assert summary["daily_pnl"] is not None


def test_api_positions_and_analytics(api):
    assert api.get("/positions").json()["positions"] == []
    assert api.get("/analytics").json()["trade_count"] == 0


def test_websocket_sync_and_live_push(api):
    notification_service.publish("system", "Before", "Backlog", dedupe_key="before")
    with api.websocket_connect("/ws/notifications") as socket:
        sync = socket.receive_json()
        assert sync["type"] == "sync" and sync["notifications"][0]["title"] == "Before"
        notification_service.publish("system", "Live", "Pushed", dedupe_key="live")
        pushed = socket.receive_json()
        assert pushed["type"] == "notification" and pushed["notification"]["title"] == "Live"
        socket.send_text("ping")
        assert socket.receive_json() == {"type": "pong"}


def test_websocket_resync_since_id(api):
    first = notification_service.publish("system", "One", "1", dedupe_key="one")
    notification_service.publish("system", "Two", "2", dedupe_key="two")
    with api.websocket_connect(f"/ws/notifications?since_id={first['id']}") as socket:
        assert [n["title"] for n in socket.receive_json()["notifications"]] == ["Two"]


def test_websocket_rejects_cross_site_browser_origin(api, monkeypatch):
    from starlette.websockets import WebSocketDisconnect

    monkeypatch.delenv("TRADEPILOT_CORS_ORIGINS", raising=False)
    with pytest.raises(WebSocketDisconnect) as closed:
        with api.websocket_connect("/ws/notifications", headers={"origin": "https://evil.example"}) as socket:
            socket.receive_json()
    assert closed.value.code == 1008
    with api.websocket_connect("/ws/notifications", headers={"origin": "http://127.0.0.1:3000"}) as socket:
        assert socket.receive_json()["type"] == "sync"                 # the dashboard's own origin
    monkeypatch.setenv("TRADEPILOT_CORS_ORIGINS", "https://dash.example")
    with api.websocket_connect("/ws/notifications", headers={"origin": "https://dash.example/"}) as socket:
        assert socket.receive_json()["type"] == "sync"                 # configured origin


def test_websocket_default_origins_match_cors_defaults():
    import main
    from services.security import DEFAULT_WS_ORIGINS

    assert tuple(main.DEFAULT_CORS_ORIGINS) == DEFAULT_WS_ORIGINS


# ======================================================================
# SAFETY: order_send has exactly one gated path
# ======================================================================

def test_order_send_only_reachable_through_execution_service():
    backend = Path(__file__).resolve().parents[1] / "backend"
    hits = {}
    for path in backend.rglob("*.py"):
        if ".venv" in path.parts:
            continue
        text = path.read_text(encoding="utf-8")
        for needle in ("order_send(", "send_order("):
            if needle in text:
                hits.setdefault(needle, set()).add(path.name)
    assert hits["order_send("] == {"mt5_gateway.py"}
    assert hits["send_order("] == {"mt5_gateway.py", "execution_service.py"}


def test_gateway_refuses_direct_order_send(gw):
    with pytest.raises(PermissionError):
        gw.call("order_send", {})
    with pytest.raises(PermissionError):
        gw.send_order({}, authorised_by="someone_else")
