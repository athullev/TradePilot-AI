"""
Alert categories completed during final validation: channel wick excursion and re-entry
(computed by D4 break_events, previously not alerted) and research-setup rejection /
cancellation / expiry of a tracked setup. SYNTHETIC snapshots.
"""
from services.elliott_wave.alerts import derive_events


def _snap(cands, watermark=50):
    return {"stream": {"symbol": "SYN", "timeframe": "H1", "category": None}, "snapshot_id": f"s{watermark}",
            "watermark_index": watermark, "source_end": 0, "knowledge_time": 0,
            "profiles": {"CLASSIC_PROFILE": {"primary": cands[0] if cands else None, "alternates": cands[1:],
                                             "scenarios": [], "invalidated": []}}}


def _cand(**over):
    c = {"id": "cand1", "template": "C01", "name": "Impulse", "scale": "S2", "stage": 3, "expected_legs": 5,
         "lifecycle": "DEVELOPING", "certainty": "UNCERTAIN", "labels": [{"label": "3"}], "channel_breaks": [],
         "research_setup": None}
    c.update(over)
    return c


def _brk(kind, index, side="above"):
    return [{"channel_id": "K3:2-4|3", "construction": "K3", "pages": "28-29",
             "events": [{"type": kind, "side": side, "index": index}]}]


def _chan(ev):
    return [e for e in ev if e["category"] == "CHANNEL"]


def test_wick_excursion_alert_latest_bar_once():
    ev = _chan(derive_events(_snap([_cand()]), _snap([_cand(channel_breaks=_brk("WICK_EXCURSION", 50))])))
    assert len(ev) == 1 and "wick excursion" in ev[0]["title"].lower()
    same = _snap([_cand(channel_breaks=_brk("WICK_EXCURSION", 50))])
    assert not _chan(derive_events(same, same))
    assert not _chan(derive_events(None, _snap([_cand(channel_breaks=_brk("WICK_EXCURSION", 49))])))


def test_reentry_alert_latest_bar_once():
    ev = _chan(derive_events(_snap([_cand()]), _snap([_cand(channel_breaks=_brk("RE_ENTRY", 50, "below"))])))
    assert len(ev) == 1 and "re-entry" in ev[0]["title"].lower()
    assert ev[0]["condition_key"] != _chan(derive_events(
        _snap([_cand()]), _snap([_cand(channel_breaks=_brk("SUSTAINED_BREAK", 50, "below"))])))[0]["condition_key"]


def _setup(outcome, key="k1"):
    return {"outcome": outcome, "dedupe_key": key, "branch": "1-2", "reason": f"{outcome} reason",
            "mode": "ANALYSIS_ONLY"}


def _rs(ev):
    return [e for e in ev if e["category"] == "RESEARCH_SETUP"]


def test_tracked_setup_expiry_rejection_and_cancellation_alert():
    for old, new, word in (("WATCH", "EXPIRED", "expired"), ("WATCH", "REJECT", "rejected"),
                           ("SIMULATED_QUALIFIED", "CANCELLED", "cancelled"), ("WATCH", "CANCELLED", "cancelled")):
        ev = _rs(derive_events(_snap([_cand(research_setup=_setup(old))]),
                               _snap([_cand(research_setup=_setup(new, "k2"))])))
        assert len(ev) == 1 and word in ev[0]["title"].lower(), (old, new)
        assert "simulation only" in ev[0]["title"].lower()


def test_untracked_rejection_is_not_alerted():
    # A prefix that never reached WATCH / QUALIFIED is not a setup: no rejection noise.
    assert not _rs(derive_events(_snap([_cand()]), _snap([_cand(research_setup=_setup("REJECT"))])))
    assert not _rs(derive_events(None, _snap([_cand(research_setup=_setup("EXPIRED"))])))
    same = _snap([_cand(research_setup=_setup("EXPIRED"))])
    assert not _rs(derive_events(same, same))
