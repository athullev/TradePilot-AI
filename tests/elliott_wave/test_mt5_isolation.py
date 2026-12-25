"""
Phase 1: MT5 isolation and stability. SYNTHETIC: every test runs a real worker PROCESS with the
fake backend in ``fake_mt5_backend.py``. No real terminal is touched (the real backend refuses to
start inside pytest; see ``test_real_backend_never_starts_in_tests``).
"""

import os
import threading
import time

import pytest

from services.elliott_wave import alerts, store
from services.elliott_wave.mt5_isolation import REAL_BACKEND, IsolatedMT5Gateway, IsolationError
from services.elliott_wave.mt5_port import ForbiddenCallError, ReadOnlyMT5Port
from services.elliott_wave.scanner import Scanner, ScannerConfig, stream_key


def spec(**kw):
    return ("fake_mt5_backend", "make", kw)


@pytest.fixture
def make_gw():
    made = []

    def factory(call_timeout=2.0, backoff_initial=0.6, **kw):
        gw = IsolatedMT5Gateway(spec(**kw), call_timeout=call_timeout, backoff_initial=backoff_initial,
                                backoff_max=5.0, min_interval=0.02,
                                start_timeout=60)
        made.append(gw)
        return gw

    yield factory
    for gw in made:
        gw.close()


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(tmp_path / "ew.db"))
    store.reset_cache()
    yield
    store.reset_cache()


def test_real_backend_never_starts_in_tests():
    gw = IsolatedMT5Gateway(REAL_BACKEND)
    with pytest.raises(IsolationError) as info:
        gw.call("terminal_info")
    assert info.value.error["class"] == "TEST_GUARD"
    assert gw._proc is None


def test_default_port_uses_isolated_gateway_not_host_gateway(monkeypatch):
    monkeypatch.delenv("TRADEPILOT_ELLIOTT_MT5_ISOLATION", raising=False)
    from services.elliott_wave import mt5_isolation
    monkeypatch.setattr(mt5_isolation, "_shared", None)
    port = ReadOnlyMT5Port()
    assert isinstance(port.gateway, IsolatedMT5Gateway)      # the host MT5Gateway lock is never taken
    status = port.status()                                    # real worker refused in tests -> reported
    assert status["state"] == "UNAVAILABLE" and status["reason"] == "TEST_GUARD"
    mt5_isolation.close_shared_gateway()


def test_normal_and_slow_calls_answer(make_gw):
    gw = make_gw(delay=0.3)
    t = time.monotonic()
    assert gw.call("terminal_info")["connected"] is True
    assert len(gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 50)) == 50
    assert time.monotonic() - t < 10
    assert gw.client.TIMEFRAME_H1 == 16385            # constants reported by the worker
    assert gw.health()["state"] == "READY"


def test_hung_call_is_bounded_worker_killed_circuit_opens_then_recovers(make_gw):
    gw = make_gw(hang_on=("EURUSD",), call_timeout=1.5, backoff_initial=1.0)
    gw.call("terminal_info")
    pid_proc = gw._proc
    t = time.monotonic()
    with pytest.raises(IsolationError) as info:
        gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 50)
    elapsed = time.monotonic() - t
    assert info.value.error["class"] == "CALL_TIMEOUT"
    assert elapsed < 1.5 + 5.0                    # bounded: timeout plus kill/join
    assert not pid_proc.is_alive()                # the hung call is not left running anywhere
    # Circuit open: immediate refusal, no new worker, no queueing.
    t = time.monotonic()
    with pytest.raises(IsolationError) as again:
        gw.call("terminal_info")
    assert again.value.error["class"] == "CIRCUIT_OPEN" and time.monotonic() - t < 0.5
    assert gw.health()["state"] == "CIRCUIT_OPEN"
    time.sleep(1.1)
    assert gw.call("terminal_info")["connected"] is True         # recovered with a fresh worker
    assert gw.stats["worker_restarts"] == 2 and gw.stats["timeouts"] == 1


def test_retry_storm_is_refused_and_backoff_grows(make_gw):
    gw = make_gw(hang_on=("EURUSD",), call_timeout=1.0, backoff_initial=0.8)
    with pytest.raises(IsolationError):
        gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 10)
    starts = gw.stats["worker_restarts"]
    for _ in range(50):
        with pytest.raises(IsolationError) as info:
            gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 10)
        assert info.value.error["class"] == "CIRCUIT_OPEN"
    assert gw.stats["worker_restarts"] == starts and gw.stats["circuit_rejections"] == 50
    first = gw.last_failure["backoff_seconds"]
    time.sleep(first + 0.1)
    with pytest.raises(IsolationError):            # same hang again -> longer back-off
        gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 10)
    assert gw.last_failure["backoff_seconds"] == pytest.approx(first * 2)


def test_worker_crash_is_isolated_and_recovers(make_gw):
    gw = make_gw(crash_on=("GBPUSD",), backoff_initial=0.5)
    with pytest.raises(IsolationError) as info:
        gw.call("copy_rates_from_pos", "GBPUSD", 16385, 0, 10)
    assert info.value.error["class"] in ("WORKER_CRASHED", "CALL_TIMEOUT")
    time.sleep(0.6)
    assert len(gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 10)) == 10


def test_worker_refuses_order_functions_even_if_port_is_bypassed(make_gw):
    gw = make_gw()
    for name in ("order_send", "order_check", "positions_get", "account_info", "login", "initialize"):
        with pytest.raises(PermissionError):
            gw.call(name, {})
    port = ReadOnlyMT5Port(gw, allow_symbol_select=False)
    with pytest.raises(ForbiddenCallError):
        port._call("order_send", {})
    assert gw.stats["forbidden"] == 6


def test_concurrent_requests_are_serialized_and_throttled(make_gw):
    gw = make_gw(delay=0.05)
    gw.min_interval = 0.1
    errors = []

    def worker():
        try:
            for _ in range(3):
                gw.call("copy_rates_from_pos", "EURUSD", 16385, 0, 20)
        except Exception as error:  # pragma: no cover
            errors.append(error)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for th in threads:
        th.start()
    for th in threads:
        th.join(60)
    assert not errors
    timeline = [e for e in gw.call("version") if e[0] == "copy_rates_from_pos"]
    assert len(timeline) == 12
    for (_, s1, e1), (_, s2, _) in zip(timeline, timeline[1:]):
        assert s2 >= e1                       # never overlapping inside the terminal
        assert s2 - s1 >= 0.1 - 0.01          # throttled


def test_invalid_symbol_and_missing_history_are_reported_not_raised(make_gw):
    gw = make_gw(empty_on=("GBPUSD",))
    port = ReadOnlyMT5Port(gw, allow_symbol_select=False)
    bad = port.rates("NOPE", "H1", 50)
    assert bad.bars == [] and bad.error["class"] == "NOT_FOUND"
    empty = port.rates("GBPUSD", "H1", 50)
    assert empty.bars == [] and empty.error is not None
    assert port.symbol_visible("NOPE") is None


def test_status_never_queues_behind_a_hung_call(make_gw):
    gw = make_gw(hang_on=("EURUSD",), call_timeout=4.0)
    port = ReadOnlyMT5Port(gw, allow_symbol_select=False)
    assert port.status()["state"] == "CONNECTED"
    hung = threading.Thread(target=lambda: port.rates("EURUSD", "H1", 10))
    hung.start()
    time.sleep(0.5)
    t = time.monotonic()
    status = port.status()
    assert status["state"] == "BUSY" and time.monotonic() - t < 0.5
    assert status["last_known"]["connected"] is True
    hung.join(15)


def _scanner(gw, **cfg):
    port = ReadOnlyMT5Port(gw, allow_symbol_select=False)
    config = ScannerConfig(timeframes=("H1",), history_bars=200, min_bars=100, batch_size=10, **cfg)
    return Scanner(port=port, config=config)


def test_hidden_symbols_get_no_history_request(make_gw):
    gw = make_gw(visible=("EURUSD", "GBPUSD"))
    sc = _scanner(gw)
    sc.run_full()
    assert store.get_instrument("AAPL")["state"] == "SELECTION_REQUIRED"
    calls = gw.call("version")
    rates_symbols = [c for c in calls if c[0] == "copy_rates_from_pos"]
    assert len(rates_symbols) == 2            # EURUSD and GBPUSD only; AAPL never requested
    assert store.get_instrument("EURUSD")["state"] in ("ANALYSED", "NO_LIVE_QUOTE", "MARKET_CLOSED")


def test_stall_stops_batch_keeps_checkpoint_and_resumes(make_gw, tmp_path):
    marker = tmp_path / "hang"
    marker.write_text("GBPUSD")
    gw = make_gw(hang_once_file=str(marker), call_timeout=1.5, backoff_initial=1.0)
    sc = _scanner(gw)
    assert sc.discover()["ok"]
    first = sc.run_batch()
    assert first["backoff"]["class"] == "CALL_TIMEOUT"
    stopped_at = first["cursor"]
    assert first["finished"] is False
    assert store.get_stream(stream_key(sc.config, "GBPUSD", "H1"))["state"] == "WAITING_FOR_HISTORY"
    assert sc.progress["state"] == "BACKOFF"
    assert any("MT5 access paused" in a["title"] for a in alerts.feed(limit=50)["items"])
    # While the circuit is open the next batch stops immediately without touching the terminal.
    blocked = sc.run_batch()
    assert blocked["backoff"]["class"] == "CIRCUIT_OPEN" and blocked["cursor"] == stopped_at
    time.sleep(1.1)
    store.upsert_stream(stream_key(sc.config, "GBPUSD", "H1"), "GBPUSD", "H1", next_due_at=0)
    resumed = sc.run_batch()                     # same run id, continues from the checkpoint
    assert resumed["run_id"] == first["run_id"] and resumed["cursor"] > stopped_at
    assert resumed["backoff"] is None


def test_scanner_job_lock_and_cross_process_lease(make_gw):
    gw = make_gw()
    sc = _scanner(gw)
    sc.discover()
    assert store.acquire_lease("scanner", "other-process", 60, time.time())
    busy = sc.run_batch()
    assert busy["busy"] is True and busy["processed"] == 0
    # An expired lease (crashed holder) is taken over.
    assert store.acquire_lease("scanner", "other-process", -1, time.time())
    assert sc.run_batch()["busy"] is False
    # In-process: a second concurrent batch returns busy instead of waiting.
    sc._busy.acquire()
    try:
        assert sc.run_batch()["busy"] is True
    finally:
        sc._busy.release()


def test_shutdown_stops_worker_and_is_idempotent(make_gw):
    gw = make_gw()
    gw.call("terminal_info")
    proc = gw._proc
    t = time.monotonic()
    gw.close()
    gw.close()
    assert not proc.is_alive() and time.monotonic() - t < 6
    assert gw.health()["state"] == "IDLE"
