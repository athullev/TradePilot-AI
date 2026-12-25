"""
Phase 4: scanner scalability controls: O(1)-query queue, Market Watch ordering, zero terminal calls
for symbols discovery marks hidden, memory guard with checkpoint, batch metrics, failure isolation.
FakeMT5 only.
"""
import pytest

from services.elliott_wave import scanner as scanner_mod
from services.elliott_wave import store


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(tmp_path / "ew.db"))
    store.reset_cache()
    yield
    store.reset_cache()


class Counting:
    """Wraps FakeMT5 and counts every terminal call by name."""

    def __init__(self, fake):
        self._fake, self.calls = fake, []

    def __getattr__(self, name):
        attr = getattr(self._fake, name)
        if callable(attr):
            def wrapped(*a, **k):
                self.calls.append((name, a[0] if a else None))
                return attr(*a, **k)
            return wrapped
        return attr


def _make(visible=(), **cfg):
    from fake_mt5 import FakeMT5
    from services.mt5_gateway import MT5Gateway
    from services.elliott_wave.mt5_port import ReadOnlyMT5Port
    from services.elliott_wave.scanner import Scanner, ScannerConfig

    fake = FakeMT5()
    fake.symbols = {k: v._replace(visible=k in visible) for k, v in fake.symbols.items()}
    client = Counting(fake)
    port = ReadOnlyMT5Port(MT5Gateway(client=client, offset_provider=lambda: 2.0), allow_symbol_select=False)
    config = ScannerConfig(**dict(dict(timeframes=("H4", "H1"), history_bars=400, min_bars=100, batch_size=50), **cfg))
    return fake, client, Scanner(port=port, config=config)


def test_hidden_symbols_cost_no_terminal_calls_and_visible_go_first():
    fake, client, sc = _make(visible=("EURUSD",))
    sc.discover()
    queue = sc._queue()
    assert queue[0] == "EURUSD"
    client.calls.clear()
    sc.run_batch()
    touched = {sym for name, sym in client.calls if name not in ("terminal_info", "version", "last_error")}
    assert touched == {"EURUSD"}                                    # hidden symbols: not one call each
    hidden = [s for s in queue if s != "EURUSD"]
    assert all(store.get_stream(f"MT5|{s}|H1|BID")["state"] == "SELECTION_REQUIRED" for s in hidden)


def test_queue_uses_constant_number_of_queries(monkeypatch):
    fake, client, sc = _make()
    sc.discover()
    calls = {"n": 0}
    real = store.list_streams

    def counting(*a, **k):
        calls["n"] += 1
        return real(*a, **k)
    monkeypatch.setattr(store, "list_streams", counting)
    sc._queue()
    assert calls["n"] == 1


def test_memory_limit_pauses_batch_and_keeps_checkpoint(monkeypatch):
    fake, client, sc = _make(visible=tuple(), max_memory_mb=100.0)
    sc.discover()
    monkeypatch.setattr(scanner_mod, "process_memory_mb", lambda: 5000.0)
    r = sc.run_batch()
    assert r["memory_limit"]["class"] == "MEMORY_LIMIT" and r["processed"] == 0 and not r["finished"]
    assert sc.progress["state"] == "MEMORY_LIMIT"
    monkeypatch.setattr(scanner_mod, "process_memory_mb", lambda: 50.0)
    r2 = sc.run_batch()
    assert r2["run_id"] == r["run_id"] and r2["processed"] > 0       # resumed from the same checkpoint


def test_batch_metrics_and_failure_isolation(monkeypatch):
    fake, client, sc = _make(visible=("EURUSD", "US30"))
    sc.discover()
    real = sc._scan_symbol

    def flaky(symbol, meta):
        if symbol == "US30":
            raise RuntimeError("synthetic failure")
        return real(symbol, meta)
    monkeypatch.setattr(sc, "_scan_symbol", flaky)
    r = sc.run_batch()
    states = {x["symbol"]: x["state"] for x in r["results"]}
    assert states["US30"] == "ERROR" and states["EURUSD"] not in ("ERROR", None)   # processed, not poisoned
    m = r["metrics"]
    assert m["symbols"] == len(r["results"]) and m["errors"] == 1 and m["p50_s"] is not None
    assert m["p95_s"] >= m["p50_s"] and m["max_s"] >= m["p95_s"]


def test_process_memory_probe_returns_a_plausible_value():
    mb = scanner_mod.process_memory_mb()
    assert mb is None or 1.0 < mb < 100_000


def test_api_reads_do_not_wait_for_the_writer_lock():
    import threading
    import time

    store.set_setting("probe", {"x": 1})
    held, release = threading.Event(), threading.Event()

    def writer():
        with store.connect() as c:                      # holds the in-process writer lock
            c.execute("INSERT OR REPLACE INTO ew_settings VALUES ('w', '1', 'now')")
            held.set()
            release.wait(5)
    t = threading.Thread(target=writer)
    t.start()
    held.wait(5)
    t0 = time.perf_counter()
    assert store.get_setting("probe") == {"x": 1}
    store.list_streams(limit=10)
    from services.elliott_wave import alerts
    alerts.feed(limit=5)
    waited = time.perf_counter() - t0
    release.set()
    t.join()
    assert waited < 1.0                                  # previously blocked until the writer finished


def test_read_connection_refuses_writes():
    import sqlite3

    store.get_setting("init")
    with pytest.raises(sqlite3.OperationalError):
        with store.read() as c:
            c.execute("INSERT INTO ew_settings VALUES ('x', '1', 'now')")


def test_feed_hides_past_lifetime_alerts_before_expiry_write(monkeypatch):
    from datetime import datetime, timedelta, timezone
    from services.elliott_wave import alerts

    monkeypatch.setattr(alerts, "_maybe_expire", lambda: None)   # expiry write not yet run
    ev = alerts.data_event("DATA_HEALTH", "info", "gap", "t", key_parts=("old",))
    alerts.emit(ev, now=datetime.now(timezone.utc) - timedelta(days=5))
    assert alerts.feed()["total"] == 0
    assert alerts.feed(active_only=False)["total"] == 1


def test_daily_stream_is_not_fresh_when_the_quote_is_old():
    from services.elliott_wave.broker_time import BrokerClock, classify_freshness

    day = 86400
    last = 1_800_000_000 - (1_800_000_000 % day) - day          # yesterday's completed D1 bar
    server_now = last + day + 60
    host = server_now + 12 * 3600                                # quote 12 h old (holiday)
    r = classify_freshness(last, day, server_now, BrokerClock("UTC", 0.0), host, quote_live_seconds=3 * 900)
    assert r["freshness"] == "MARKET_CLOSED"


def test_standalone_runner_bounded_batches(monkeypatch):
    import threading

    from services.elliott_wave import mt5_isolation, run_scanner

    calls = []

    class Stub:
        def __init__(self):
            self._stop = threading.Event()
            self.config = type("C", (), {"loop_interval_seconds": 0})()

        def discover(self):
            calls.append("discover")

        def run_batch(self):
            calls.append("batch")
            n = calls.count("batch")
            return {"run_id": "r", "processed": 1, "cursor": n, "total": 5, "finished": n >= 3}

    monkeypatch.setattr(scanner_mod, "Scanner", Stub)
    monkeypatch.setattr(mt5_isolation, "close_shared_gateway", lambda: calls.append("closed"))
    assert run_scanner.main(["--max-batches", "10"]) == 0
    assert calls == ["discover", "batch", "batch", "batch", "closed"]   # stops when the run finishes


def test_hidden_symbol_recorded_once_then_leaves_queue_until_visible():
    fake, client, sc = _make(visible=("EURUSD",))
    sc.discover()
    sc.run_batch()
    assert store.get_instrument("AAPL")["state"] == "SELECTION_REQUIRED"
    assert "AAPL" not in sc._queue()                                   # nothing to do while hidden
    fake.symbols["AAPL"] = fake.symbols["AAPL"]._replace(visible=True)  # operator adds it to Market Watch
    sc.discover()
    assert sc._queue()[0] in ("AAPL", "EURUSD") and "AAPL" in sc._queue()   # due immediately


def test_discovery_write_transactions_do_not_grow_with_universe(monkeypatch):
    from fake_mt5 import make_symbol

    counts = {}
    for n in (20, 400):
        store.reset_cache()
        monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(__import__("tempfile").mkdtemp()) + "/ew.db")
        fake, client, sc = _make()
        fake.symbols = {f"SYM{i:04d}": make_symbol(f"SYM{i:04d}") for i in range(n)}
        real = store.connect
        seen = {"n": 0}

        def counting():
            seen["n"] += 1
            return real()
        monkeypatch.setattr(store, "connect", counting)
        sc.discover()
        monkeypatch.setattr(store, "connect", real)
        counts[n] = seen["n"]
    assert counts[400] == counts[20] and counts[400] < 15, counts
