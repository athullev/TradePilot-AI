"""F-T06 measurement oracles and D3/D5/D6 worked arithmetic (SYNTHETIC)."""

from decimal import Decimal as D

import pytest

from services.elliott_wave import channeling, fibonacci, ranking
from services.elliott_wave.fibonacci import Tolerance, match, project, projections_for


def test_d3_worked_example_and_mirror():
    target = project(D(110), 1, D("1.618"), D(20))
    assert target == D("142.360")
    m = match(target, D(110), 1, D("1.618"), D(20), D("142.46"), D("0.40"), 0.01)
    assert m["signed_error"] == "0.1" and m["r_obs"] == "1.623" and m["fit"] == pytest.approx(0.75)
    # Reflect all prices about 100: P0=100, P1=80, P2=90 -> 57.64
    assert project(D(90), -1, D("1.618"), D(20)) == D("57.640")


def test_wrong_direction_never_scores():
    m = match(D(142.36), D(110), 1, D("1.618"), D(20), D(105), D("0.4"), 0.01)
    assert m["directionally_valid"] is False and m["fit"] == 0.0


def test_zero_span_and_bad_direction_rejected():
    with pytest.raises(ValueError):
        project(D(1), 1, D(1), D(0))
    with pytest.raises(ValueError):
        project(D(1), 0, D(1), D(1))


def test_tolerance_components():
    tol = Tolerance()
    assert tol.tau(0.01, D(20)) == D("0.40")       # 0.02 * 20 > 2 ticks
    assert tol.tau(0.25, D(10)) == D("0.50")       # 2 ticks dominate


def _impulse_records(prices, family="IMPULSE", labels=("1", "2", "3", "4", "5"), hyp=()):
    return projections_for(family, labels, [D(str(p)) for p in prices], 1, 0.01, hypotheses=hyp)


def test_rounded_ratios_kept_separate_but_not_double_scored():
    recs = _impulse_records([100, 120, 110, 142.36])
    f03 = {r["ratio"]: r for r in recs if r["row"] == "F03"}
    assert set(f03) == {"1", "1.618", "1.61", "2.61"}
    assert f03["1.61"]["ratio_family"] == f03["1.618"]["ratio_family"] == "1.618"
    f04 = [r for r in _impulse_records([100, 120, 110, 150, 140]) if r["row"] == "F04"]
    assert {r["ratio"] for r in f04} == {"0.23", "0.236", "0.382", "0.14"}
    score = fibonacci.fibonacci_score(recs)
    # One best fit per (target leg, row): F02 and F03 -> two references only.
    realized = {(r["target_leg"], r["row"]) for r in recs if r["state"] == "REALIZED"}
    assert realized == {("2", "F02"), ("3", "F03")} and score is not None


def test_net_displacement_versus_sum_and_extension_gating():
    recs = _impulse_records([100, 120, 110, 150, 140])
    f05c = next(r for r in recs if r["row"] == "F05c")
    assert f05c["target_raw"] == "170.9"  # 140 + 0.618 * (150 - 100) net displacement, not L1+L3=60
    assert not any(r["row"] in ("F05d", "F05e") for r in recs)
    recs = _impulse_records([100, 120, 110, 150, 140], hyp=("EXTENDED_5",))
    assert any(r["row"] == "F05d" for r in recs)


def test_strict_76pct_warning_and_missing_prior_leg():
    recs = _impulse_records([100, 120, 104.79])                 # 76.05% retracement: flagged
    f02 = [r for r in recs if r["row"] == "F02"]
    assert f02 and all(r["warning_over_76pct"] for r in f02)
    recs = _impulse_records([100, 120, 104.8])                  # exactly 76%: strict rule, not flagged
    assert not any(r["warning_over_76pct"] for r in recs if r["row"] == "F02")
    assert not any(r["row"] == "F01" for r in recs)              # no prior leg -> no target


def test_e_length_cap_target_and_missing_x_base():
    recs = projections_for("TRIANGLE_CONTRACTING", ("A", "B", "C", "D", "E"),
                           [D(x) for x in (100, 120, 104, 116, 107)], 1, 1.0)
    fe = next(r for r in recs if r["row"] == "FE")
    assert fe["state"] == "PENDING" and fe["target_raw"] == "114.416"   # 107 + 0.618*12
    assert not any(r["row"] == "FX" for r in projections_for("COMBINATION", ("W", "X", "Y"), [D(100)], 1, 1.0))


def test_dow_chart_examples_never_reusable():
    assert not fibonacci.REGISTER_BY_ID["FEX"].reusable
    for fam in ("IMPULSE", "ZIGZAG", "TRIANGLE_CONTRACTING", "COMBINATION"):
        recs = projections_for(fam, ("1", "2", "3", "4", "5"), [D(x) for x in (100, 110, 105, 125, 117, 132)], 1, 1.0)
        assert not any(r["row"] in ("FEX", "F00", "FDZ") for r in recs)


def test_clusters_are_prospective_only():
    recs = _impulse_records([100, 120, 110, 150, 140])
    cl = fibonacci.clusters(recs)
    assert all(c["prospective"] for c in cl)


# ---------------------------------------------------------------- channels (D5)

def test_d5_impulse_channel_arithmetic():
    prices, times, known = [100, 110, 105, 125, 117, 130], [0, 1, 2, 3, 4, 5], [0, 1, 2, 3, 4, 5]
    chans = {c["construction"]: c for c in channeling.build_channels("IMPULSE", prices, times, known, 1.0)}
    assert chans["K1"]["slope_price_per_bar"] == 2.5
    assert channeling.project_at(chans["K1"], 3, 1.0)["base"] == 107.5
    assert chans["K1"]["realized"]["line_price"] == 115 and chans["K1"]["realized"]["signed_deviation"] == 10
    assert chans["K2"]["realized"]["line_price"] == 120 and chans["K2"]["realized"]["signed_deviation"] == -3
    assert channeling.project_at(chans["K3"], 5, 1.0)["far"] == 137
    assert channeling.project_at(chans["K4"], 5, 1.0)["far"] == 134
    assert chans["K3"]["available_at_index"] == 4   # usable only after anchor 4 is known


def test_d5_triangle_lines_and_no_future_anchor():
    prices, times = [100, 120, 104, 116], [0, 1, 2, 3]
    chans = {c["construction"]: c for c in channeling.build_channels("TRIANGLE_CONTRACTING", prices, times,
                                                                     times, 1.0)}
    assert channeling.project_at(chans["K5"], 4, 1.0)["line"] == 108
    assert channeling.project_at(chans["K6"], 5, 1.0)["line"] == 112
    assert "realized" not in chans["K5"]        # D unknown: K5 cannot use D to predict D


def test_channel_break_events_wick_sustained_and_reentry():
    line = channeling.Line(0, 100, 10, 100)
    ch = {"_line": line, "_far": line.parallel_through(0, 110)}
    bars = [(1, 109, 101, 105), (2, 112, 104, 106), (3, 113, 108, 111), (4, 114, 109, 112), (5, 110, 104, 105)]
    out = channeling.break_events(ch, bars, tick_ticks=1)
    types = [e["type"] for e in out["events"]]
    assert "WICK_EXCURSION" in types and "SUSTAINED_BREAK" in types and types[-1] == "RE_ENTRY"
    single = channeling.break_events({"_line": line, "_far": None}, bars)
    assert single["containment"] is None   # zero observations are missing, not perfect


def test_invalid_channel_geometry():
    with pytest.raises(ValueError):
        channeling.Line(3, 100, 3, 110)
    with pytest.raises(ValueError):
        channeling.Line(5, 100, 3, 110)


# ---------------------------------------------------------------- ranking (D6)

def _all(value):
    return {k: {"applicable": True, "value": value} for k in ranking.WEIGHTS}


def test_d6_example_missing_channel():
    f = _all(0.8)
    f["channel"] = {"applicable": True, "value": None}
    r = ranking.score(f)
    assert r["coverage"] == pytest.approx(0.90) and r["observed"] == pytest.approx(80) and r["score"] == pytest.approx(72)


def test_d6_no_denominator_and_inapplicable_family():
    r = ranking.score({k: {"applicable": False, "value": None} for k in ranking.WEIGHTS})
    assert r["score"] is None
    f = _all(1.0)
    f["alignment"] = {"applicable": False, "value": None}
    assert ranking.score(f)["coverage"] == 1.0


def test_d6_rejects_unknown_family_and_out_of_range():
    with pytest.raises(KeyError):
        ranking.score({"probability": {"applicable": True, "value": 1}})
    with pytest.raises(ValueError):
        ranking.score({"completeness": {"applicable": True, "value": 1.5}})


def test_dominance_rule():
    def cand(i, s, cov=1.0):
        return {"id": i, "rank": {"score": s, "coverage": cov}, "confirmed_boundaries": 4}
    assert ranking.dominance([cand("a", 90), cand("b", 70)], True)["dominant"]
    assert not ranking.dominance([cand("a", 90), cand("b", 85)], True)["dominant"]
    assert not ranking.dominance([cand("a", 90)], False)["dominant"]
    assert not ranking.dominance([cand("a", 74)], True)["dominant"]
