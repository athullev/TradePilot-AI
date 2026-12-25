"""
P2 source-mapped evidence features (APPROVED_REMEDIATION_DESIGN.md §2.3), SYNTHETIC data.

FA / FAz (p33; spec D11), FX for X1/X2 (p34; spec D12), K7 wiring (p31; spec D5).
All are evidence only: they never change eligibility, certainty or ranking validity.
"""

from decimal import Decimal as D

from services.elliott_wave import fibonacci
from services.elliott_wave.counting import BarIndex, Counter, profile_specs
from services.elliott_wave.fibonacci import AFTER_IMPULSE, projections_for
from services.elliott_wave.records import Pivot, PivotKind, PivotStatus

from synthetic import bars_through

IMPULSE_CTX = {"IMPULSE_START": D(100), "IMPULSE_P4": D(130), "IMPULSE_END": D(150), "impulse_s": 1}


def rows(records, row):
    return {r["evidence_id"]: r for r in records if r["row"] == row}


# ---------------------------------------------------------------- FA / FAz

def test_fa_faz_targets_after_a_verified_prior_impulse():
    recs = projections_for("ZIGZAG", ("A", "B", "C"), [D(150), D(131)], -1, 0.01, context=IMPULSE_CTX,
                           hypotheses=(AFTER_IMPULSE,))
    fa = rows(recs, "FA")["FA:0.382"]
    faz = rows(recs, "FAz")["FAz:0.618"]
    assert D(fa["target_raw"]) == D("130.9")      # 150 - 0.382 * 50 (whole previous impulse)
    assert D(faz["target_raw"]) == D("137.64")    # 150 - 0.618 * 20 (previous fifth)
    assert fa["state"] == "REALIZED" and fa["target_pivot"] == 1


def test_fa_never_generated_without_the_impulse_hypothesis():
    recs = projections_for("ZIGZAG", ("A", "B", "C"), [D(150), D(131)], -1, 0.01, context=IMPULSE_CTX)
    assert not rows(recs, "FA") and not rows(recs, "FAz")


def test_faz_only_for_zigzags_fa_for_triangles_and_flats():
    tri = projections_for("TRIANGLE_CONTRACTING", ("A", "B", "C", "D", "E"), [D(150), D(131)], -1, 0.01,
                          context=IMPULSE_CTX, hypotheses=(AFTER_IMPULSE,))
    assert rows(tri, "FA") and not rows(tri, "FAz")
    flat = projections_for("FLAT", ("A", "B", "C"), [D(150), D(131)], -1, 0.01, context=IMPULSE_CTX,
                           hypotheses=(AFTER_IMPULSE,))
    assert rows(flat, "FA") and not rows(flat, "FAz")


# ---------------------------------------------------------------- FX for triples

def test_fx_measured_for_both_connectors_of_a_triple():
    prices = [D(100), D(130), D(120), D(150), D(140), D(170)]
    recs = projections_for("COMBINATION", ("W", "X1", "Y", "X2", "Z"), prices, 1, 0.01)
    fx = rows(recs, "FX")
    x1 = fx["FX[X1]:0.382"]
    x2 = fx["FX[X2]:0.382"]
    assert D(x1["target_raw"]) == D("118.54")     # 130 - 0.382 * 30 (W)
    assert D(x2["target_raw"]) == D("138.54")     # 150 - 0.382 * 30 (Y)
    assert x1["target_pivot"] == 2 and x2["target_pivot"] == 4


def test_fx_for_double_keeps_its_original_evidence_id():
    recs = projections_for("COMBINATION", ("W", "X", "Y"), [D(100), D(130), D(120)], 1, 0.01)
    assert "FX:0.382" in rows(recs, "FX")
    assert fibonacci.REGISTER_BY_ID["FX"].target_leg == "X"


# ---------------------------------------------------------------- counting wiring

def _pivots(points, idx, scale, prefix):
    out = []
    for k, (p, i) in enumerate(zip(points, idx)):
        kind = PivotKind.LOW if (k % 2 == 0) == (points[1] > points[0]) else PivotKind.HIGH
        out.append(Pivot(id=f"{prefix}{k}", kind=kind, index=i, price_ticks=round(p * 100), known_at_index=i + 2,
                         status=PivotStatus.CONFIRMED, scale=scale, method="TEST"))
    return out


def _counter(points, profile="CLASSIC_PROFILE"):
    bars = bars_through(points, bars_per_leg=4, warmup=1, wick=0.0)
    return Counter(profile_specs()[profile], "TEST:H1", BarIndex(bars, 0.01))


def test_prior_impulse_context_requires_passing_impulse_gates():
    pts = [100, 111, 105, 125, 117, 132, 120, 128, 110]
    c = _counter(pts)
    chain = _pivots(pts, [4 * i for i in range(len(pts))], "S2", "p")
    ctx = c._prior_impulse(chain, 5)
    assert ctx["IMPULSE_START"] == D("100") and ctx["IMPULSE_END"] == D("132") and ctx["impulse_s"] == 1
    bad = [100, 111, 105, 125, 109, 132, 120, 128, 110]  # wave 4 overlaps wave 1: not an impulse
    cb = _counter(bad)
    assert cb._prior_impulse(_pivots(bad, [4 * i for i in range(len(bad))], "S2", "p"), 5) is None
    assert c._prior_impulse(chain, 4) is None  # fewer than five prior swings


def test_prior_impulse_uses_only_earlier_pivots():
    pts = [100, 111, 105, 125, 117, 132, 120, 128, 110]
    alt = pts[:6] + [125, 131, 101]  # different future
    a = _counter(pts)._prior_impulse(_pivots(pts, [4 * i for i in range(9)], "S2", "p"), 5)
    b = _counter(alt)._prior_impulse(_pivots(alt, [4 * i for i in range(9)], "S2", "p"), 5)
    assert a == b


def test_k7_channel_built_for_verified_double_zigzag():
    # W = 100-118-111-130, X = 130-124-127-120, Y = 120-138-131-150 (finer scale)
    fine_pts = [100, 118, 111, 130, 124, 127, 120, 138, 131, 150]
    idx = [4 * i for i in range(len(fine_pts))]
    finer = _pivots(fine_pts, idx, "S1", "f")
    chain = [finer[0], finer[3], finer[6], finer[9]]
    chain = [Pivot(id=f"c{k}", kind=p.kind, index=p.index, price_ticks=p.price_ticks, known_at_index=p.known_at_index,
                   status=p.status, scale="S2", method="TEST") for k, p in enumerate(chain)]
    c = _counter(fine_pts)
    out = c.run_scale("S2", chain, finer)
    recs = [r for r in out["candidates"] + out["disputed"] if r["template"] == "C09" and r["stage"] == 3]
    assert recs, out["rejections"]
    k7 = [ch for ch in recs[0]["channels"] if ch["construction"] == "K7"]
    assert k7 and k7[0]["available_at_index"] == max(f.known_at_index for f in finer[:3])
    # p31 applies K7 to double (and triple) zigzags only
    assert all(ch["construction"] != "K7" for r in out["candidates"] + out["disputed"]
               if r["template"] not in ("C09", "C10") for ch in r["channels"])


# ---------------------------------------------------------------- engine wiring and alerts (DEF-08)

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


def test_channel_alert_only_for_new_break_on_latest_bar():
    from services.elliott_wave.alerts import derive_events

    brk = [{"channel_id": "K2:1-3|2", "construction": "K2", "pages": "28-29",
            "events": [{"type": "SUSTAINED_BREAK", "side": "below", "index": 50}]}]
    ev = derive_events(_snap([_cand()]), _snap([_cand(channel_breaks=brk)]))
    chan = [e for e in ev if e["category"] == "CHANNEL"]
    assert len(chan) == 1 and "no order" in chan[0]["message"].lower()
    again = derive_events(_snap([_cand(channel_breaks=brk)]), _snap([_cand(channel_breaks=brk)]))
    assert not [e for e in again if e["category"] == "CHANNEL"]
    old_break = [dict(brk[0], events=[{"type": "SUSTAINED_BREAK", "side": "below", "index": 40}])]
    assert not [e for e in derive_events(None, _snap([_cand(channel_breaks=old_break)])) if e["category"] == "CHANNEL"]


def test_research_setup_alert_only_when_simulation_qualifies():
    from services.elliott_wave.alerts import derive_events

    q = {"outcome": "SIMULATED_QUALIFIED", "dedupe_key": "abc", "branch": "1-2", "mode": "ANALYSIS_ONLY"}
    ev = derive_events(_snap([_cand()]), _snap([_cand(research_setup=q)]))
    assert [e["category"] for e in ev].count("RESEARCH_SETUP") == 1
    watch = dict(q, outcome="WATCH")
    assert not [e for e in derive_events(_snap([_cand()]), _snap([_cand(research_setup=watch)]))
                if e["category"] == "RESEARCH_SETUP"]


def test_engine_attaches_breaks_and_setups_analysis_only():
    from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec
    from services.elliott_wave.records import StreamKey
    from synthetic import nested_impulse

    bars = bars_through(nested_impulse(100, 200, 2) + [170, 185, 150], bars_per_leg=6)
    snap = AnalysisEngine().analyse(StreamKey("SYN", "SYN1", "H1"), InstrumentSpec("SYN1", 0.01, 0.01, 2), bars,
                                    timeframe_seconds=3600)
    for prof in snap["profiles"].values():
        for c in ([prof["primary"]] if prof["primary"] else []) + prof["alternates"]:
            assert isinstance(c["channel_breaks"], list)
            for cb in c["channel_breaks"]:
                assert all(e["index"] > cb["available_at_index"] for e in cb["events"])  # causal
            rs = c["research_setup"]
            if rs is not None:
                assert rs["mode"] == "ANALYSIS_ONLY" and rs["outcome"] in (
                    "WATCH", "REJECT", "EXPIRED", "CANCELLED", "SIMULATED_QUALIFIED")


# ---------------------------------------------------------------- symbol identity (DEF-16) and freshness (DEF-15)

def test_resolve_symbol_never_substitutes_a_similar_name():
    from services.elliott_wave.scanner import resolve_symbol

    names = ["EURUSD", "EURUSDm", "EURUSD.pro", "XAUUSD"]
    assert resolve_symbol("EURUSD", names)["state"] == "MAPPED"
    amb = resolve_symbol("EUR/USD", names)
    assert amb["state"] == "AMBIGUOUS" and amb["symbol"] is None and len(amb["candidates"]) == 3
    one = resolve_symbol("XAUUSDc", names)
    assert one["state"] == "UNMAPPED" and one["symbol"] is None and one["candidates"] == ["XAUUSD"]
    assert resolve_symbol("BTCUSD", names) == {"state": "UNMAPPED", "symbol": None, "candidates": []}


def test_freshness_not_judged_with_unknown_broker_offset():
    from services.elliott_wave.mt5_port import RatesResult, quality_report
    from services.elliott_wave.records import Bar

    bars = [Bar(index=i, time=1_700_000_000 + 3600 * i, open=1, high=2, low=0.5, close=1.5) for i in range(5)]
    late = 1_700_000_000 + 3600 * 40
    server = quality_report(RatesResult("X", "H1", bars, None, 5, 5, "BROKER_SERVER_CLOCK"), now=late)
    assert server["stale"] is None and server["freshness"] == "UNKNOWN_OFFSET"
    utc = quality_report(RatesResult("X", "H1", bars, None, 5, 5, "UTC"), now=late)
    assert utc["stale"] is True and utc["freshness"] == "STALE"


def test_relative_degree_never_assigns_absolute_names():
    from services.elliott_wave.records import DEGREE_NAMES, relative_degree

    assert len(DEGREE_NAMES) == 9 and DEGREE_NAMES[0] == "Grand Supercycle"  # p8
    d = relative_degree("S2", ["S1", "S2", "S3"])
    assert d["relative_ordinal"] == 1 and d["absolute_degree"] is None
