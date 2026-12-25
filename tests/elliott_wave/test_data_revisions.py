"""
Historical-data revisions and duplicate rows (spec C5 correction policy, F-T06):
"Changes to historical bars enter quarantine", "ordinary backfills cannot revise confirmed
history", "Reject contradictory duplicates. Collapse identical repeats". FakeMT5, SYNTHETIC.
"""
import time

import pytest

from services.elliott_wave import alerts, scanner, store
from services.elliott_wave.mt5_port import ReadOnlyMT5Port
from services.elliott_wave.scanner import Scanner, ScannerConfig
from services.mt5_gateway import MT5Gateway

from fake_mt5 import SERVER_OFFSET_HOURS, FakeMT5
from synthetic import bars_through, nested_impulse

H1 = 16385
KEY = "MT5|EURUSD|H1|BID"


def _load(fake, n_drop=0):
    bars = bars_through(nested_impulse(100, 200, 2) + [170, 185, 150], bars_per_leg=6, seed=1, tick=0.01)
    # Bars on the fake terminal's SERVER clock (UTC + SERVER_OFFSET_HOURS), ending a few hours before
    # the fake's latest tick so that every loaded and appended bar is genuinely complete.
    end = ((int(time.time()) + SERVER_OFFSET_HOURS * 3600) // 3600) * 3600 - 4 * 3600
    start = end - (len(bars) - 1) * 3600
    rows = [(start + i * 3600, b.open, b.high, b.low, b.close, 100) for i, b in enumerate(bars)]
    fake.set_rates("EURUSD", H1, rows[: len(rows) - n_drop] if n_drop else rows)
    return rows


@pytest.fixture
def env():
    fake = FakeMT5()
    rows = _load(fake, n_drop=1)          # the newest bar arrives later
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0), allow_symbol_select=False)
    sc = Scanner(port=port, config=ScannerConfig(timeframes=("H1",), history_bars=400, min_bars=100, batch_size=5,
                                                     hidden_symbol_history=True))
    sc.discover()
    yield fake, sc, rows
    sc.stop()


def _append_new_bar(fake, rows):
    t, o, h, l, c, v = rows[-1]
    fake.rates[("EURUSD", H1)].append({"time": int(t + 2 * 3600), "open": o, "high": h, "low": l, "close": c,
                                       "tick_volume": v, "spread": 10, "real_volume": 0})


def test_contradictory_duplicate_rows_are_rejected(env):
    fake, sc, _ = env
    data = fake.rates[("EURUSD", H1)]
    clash = dict(data[-30], high=data[-30]["high"] + 1.0)
    data.insert(len(data) - 29, clash)  # same timestamp, different OHLC
    res = sc.port.rates("EURUSD", "H1", 400)
    assert not res.bars and res.error["class"] == "CONTRADICTORY_DUPLICATE"


def test_identical_duplicate_rows_collapse(env):
    fake, sc, _ = env
    data = fake.rates[("EURUSD", H1)]
    data.insert(len(data) - 29, dict(data[-30]))
    res = sc.port.rates("EURUSD", "H1", 400)
    assert res.error is None and res.duplicates_collapsed == 1
    assert len({b.time for b in res.bars}) == len(res.bars)


def test_revised_history_is_quarantined_not_silently_reanalysed(env):
    fake, sc, rows = env
    sc.scan_symbol("EURUSD")
    first = store.get_stream(KEY)
    assert first["state"] == "ANALYSED"
    data = fake.rates[("EURUSD", H1)]
    data[-60] = dict(data[-60], high=data[-60]["high"] + 0.5)  # broker revises an old completed bar
    _append_new_bar(fake, rows)                                 # and a new bar would trigger analysis
    out = sc.scan_symbol("EURUSD")
    s = store.get_stream(KEY)
    assert s["state"] == "QUARANTINED" and out["timeframes"]["H1"] == "QUARANTINED"
    assert s["latest_snapshot_id"] == first["latest_snapshot_id"]   # previous output stays published
    assert "earliest affected" in s["reason"]
    assert any("quarantine" in a["title"].lower() for a in alerts.feed(category="DATA_HEALTH")["items"])
    # a further pass does not silently resume
    sc.scan_symbol("EURUSD")
    assert store.get_stream(KEY)["state"] == "QUARANTINED"


def test_release_requires_reason_and_forks_a_new_snapshot(env):
    fake, sc, rows = env
    sc.scan_symbol("EURUSD")
    old = store.get_stream(KEY)["latest_snapshot_id"]
    data = fake.rates[("EURUSD", H1)]
    data[-60] = dict(data[-60], low=data[-60]["low"] - 0.5)
    _append_new_bar(fake, rows)
    sc.scan_symbol("EURUSD")
    with pytest.raises(ValueError):
        scanner.release_quarantine(KEY, "")
    scanner.release_quarantine(KEY, "Broker confirmed corrected history (operator review).")
    sc.scan_symbol("EURUSD")
    s = store.get_stream(KEY)
    assert s["state"] == "ANALYSED" and s["latest_snapshot_id"] != old
    assert store.get_snapshot(old) is not None                       # old revision stays readable


def test_new_bar_without_revision_is_analysed(env):
    fake, sc, rows = env
    sc.scan_symbol("EURUSD")
    old = store.get_stream(KEY)["latest_snapshot_id"]
    _append_new_bar(fake, rows)
    sc.scan_symbol("EURUSD")
    s = store.get_stream(KEY)
    assert s["state"] == "ANALYSED" and s["latest_snapshot_id"] != old


def test_quarantine_api_lists_and_releases(env, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import api_elliott_wave

    fake, sc, rows = env
    sc.scan_symbol("EURUSD")
    data = fake.rates[("EURUSD", H1)]
    data[-60] = dict(data[-60], close=data[-60]["close"] + 0.3)
    _append_new_bar(fake, rows)
    sc.scan_symbol("EURUSD")
    app = FastAPI()
    app.include_router(api_elliott_wave.router)
    client = TestClient(app)
    prefix = api_elliott_wave.router.prefix
    listed = client.get(prefix + "/scanner/quarantine").json()["items"]
    assert [i["stream_key"] for i in listed] == [KEY]
    bad = client.post(prefix + "/scanner/quarantine/release", json={"stream_key": KEY, "reason": "x"})
    assert bad.status_code == 422
    ok = client.post(prefix + "/scanner/quarantine/release",
                     json={"stream_key": KEY, "reason": "Operator reviewed corrected broker history."})
    assert ok.status_code == 200 and store.get_stream(KEY)["state"] == "ELIGIBLE"
