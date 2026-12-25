"""
Final-validation measurement oracle (Gate 4). The ratio table below is transcribed
independently from the theory PDF "Targets" section (pp. 31-34) and compared with the
engine's projections for every reusable register row, in bullish and bearish orientation.
All prices are SYNTHETIC.
"""
from decimal import Decimal as D

import pytest

from services.elliott_wave.fibonacci import AFTER_IMPULSE, REGISTER, projections_for

# row: (family, labels, ref_start, ref_end, origin, sign, ratios, target_leg, hypotheses)
# sign +1 = with the structure's first leg (s), -1 = against it, "imp" = against the prior impulse.
ORACLE = {
    "F01": ("IMPULSE", "12345", "PREV", "P0", "P0", 1, ("0.382", "0.618"), "1", ()),
    "F02": ("IMPULSE", "12345", "P0", "P1", "P1", -1, ("0.382", "0.5", "0.618"), "2", ()),
    "F03": ("IMPULSE", "12345", "P0", "P1", "P2", 1, ("1", "1.618", "1.61", "2.61"), "3", ()),
    "F04": ("IMPULSE", "12345", "P2", "P3", "P3", -1, ("0.23", "0.236", "0.382", "0.14"), "4", ()),
    "F05": ("IMPULSE", "12345", "P0", "P1", "P4", 1, ("1", "0.618"), "5", ()),
    "F05b": ("IMPULSE", "12345", "P2", "P3", "P4", 1, ("1", "0.618"), "5", ()),
    "F05c": ("IMPULSE", "12345", "P0", "P3", "P4", 1, ("0.618",), "5", ()),
    "F05d": ("IMPULSE", "12345", "P2", "P3", "P4", 1, ("1.618",), "5", ("EXTENDED_5",)),
    "F05e": ("IMPULSE", "12345", "P0", "P3", "P4", 1, ("1.618",), "5", ("EXTENDED_5",)),
    "FA": ("ZIGZAG", "ABC", "IMPULSE_START", "IMPULSE_END", "IMPULSE_END", "imp", ("0.382",), "A", (AFTER_IMPULSE,)),
    "FAz": ("ZIGZAG", "ABC", "IMPULSE_P4", "IMPULSE_END", "IMPULSE_END", "imp", ("0.618",), "A", (AFTER_IMPULSE,)),
    "FB": ("ZIGZAG", "ABC", "P0", "P1", "P1", -1, ("0.382", "0.5", "0.618"), "B", ()),
    "FBf": ("FLAT", "ABC", "P0", "P1", "P1", -1, ("1",), "B", ()),
    "FBx": ("EXPANDED_FLAT", "ABC", "P0", "P1", "P1", -1, ("1.382",), "B", ()),
    "FC": ("ZIGZAG", "ABC", "P0", "P1", "P2", 1, ("0.618", "1", "1.618"), "C", ()),
    "FCt": ("TRIANGLE_CONTRACTING", "ABCDE", "P0", "P1", "P2", 1, ("0.618",), "C", ()),
    "FD": ("TRIANGLE_CONTRACTING", "ABCDE", "P1", "P2", "P3", -1, ("0.618",), "D", ()),
    "FE": ("TRIANGLE_CONTRACTING", "ABCDE", "P2", "P3", "P4", 1, ("0.618",), "E", ()),
    "FX": ("COMBINATION", "WXY", "P0", "P1", "P1", -1, ("0.382", "0.618"), "X", ()),
    "FX[X1]": ("COMBINATION", ("W", "X1", "Y", "X2", "Z"), "P0", "P1", "P1", -1, ("0.382", "0.618"), "X1", ()),
    "FX[X2]": ("COMBINATION", ("W", "X1", "Y", "X2", "Z"), "P2", "P3", "P3", -1, ("0.382", "0.618"), "X2", ()),
}
BULL = {5: [D("1.08000"), D("1.09200"), D("1.08480"), D("1.10400"), D("1.09560"), D("1.11000")],
        3: [D("1.08000"), D("1.07000"), D("1.07600"), D("1.06100")]}
CONTEXT_BULL = {"PREV": D("1.09000"), "IMPULSE_START": D("1.06000"), "IMPULSE_P4": D("1.09000"),
                "IMPULSE_END": D("1.10000"), "impulse_s": 1}
TICK = 0.00001
MID = D("1.10000")


def _mirror(p):
    return 2 * MID - p


def _prices(labels, bearish):
    n = len(labels)
    base = BULL[5] if n == 5 else BULL[3]
    s = 1 if n == 5 else -1           # the 3-leg fixture starts downward
    if n == 5 and labels[0] in ("A", "W"):  # triangle / triple combination fixtures share the 5-leg path
        pass
    p = list(base[: n + 1])
    if bearish:
        p, s = [_mirror(x) for x in p], -s
    return p, s


def _context(bearish):
    c = dict(CONTEXT_BULL)
    if bearish:
        c = {k: (_mirror(v) if isinstance(v, D) else -v) for k, v in c.items()}
    return c


def _oracle_targets(row, prices, s, context):
    family, labels, a, b, o, sign, ratios, leg, hyp = ORACLE[row]
    tok = lambda t: prices[int(t[1:])] if t.startswith("P") and t[1:].isdigit() else context[t]
    length = abs(tok(b) - tok(a))
    d = -context["impulse_s"] if sign == "imp" else sign * s
    return {r: tok(o) + d * D(r) * length for r in ratios}


@pytest.mark.parametrize("bearish", [False, True])
@pytest.mark.parametrize("row", sorted(ORACLE))
def test_register_row_matches_independent_oracle(row, bearish):
    family, labels, *_rest, leg, hyp = ORACLE[row]
    labels = tuple(labels)
    prices, s = _prices(labels, bearish)
    ctx = _context(bearish)
    recs = projections_for(family, labels, prices, s, TICK, context=ctx, hypotheses=hyp)
    want = _oracle_targets(row, prices, s, ctx)
    got = {r["ratio"]: r for r in recs if r["evidence_id"].rsplit(":", 1)[0] == row}
    assert set(got) == set(want), (row, sorted(got), sorted(want))
    for ratio, target in want.items():
        rec = got[ratio]
        assert D(rec["target_raw"]) == target, (row, ratio, rec["target_raw"], target)
        disp = D(rec["target_display"])
        assert disp % D(repr(TICK)) == 0 and abs(disp - target) <= D(repr(TICK)) / 2
        # provenance: inputs, calculation and source page travel with the number
        assert rec["pages"] and rec["reference"] and rec["origin"] and rec["direction"] in (-1, 1)
        assert D(rec["zone"][0]) < target < D(rec["zone"][1])


@pytest.mark.parametrize("row", sorted(ORACLE))
def test_bearish_is_exact_mirror_of_bullish(row):
    family, labels, *_rest, leg, hyp = ORACLE[row]
    labels = tuple(labels)
    out = {}
    for bearish in (False, True):
        prices, s = _prices(labels, bearish)
        recs = projections_for(family, labels, prices, s, TICK, context=_context(bearish), hypotheses=hyp)
        out[bearish] = {r["evidence_id"]: D(r["target_raw"]) for r in recs if r["evidence_id"].rsplit(":", 1)[0] == row}
    assert out[False] and set(out[False]) == set(out[True])
    for k, v in out[False].items():
        assert out[True][k] == _mirror(v), (k, v, out[True][k])


def test_every_reusable_register_row_is_covered_by_the_oracle():
    rows = {e.id if e.target_leg not in ("X1", "X2") else f"{e.id}[{e.target_leg}]" for e in REGISTER if e.reusable}
    assert rows == set(ORACLE)


def test_missing_anchor_and_zero_span_produce_no_record():
    p = [D("1.08000"), D("1.09200"), D("1.08480")]
    recs = projections_for("IMPULSE", tuple("12345"), p, 1, TICK)  # no PREV context
    assert not [r for r in recs if r["row"] == "F01"]
    flat = [D("1.08000"), D("1.08000"), D("1.07000")]
    assert not [r for r in projections_for("IMPULSE", tuple("12345"), flat, 1, TICK) if r["row"] in ("F02", "F03")]


def test_hypothesis_rows_absent_without_hypothesis():
    p, s = _prices(tuple("12345"), False)
    rows = {r["row"] for r in projections_for("IMPULSE", tuple("12345"), p, s, TICK, context=_context(False))}
    assert not rows & {"F05d", "F05e"}
    rows = {r["row"] for r in projections_for("ZIGZAG", tuple("ABC"), p[:4], -1, TICK, context=_context(False))}
    assert not rows & {"FA", "FAz"}


def test_wave2_beyond_76pct_is_a_warning_not_a_rejection():
    p = [D("100"), D("120"), D("102"), D("140")]  # wave 2 retraces 90%
    recs = [r for r in projections_for("IMPULSE", tuple("12345"), p, 1, 0.01) if r["row"] == "F02"]
    assert recs and all(r["warning_over_76pct"] for r in recs)
    assert all(r["state"] == "REALIZED" for r in recs)  # measured, reported, never a gate


def test_realized_match_reports_error_and_direction():
    p = [D("100"), D("120"), D("107.64"), D("140")]  # wave 2 = exactly 0.618 of wave 1
    rec = next(r for r in projections_for("IMPULSE", tuple("12345"), p, 1, 0.01) if r["evidence_id"] == "F02:0.618")
    m = rec["match"]
    assert m["hit"] and D(m["signed_error"]) == 0 and m["directionally_valid"] and D(m["r_obs"]) == D("0.618")


# ---------------------------------------------------------------- channels (Gate 5)

from services.elliott_wave import channeling  # noqa: E402

CH_FAMILIES = {"IMPULSE": [100, 110, 105, 125, 117, 130], "TRIANGLE_CONTRACTING": [100, 120, 104, 116, 107, 113],
               "DIAGONAL": [100, 120, 106, 123, 110, 121], "ZIGZAG": [100, 90, 96, 80]}


@pytest.mark.parametrize("family", sorted(CH_FAMILIES))
def test_channel_constructions_mirror_exactly(family):
    p = CH_FAMILIES[family]
    t = list(range(len(p)))
    bull = {c["channel_id"]: c for c in channeling.build_channels(family, p, t, t, 1.0)}
    bear = {c["channel_id"]: c for c in channeling.build_channels(family, [2000 - x for x in p], t, t, 1.0)}
    assert bull and set(bull) == set(bear)
    for cid, c in bull.items():
        for when in range(len(p) + 3):
            a, b = channeling.project_at(c, when, 1.0), channeling.project_at(bear[cid], when, 1.0)
            if a["line"] is not None:
                assert b["line"] == 2000 - a["line"]
            else:
                assert (b["upper"], b["lower"]) == (2000 - a["lower"], 2000 - a["upper"])
        assert c["available_at_index"] == max(c["anchors"]) if isinstance(c["anchors"][0], int) else True


def test_channel_needs_every_anchor():
    p = [100, 110, 105]  # pivot 3 unknown: K1 (0-2 | 1) may exist, K2/K3/K4 may not
    ids = {c["construction"] for c in channeling.build_channels("IMPULSE", p, [0, 1, 2], [0, 1, 2], 1.0)}
    assert "K1" in ids and not ids & {"K2", "K3", "K4"}


def test_lower_side_break_wick_sustained_and_reentry_mirror():
    line = channeling.Line(0, 100, 10, 100)
    ch = {"_line": line, "_far": line.parallel_through(0, 110)}
    bars = [(1, 109, 101, 105), (2, 106, 98, 104), (3, 102, 97, 99), (4, 101, 96, 98), (5, 106, 100, 105)]
    ev = channeling.break_events(ch, bars, tick_ticks=1)["events"]
    assert [(e["type"], e["side"]) for e in ev] == [("WICK_EXCURSION", "below"), ("WICK_EXCURSION", "below"),
                                                    ("WICK_EXCURSION", "below"), ("SUSTAINED_BREAK", "below"),
                                                    ("RE_ENTRY", "below")]


def test_single_close_outside_is_not_a_sustained_break():
    line = channeling.Line(0, 100, 10, 100)
    ch = {"_line": line, "_far": line.parallel_through(0, 110)}
    ev = channeling.break_events(ch, [(1, 113, 105, 112), (2, 109, 103, 105)], tick_ticks=1)["events"]
    assert "SUSTAINED_BREAK" not in [e["type"] for e in ev]


def test_k7_double_zigzag_line_through_origin_and_b_parallel_through_a():
    # p31 drawing: upper line origin-B, lower line parallel through A (convention E, spec D5)
    ch = next(c for c in channeling.build_channels("COMBINATION", [0, 1, 2, 3], [0, 1, 2, 3], [0, 1, 2, 3], 1.0,
                                                   k7_anchors=((0, 100), (2, 90), (4, 98))) if c["construction"] == "K7")
    at = channeling.project_at(ch, 8, 1.0)
    assert at["base"] == 96 and at["far"] == 87  # slope -0.5/bar: 100-0.5*8 = 96; 90-0.5*(8-2) = 87
