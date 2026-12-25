"""
Phase 2: alert quality: baseline initialisation, deduplication, cooldown, priority, expiry,
superseding, audit and delivery. SYNTHETIC snapshots plus the FakeMT5 scanner for repeated scans.
"""
from datetime import datetime, timedelta, timezone

import pytest

from services.elliott_wave import alerts, store
from services.elliott_wave.alerts import derive_events


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_DB_PATH", str(tmp_path / "ew.db"))
    store.reset_cache()
    yield
    store.reset_cache()


def _cand(cid="c1", **over):
    c = {"id": cid, "template": "C01", "name": "Impulse", "scale": "S2", "stage": 3, "expected_legs": 5,
         "lifecycle": "DEVELOPING", "certainty": "UNCERTAIN", "labels": [{"label": "3"}], "channel_breaks": [],
         "research_setup": None}
    c.update(over)
    return c


def _scen(sid="sc1", status="ACTIVE", digest="d1", zones=None):
    return {"scenario_id": sid, "role": "PRIMARY", "bias": "BULLISH", "status": status, "revision_digest": digest,
            "count_id": "c1", "path": [{"zones": zones or []}]}


def _snap(cands, sid="s1", scen=None, invalidated=None, bars=None, symbol="SYN", tf="H1"):
    return {"stream": {"symbol": symbol, "timeframe": tf, "category": None}, "snapshot_id": sid,
            "watermark_index": 50, "source_end": 0, "knowledge_time": 0, "chart": {"bars": bars or []},
            "profiles": {"CLASSIC_PROFILE": {"primary": cands[0] if cands else None, "alternates": cands[1:],
                                             "scenarios": scen or [], "invalidated": invalidated or []}}}


def _emit(prev, new):
    return alerts.emit_all(derive_events(prev, new))


def test_first_snapshot_is_baseline_not_notified():
    first = _snap([_cand("c1"), _cand("c2")], scen=[_scen()])
    out = _emit(None, first)
    assert out and all(r["emitted"] and r["baseline"] for r in out)
    feed = alerts.feed()
    assert feed["total"] == 0 and feed["unread"] == 0                     # nothing active, nothing unread
    base = alerts.feed(state="BASELINE")
    assert base["total"] == len(out)
    assert alerts.deliver_pending(publisher=lambda a: (_ for _ in ()).throw(AssertionError("sent")))["delivered"] == 0
    trail = alerts.audit_trail(base["items"][0]["id"])
    assert trail[0]["to_state"] == "BASELINE" and "pre-existing" in trail[0]["reason"]


def test_change_after_baseline_is_notified_and_delivered():
    first = _snap([_cand("c1")])
    _emit(None, first)
    second = _snap([_cand("c1", stage=4, labels=[{"label": "4"}]), _cand("c9")], sid="s2")
    out = _emit(first, second)
    assert out and not any(r["baseline"] for r in out)
    sent = []
    assert alerts.deliver_pending(publisher=sent.append)["delivered"] == len(out)
    assert {a["category"] for a in sent} == {"WAVE_CONFIRMATION", "PATTERN_FORMATION"}


def test_invalidation_and_data_alerts_are_never_baselined():
    ev = {"category": "INVALIDATION", "severity": "warning", "symbol": "SYN", "timeframe": "H1", "profile": None,
          "snapshot_id": "s1", "preview": False, "condition": "x", "title": "t", "message": "m",
          "condition_key": "k-inv", "evidence": [], "baseline": True}
    assert alerts.emit(ev)["baseline"] is False
    d = alerts.data_event("DATA_HEALTH", "warning", "no history", "t", key_parts=("a",))
    d["baseline"] = True
    assert alerts.emit(d)["baseline"] is False
    assert alerts.feed()["unread"] == 2


def test_duplicate_and_category_cooldown():
    first, second = _snap([_cand("c1")]), _snap([_cand("c1"), _cand("c2")], sid="s2")
    _emit(None, first)
    out = _emit(first, second)
    again = _emit(first, second)                                         # identical evaluation repeated
    assert out[0]["emitted"] and not again[0]["emitted"] and "Duplicate" in again[0]["reason"]
    # Same condition on a later snapshot inside the 24 h formation cooldown: folded, not re-notified.
    third = _snap([_cand("c1"), _cand("c2")], sid="s3")
    folded = alerts.emit(dict(derive_events(first, third)[0]))
    assert folded["emitted"] is False and folded["repeat_count"] == 1


def test_priority_classes():
    p = lambda **e: alerts.priority(dict({"severity": "info", "category": "PATTERN_FORMATION", "title": "",  # noqa
                                          "condition": ""}, **e))
    assert p(category="INVALIDATION", severity="warning") == 1
    assert p(category="DATA_HEALTH", severity="warning") == 1
    assert p(category="WAVE_CONFIRMATION", severity="success") == 2
    assert p(category="CHANNEL", title="SYN H1: x channel K3 broken above") == 2
    assert p() == 3 and p(category="FIBONACCI_ZONE") == 3


def test_informational_alerts_expire_important_ones_do_not():
    old = datetime.now(timezone.utc) - timedelta(days=30)
    first = _snap([_cand("c1")])
    _emit(None, first)
    ev = derive_events(first, _snap([_cand("c1"), _cand("c2")], sid="s2"))[0]
    info_id = alerts.emit(ev, now=old)["alert_id"]
    inv = {"category": "INVALIDATION", "severity": "warning", "symbol": "SYN", "timeframe": "H1", "profile": None,
           "snapshot_id": "s9", "preview": False, "condition": "x", "title": "t", "message": "m",
           "condition_key": "k-inv2", "evidence": []}
    inv_id = alerts.emit(inv, now=old)["alert_id"]
    assert alerts.expire_alerts() >= 1
    states = {a["id"]: a["state"] for a in alerts.feed(active_only=False)["items"]}
    assert states[info_id] == "EXPIRED" and states[inv_id] == "NEW"


def test_invalidation_supersedes_alerts_of_that_count():
    first = _snap([_cand("c1")])
    _emit(None, first)
    second = _snap([_cand("c1", stage=4, labels=[{"label": "4"}])], sid="s2")
    _emit(first, second)
    conf = alerts.feed(category="WAVE_CONFIRMATION")["items"][0]
    third = _snap([], sid="s3", invalidated=[dict(_cand("c1"), invalidated_by={"rule_id": "CLEAR4"})])
    out = _emit(second, third)
    inv = next(r for r in out if r["emitted"])
    assert inv["superseded"] >= 1
    after = {a["id"]: a["state"] for a in alerts.feed(active_only=False)["items"]}
    assert after[conf["id"]] == "SUPERSEDED"
    assert alerts.audit_trail(conf["id"])[-1]["to_state"] == "SUPERSEDED"


def test_scenario_invalidation_supersedes_its_zone_alerts():
    z = [{"low": 1.0, "high": 2.0, "evidence_id": "FC:1"}]
    bar = [{"o": 1.5, "h": 1.6, "l": 1.4, "c": 1.5}]
    first = _snap([_cand("c1")], scen=[_scen(zones=z)])
    _emit(None, first)
    second = _snap([_cand("c1")], sid="s2", scen=[_scen(zones=z, digest="d1")], bars=bar)
    _emit(first, second)
    zone = alerts.feed(category="FIBONACCI_ZONE")["items"][0]
    third = _snap([_cand("c1")], sid="s3", scen=[_scen(status="INVALIDATED", zones=z)])
    _emit(second, third)
    states = {a["id"]: a["state"] for a in alerts.feed(active_only=False)["items"]}
    assert states[zone["id"]] == "SUPERSEDED"
    scen = alerts.feed(category="SCENARIO")["items"][0]
    assert scen["priority"] == 1 and "invalidated" in scen["title"]


def test_high_volume_first_scan_produces_no_active_alerts():
    for i in range(60):
        snap = _snap([_cand(f"c{j}") for j in range(4)], sid=f"s{i}", scen=[_scen(f"sc{i}")], symbol=f"S{i}")
        _emit(None, snap)
    feed = alerts.feed()
    assert feed["total"] == 0 and feed["by_state"]["BASELINE"] == 60 * 5


def test_operator_actions_are_audited():
    d = alerts.data_event("DATA_HEALTH", "warning", "gap", "t", key_parts=("b",))
    aid = alerts.emit(d)["alert_id"]
    alerts.mark_read([aid])
    alerts.acknowledge([aid])
    alerts.resolve([aid])
    assert [t["to_state"] for t in alerts.audit_trail(aid)] == ["NEW", "READ", "ACKNOWLEDGED", "RESOLVED"]


def test_baseline_can_be_disabled_by_preference():
    alerts.set_prefs("global", {"baseline_first_scan": False})
    out = _emit(None, _snap([_cand("c1")]))
    assert out and not any(r["baseline"] for r in out)
    assert alerts.feed()["unread"] == len(out)


# ---------------------------------------------------------------- scanner-level (FakeMT5)

def _scanner():
    from fake_mt5 import FakeMT5
    from services.mt5_gateway import MT5Gateway
    from services.elliott_wave.mt5_port import ReadOnlyMT5Port
    from services.elliott_wave.scanner import Scanner, ScannerConfig

    fake = FakeMT5()
    port = ReadOnlyMT5Port(MT5Gateway(client=fake, offset_provider=lambda: 2.0), allow_symbol_select=False)
    cfg = ScannerConfig(timeframes=("H4", "H1"), history_bars=400, min_bars=100, batch_size=10,
                        hidden_symbol_history=True)
    return fake, port, cfg, Scanner(port=port, config=cfg)


def test_repeated_scans_and_restart_create_no_duplicate_alerts():
    from services.elliott_wave.scanner import Scanner

    fake, port, cfg, sc = _scanner()
    sc.run_full()
    total_after_first = alerts.feed(active_only=False)["total"]
    assert alerts.feed(category="PATTERN_FORMATION")["total"] == 0          # first scan: baseline only
    sc.run_full()                                                            # same data again
    assert alerts.feed(active_only=False)["total"] == total_after_first
    restarted = Scanner(port=port, config=cfg)                                # simulated process restart
    restarted.run_full()
    assert alerts.feed(active_only=False)["total"] == total_after_first


def test_missing_market_data_raises_one_aggregated_alert():
    fake, port, cfg, sc = _scanner()
    fake.symbols = {k: v._replace(visible=True) for k, v in fake.symbols.items()}   # in Market Watch
    fake.copy_rates_from_pos = lambda *a, **k: None                                 # but no history
    sc.run_full()
    health = [a for a in alerts.feed(category="DATA_HEALTH")["items"] if "returned no history" in a["title"]]
    assert len(health) == 1 and health[0]["priority"] == 1
    sc.run_full()                                                            # still missing: folded, not repeated
    health = [a for a in alerts.feed(category="DATA_HEALTH")["items"] if "returned no history" in a["title"]]
    assert len(health) == 1
