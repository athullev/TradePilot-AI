"""
F-T01 / F-T02 Classic fixtures. Every path is SYNTHETIC (arbitrary price
units, equally spaced confirmed extrema). Typed child stubs test the outer
rule only. Each template is checked as given and mirrored.
"""

import pytest

from services.elliott_wave.patterns import classic
from services.elliott_wave.patterns.geometry import Geometry, stub_child
from services.elliott_wave.patterns.validator import evaluate
from services.elliott_wave.records import Certainty, Decision

REG, PRED = classic.REGISTRY, classic.PREDICATES


def run(tid, prices, role=None, children=None, mirror=False, tick=1.0):
    t = REG[tid]
    if children is None:
        children = [stub_child(k, _ok_kind(k), _legs(k)) for k in t.children][: len(prices) - 1]
    g = Geometry.from_prices(prices, t.n_legs, role=role, children=children, tick=tick)
    if mirror:
        g = g.mirrored(about=1000)
    return evaluate(t, g, PRED)


def _ok_kind(required):
    return {"I": "I", "R": "R", "R3": "R", "I5": "I", "ZZ": "ZZ", "FL": "FL", "X": "R"}[required]


def _legs(required):
    return {"R3": 3, "I5": 5, "ZZ": 3, "FL": 3}.get(required)


def dec(ev, rule):
    return ev.decision_of(rule)


both = pytest.mark.parametrize("mirror", [False, True])


# ---------------------------------------------------------------- C01 impulse

@both
def test_c01_positive_and_negatives(mirror):
    ev = run("C01", [100, 110, 105, 125, 117, 132], mirror=mirror)
    assert not ev.rejected and ev.complete and ev.certainty == Certainty.VERIFIED_TO_DEPTH
    assert dec(run("C01", [100, 110, 105, 125, 109, 132], mirror=mirror), "CLEAR4") == Decision.FAIL
    assert dec(run("C01", [100, 110, 105, 125, 117, 125], mirror=mirror), "BEYOND5") == Decision.FAIL


@both
def test_c01_origin_equality_and_one_below(mirror):
    assert dec(run("C01", [100, 110, 100, 125, 117, 130], mirror=mirror), "ORIGIN2") == Decision.PASS
    assert dec(run("C01", [100, 110, 99, 125, 117, 130], mirror=mirror), "ORIGIN2") == Decision.FAIL


@both
def test_c01_uniquely_shortest_third(mirror):
    assert dec(run("C01", [100, 120, 110, 125, 121, 140], mirror=mirror), "NS3") == Decision.FAIL


def test_c01_clear4_touch_is_disputed_and_role_exception_recorded():
    ev = run("C01", [100, 110, 105, 125, 110, 132])
    assert dec(ev, "CLEAR4") == Decision.DISPUTED and ev.certainty == Certainty.DISPUTED
    ev = run("C01", [100, 110, 105, 125, 108, 132], role="A")
    assert ev.rejected and ev.disputed_alternatives == ["CLEAR4:DISPUTED_ROLE_1A_EXCEPTION"]
    ev = run("C01", [100, 110, 105, 125, 108, 132], role="3")
    assert ev.rejected and not ev.disputed_alternatives


def test_c01_prefix_eligibility_before_and_after():
    t = REG["C01"]
    g = Geometry.from_prices([100, 110, 105], 5)
    ev = evaluate(t, g, PRED)
    assert not ev.rejected and not ev.complete
    assert dec(ev, "ORIGIN2") == Decision.PASS and dec(ev, "BEYOND5") == Decision.PENDING
    ev = evaluate(t, Geometry.from_prices([100, 110, 99], 5), PRED)
    assert ev.rejected


def test_c01_wrong_child_and_missing_child():
    ev = run("C01", [100, 110, 105, 125, 117, 132],
             children=[stub_child("I", "I"), stub_child("R", "R"), stub_child("I", "R", 3),
                       stub_child("R", "R"), stub_child("I", "I")])
    assert ev.rejected and any(f.rule_id == "CHILD_3" for f in ev.failures)
    ev = run("C01", [100, 110, 105, 125, 117, 132],
             children=[stub_child("I", None)] + [stub_child(k, _ok_kind(k)) for k in ("R", "I", "R", "I")])
    assert not ev.rejected and not ev.complete and ev.certainty == Certainty.UNCERTAIN


def test_full_path_envelope_drives_territory():
    # Endpoints clear, but an intervening wick of wave 4 enters wave-1 territory.
    g = Geometry.from_prices([100, 110, 105, 125, 117, 132], 5,
                             paths=[(100, 110), (105, 110), (105, 125), (109, 125), (117, 132)],
                             children=[stub_child(k, _ok_kind(k)) for k in REG["C01"].children])
    assert dec(evaluate(REG["C01"], g, PRED), "CLEAR4") == Decision.FAIL


# ---------------------------------------------------------------- extensions

def test_c02_requires_five_leg_child_in_one():
    t = REG["C02"]
    base = [stub_child(k, _ok_kind(k)) for k in t.children]
    ev = run("C02", [100, 130, 120, 140, 135, 151], children=base)
    assert dec(ev, "EXPAND1") == Decision.PENDING  # stub child has no observed legs
    kids = list(base)
    kids[0] = stub_child("I", "I", 5)
    ev = run("C02", [100, 130, 120, 140, 135, 151], children=kids)
    assert dec(ev, "EXPAND1") == Decision.PASS and ev.complete
    assert ev.decision_of("EXPAND1") == Decision.PASS
    assert dec(run("C02", [100, 130, 120, 140, 128, 151], children=kids), "CLEAR4") == Decision.FAIL


def test_c03_expansion_in_third_and_known_unexpanded_third():
    t = REG["C03"]
    kids = [stub_child(k, _ok_kind(k)) for k in t.children]
    kids[2] = stub_child("I", "I", 5)
    assert dec(run("C03", [100, 110, 105, 145, 135, 150], children=kids), "EXPAND3") == Decision.PASS
    kids[2] = stub_child("I", None, 1)  # observed single swing: not expanded at the inspected scale
    assert dec(run("C03", [100, 110, 105, 145, 135, 150], children=kids), "EXPAND3") == Decision.FAIL


def test_c04_shortest_third_rejected():
    assert dec(run("C04", [100, 110, 106, 115, 112, 150]), "NS3") == Decision.FAIL


# ---------------------------------------------------------------- diagonals

@both
def test_c05_positive_and_child_swap_with_c06(mirror):
    ev5 = run("C05", [100, 120, 106, 123, 110, 121], mirror=mirror)
    assert not ev5.rejected and dec(ev5, "CONVERGE") == Decision.PASS
    impulsive_kids = [stub_child(k, "I" if i % 2 == 0 else "R") for i, k in enumerate(("R",) * 5)]
    assert run("C05", [100, 120, 106, 123, 110, 121], children=impulsive_kids, mirror=mirror).rejected
    corrective_kids = [stub_child("I", "R", 3), stub_child("R", "R"), stub_child("I", "R", 3),
                       stub_child("R", "R"), stub_child("I", "R", 3)]
    assert run("C06", [100, 120, 106, 123, 110, 121], role="1", children=corrective_kids, mirror=mirror).rejected
    assert not run("C06", [100, 120, 106, 123, 110, 121], role="1", mirror=mirror).rejected


def test_c05_parallel_lines_fail_convergence():
    ev = run("C05", [100, 120, 100, 130, 110, 120])
    assert dec(ev, "CONVERGE") == Decision.FAIL


def test_c06_parent_five_fails_placement():
    assert dec(run("C06", [100, 120, 106, 123, 110, 121], role="5"), "ROLE12") == Decision.FAIL
    assert dec(run("C06", [100, 120, 106, 123, 110, 121]), "ROLE12") == Decision.PENDING


# ---------------------------------------------------------------- failure

@both
def test_c07_roles_and_bounds(mirror):
    assert not run("C07", [100, 110, 105, 125, 117, 123], role="C", mirror=mirror).rejected
    assert run("C07", [100, 110, 105, 125, 117, 123], role="1", mirror=mirror).rejected
    assert dec(run("C07", [100, 110, 105, 125, 117, 126], role="C", mirror=mirror), "NOTBEYOND5") == Decision.FAIL
    assert dec(run("C07", [100, 110, 105, 125, 117, 125], role="C", mirror=mirror), "NOTBEYOND5") == Decision.PASS


# ---------------------------------------------------------------- zigzag / flats

@both
def test_c08_zigzag_bounds(mirror):
    assert not run("C08", [100, 120, 110, 130], mirror=mirror).rejected
    assert dec(run("C08", [100, 120, 107, 130], mirror=mirror), "BMAX") == Decision.FAIL
    assert dec(run("C08", [100, 120, 110, 120], mirror=mirror), "CBEYOND") == Decision.FAIL


def test_c08_exact_618_boundary_on_integers():
    assert dec(run("C08", [100, 1100, 482, 1200]), "BMAX") == Decision.PASS   # 618/1000 exactly
    assert dec(run("C08", [100, 1100, 481, 1200]), "BMAX") == Decision.FAIL
    assert dec(run("C08", [100, 1100, 483, 1200]), "BMAX") == Decision.PASS


def test_c08_strong_fibonacci_cannot_rescue_failure():
    ev = run("C08", [100, 120, 107, 132.36])
    assert ev.rejected


@both
def test_c11_flat(mirror):
    assert not run("C11", [100, 120, 100, 120], mirror=mirror).rejected
    assert dec(run("C11", [100, 120, 109, 120], mirror=mirror), "BMIN") == Decision.FAIL
    kids = [stub_child("R", "I", 5), stub_child("R", "R"), stub_child("I", "I")]
    assert run("C11", [100, 120, 100, 120], children=kids, mirror=mirror).rejected
    assert not run("C11", [100, 120, 100, 121], mirror=mirror).rejected  # overshoot is soft


@both
def test_c12_expanded_flat(mirror):
    assert not run("C12", [100, 120, 92, 125], mirror=mirror).rejected
    assert dec(run("C12", [100, 120, 100, 125], mirror=mirror), "BORIGIN") == Decision.FAIL
    kids = [stub_child("R", "R"), stub_child("R", "R"), stub_child("I", "R", 3)]
    assert run("C12", [100, 120, 92, 125], children=kids, mirror=mirror).rejected


# ---------------------------------------------------------------- triangles

@both
def test_c13_contracting(mirror):
    assert not run("C13", [100, 120, 104, 116, 107, 113], role="B", mirror=mirror).rejected
    assert run("C13", [100, 120, 104, 116, 107, 113], role="2", mirror=mirror).rejected
    ev = run("C13", [100, 120, 104, 116, 107, 121], role="B", mirror=mirror)
    assert dec(ev, "ELEC") == Decision.FAIL and dec(ev, "SHORT5") == Decision.FAIL


def test_c13_unknown_role_is_conditional():
    ev = run("C13", [100, 120, 104, 116, 107, 113])
    assert not ev.rejected and not ev.complete and dec(ev, "TRI") == Decision.PENDING


def test_c14_drawing_case_disputed_and_text_compatible_case():
    ev = run("C14", [100, 108, 98, 112, 96, 115], role="4")
    assert ev.rejected and dec(ev, "HOLD2") == Decision.FAIL
    assert ev.disputed_alternatives == ["HOLD2:DISPUTED_DRAWING_MATCH"]
    ev = run("C14", [100, 108, 98, 112, 99, 115], role="4")
    assert not ev.rejected and ev.complete


def test_c15_running_modifier_without_base_stays_conditional():
    ev = run("C15", [100, 120, 96, 114, 101, 110], role="B")
    assert not ev.rejected and not ev.complete and ev.info["base"] == "UNPROVEN"
    assert dec(run("C15", [100, 120, 100, 114, 101, 110], role="B"), "BORIGIN") == Decision.FAIL
    assert run("C13", [100, 120, 96, 114, 101, 110], role="B").rejected  # cannot validate C13


# ---------------------------------------------------------------- combinations

def test_c09_double_zigzag_and_flat_y_falls_back_to_c16():
    zz = stub_child("ZZ", "ZZ", 3)
    x = stub_child("X", "R", 3)
    assert run("C09", [100, 120, 112, 135], children=[zz, x, zz]).complete
    flat_y = stub_child("ZZ", "FL", 3)
    assert run("C09", [100, 120, 112, 135], children=[zz, x, flat_y]).rejected
    assert not run("C16", [100, 120, 112, 135],
                   children=[stub_child("R", "ZZ", 3), x, stub_child("R", "FL", 3)]).rejected


def test_c10_missing_second_connector_pending_and_non_zigzag_z_rejected():
    zz = stub_child("ZZ", "ZZ", 3)
    x = stub_child("X", "R", 3)
    ev = run("C10", [100, 120, 112, 135], children=[zz, x, zz])
    assert not ev.rejected and not ev.complete and dec(ev, "LINK") == Decision.PENDING
    assert run("C10", [100, 120, 112, 135, 125, 150],
               children=[zz, x, zz, x, stub_child("ZZ", "FL", 3)]).rejected


def test_c16_impulsive_x_fails():
    assert run("C16", [100, 120, 108, 126],
               children=[stub_child("R", "ZZ", 3), stub_child("X", "I", 5), stub_child("R", "FL", 3)]).rejected


def test_c17_requires_both_connectors():
    kids = [stub_child("R", "ZZ", 3), stub_child("X", "R", 3), stub_child("R", "FL", 3),
            stub_child("X", "R", 3), stub_child("R", "ZZ", 3)]
    assert run("C17", [100, 120, 108, 126, 116, 134], children=kids).complete
    assert not run("C17", [100, 120, 108, 126], children=kids[:3]).complete


def test_c18_and_c19_flat_components():
    fl, x = stub_child("FL", "FL", 3), stub_child("X", "R", 3)
    assert run("C18", [100, 120, 108, 126], children=[fl, x, fl]).complete
    assert run("C18", [100, 120, 108, 126], children=[stub_child("FL", "ZZ", 3), x, fl]).rejected
    assert run("C19", [100, 120, 108, 126, 116, 134], children=[fl, x, fl, x, fl]).complete
    assert run("C19", [100, 120, 108, 126, 116, 134],
               children=[fl, x, fl, stub_child("X", "I", 5), fl]).rejected


# ---------------------------------------------------------------- running flat, connector

@both
def test_c20_running_flat_is_disputed(mirror):
    ev = run("C20", [100, 120, 80, 93], mirror=mirror)
    assert not ev.rejected and ev.certainty == Certainty.DISPUTED and dec(ev, "SHORTC") == Decision.DISPUTED
    assert ev.info["c_territory"]["c_path_intersects_A_range"] is False
    assert dec(run("C20", [100, 120, 80, 92], mirror=mirror), "C60A") == Decision.FAIL
    assert dec(run("C20", [100, 120, 80, 121], mirror=mirror), "CMAX") == Decision.FAIL


def test_c21_connector_needs_x_slot():
    assert not run("C21", [120, 110], role="X").rejected
    assert run("C21", [120, 110], role=None).complete is False
    assert run("C21", [120, 110], role="B").rejected
    assert run("C21", [120, 110], role="X", children=[stub_child("R", "I", 5)]).rejected


def test_every_classic_template_has_a_synthetic_fixture_that_evaluates():
    for tid, t in REG.items():
        assert t.synthetic_path, tid
        assert t.profile == "CLASSIC_PROFILE"
        run(tid, list(t.synthetic_path), role={"C13": "B", "C14": "4", "C15": "B", "C06": "1", "C07": "C",
                                                "C21": "X"}.get(tid))
