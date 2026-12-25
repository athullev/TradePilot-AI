"""
Source-conformance regression tests (APPROVED_REMEDIATION_DESIGN.md, Phase 3).

Every path is SYNTHETIC (arbitrary price units, equally spaced extrema).
Each test asserts structural outcomes (outcome, certainty, child status,
witnessed kinds, disputed tags) and names its source page in Elliot Wave
Theory.pdf (physical page numbers) or the TradePilot specification section.
"""

import itertools
import random

import pytest

from services.elliott_wave.patterns import classic, modern
from services.elliott_wave.patterns.geometry import Geometry, stub_child
from services.elliott_wave.patterns.leaf import child_evidence, witnessed_kinds
from services.elliott_wave.patterns.template import stage_invalidations
from services.elliott_wave.patterns.validator import evaluate
from services.elliott_wave.records import Certainty, ChildStatus, Decision

PROFILES = {
    "C": (classic.REGISTRY, classic.PREDICATES, classic.WITNESS, None),
    "M": (modern.REGISTRY, modern.PREDICATES, modern.WITNESS, {"1": ("MB_DIAGONAL_1", "MB_DIAGONAL_2")}),
}

D1 = (100, 120, 106, 123, 110, 121)      # converging overlapping five (C05/C06 synthetic)
TRI = (100, 120, 104, 116, 107, 113)     # contracting triangle (C13 synthetic)
PAR = (100, 120, 106, 126, 112, 124)     # 1-3 and 2-4 lines parallel: CONVERGE fails
OV = (100, 111, 100, 126, 110, 135)      # ordinary impulse with 4/1 overlap (not a diagonal)
TOUCH = (100, 111, 100, 126, 111, 135)   # wave 4 touches the top of wave 1
CLR = (100, 120, 110, 140, 125, 150)     # clean impulse
TRIE = (100, 120, 104, 116, 107, 120)    # E longer than C


def _env(p):
    return [(min(a, b), max(a, b)) for a, b in zip(p, p[1:])]


def kinds(path, role, prof="C"):
    reg, pred, wit, wbr = PROFILES[prof]
    k, _ = witnessed_kinds(list(path), list(range(len(path))), _env(path), role, reg, pred, wit, 1.0, wbr)
    return k


def child(required, path, role, prof="C"):
    reg, pred, wit, wbr = PROFILES[prof]
    return child_evidence(required, list(path), list(range(len(path))), _env(path), role, reg, pred, wit, 1.0,
                          (), wbr)


def ev(tid, path, role=None, prof="C", children=None):
    reg, pred, _, _ = PROFILES[prof]
    t = reg[tid]
    if children is None:
        children = ()
    return evaluate(t, Geometry.from_prices(path, t.n_legs, role=role, children=children), pred)


def finding(e, rule):
    return next((f for f in e.findings if f.rule_id == rule), None)


# ====================================================================== T-1 diagonal type 1 placement

@pytest.mark.parametrize("role", ["5", "C"])
def test_t1a_c05_terminal_roles_pass_placement(role):
    # p13 "Diagonal triangles type 1 occur in waves 5, C"; FIG p12 "5 or C"
    e = ev("C05", D1, role)
    assert not e.rejected
    assert e.decision_of("DIAG1POS") == Decision.PASS


@pytest.mark.parametrize("prof", ["C", "M"])
@pytest.mark.parametrize("role", ["5", "C"])
def test_t1b_diagonal_child_terminal_roles_verified(prof, role):
    c = child("I", D1, role, prof)
    assert c.status == ChildStatus.VERIFIED and "I" in c.kinds
    assert ("C05" if prof == "C" else "MB_DIAGONAL_1") in c.detail


def test_t1c_classic_c05_wave1_is_disputed_not_accepted():
    # p13 "sometimes in wave 1" (frequency, no condition); p23 Modern addition
    e = ev("C05", D1, "1")
    assert e.rejected and e.outcome == "REJECTED_DISPUTED_ALTERNATIVE"
    assert e.disputed_alternatives == ["DIAG1POS:DISPUTED_DIAG1_WAVE1"]


def test_t1d_modern_diagonal1_wave1_permitted():
    # p23 "wave 1 may also contain a diagonal1"
    e = ev("MB_DIAGONAL_1", D1, "1", prof="M")
    assert not e.rejected and e.decision_of("MDIAG1POS") == Decision.PASS


def test_t1e_classic_wave1_child_credited_to_type2_not_type1():
    c = child("I", D1, "1", "C")
    assert c.status == ChildStatus.VERIFIED
    motive_part = c.detail.split("motive five:")[1].split(";")[0]
    assert "C06" in motive_part and "C05" not in motive_part


@pytest.mark.parametrize("prof", ["C", "M"])
def test_t1f_diagonal_never_verifies_a_third_wave(prof):
    # p10 "never in a third wave"; p36 "In wave 3 there is never an overlap"; spec B17
    assert "I" not in kinds(D1, "3", prof)
    c = child("I", D1, "3", prof)
    assert c.status != ChildStatus.VERIFIED and not c.disputed


def test_t1g_c05_role_a_not_listed():
    # p13 placement list omits A; type 2 (p14) covers A
    e = ev("C05", D1, "A")
    assert e.rejected and e.disputed_alternatives == []
    obs = finding(e, "OBS_DIAG1_ROLE_A_UNLISTED")
    assert obs is not None and obs.decision == Decision.NOT_APPLICABLE
    assert child("I", D1, "A").status == ChildStatus.VERIFIED  # via C06 (p14 "waves 1 and A")


def test_t1h_parallel_lines_fail_even_in_permitted_role():
    assert ev("C05", PAR, "5").decision_of("CONVERGE") == Decision.FAIL


def test_t1i_unknown_role_is_conditional():
    e = ev("C05", D1, None)
    assert not e.rejected and e.decision_of("DIAG1POS") == Decision.PENDING


@pytest.mark.parametrize("role", ["2", "4", "B", "X", "Y", "Z", "E", "W"])
def test_t1j_c05_corrective_slots_rejected(role):
    # p36 "only waves 1,3,5, A and C can be impulsive waves"
    e = ev("C05", D1, role)
    assert e.rejected and e.disputed_alternatives == []


# ====================================================================== T-2 diagonal type 2

@pytest.mark.parametrize("role", ["1", "A"])
def test_t2a_c06_permitted(role):
    assert not ev("C06", D1, role).rejected  # p14 "occur in waves 1 and A"


@pytest.mark.parametrize("role", ["5", "C"])
def test_t2b_c06_terminal_variant_disputed_never_valid(role):
    # p13 "though the Elliott Wave Principle does not allow this"; spec B5 "Observed terminal variant disputed"
    e = ev("C06", D1, role)
    assert e.rejected and e.outcome == "REJECTED_DISPUTED_ALTERNATIVE"
    assert e.disputed_alternatives == ["ROLE12:DISPUTED_OBSERVED_TERMINAL_VARIANT"]
    assert e.certainty != Certainty.VERIFIED_TO_DEPTH and not e.complete


@pytest.mark.parametrize("role", ["3", "B", "2"])
def test_t2c_c06_other_roles_plain_fail(role):
    e = ev("C06", D1, role)
    assert e.rejected and e.disputed_alternatives == []


def test_t2d_parallel_terminal_five_is_disputed_child():
    c = child("I", PAR, "5")
    assert c.status == ChildStatus.UNCERTAIN
    assert any("ROLE12:DISPUTED_OBSERVED_TERMINAL_VARIANT" in t for t in c.disputed)


def test_t2e_modern_diagonal2_terminal_variant_disputed():
    e = ev("MB_DIAGONAL_2", D1, "C", prof="M")
    assert e.disputed_alternatives == ["ROLE12:DISPUTED_OBSERVED_TERMINAL_VARIANT"]


# ====================================================================== T-3 triangles vs diagonals

@pytest.mark.parametrize("prof", ["C", "M"])
@pytest.mark.parametrize("role", ["4", "B", "X"])
def test_t3a_triangle_in_corrective_slot_is_not_an_impulse(prof, role):
    # p20 "Triangles occur only in waves B, X and 4"; p12 "Don't confuse them with corrective triangles"
    k = kinds(TRI, role, prof)
    assert "I" not in k and {"R", "R5"} <= k
    assert child("R", TRI, role, prof).status == ChildStatus.VERIFIED


def test_t3b_same_geometry_in_wave5_is_a_diagonal():
    c = child("I", TRI, "5")
    assert c.status == ChildStatus.VERIFIED and "C05" in c.detail


def test_t3c_converging_five_never_verifies_wave2():
    # p20 "Never in wave 2"; p36 wave 2 is corrective, diagonals impulsive
    assert "I" not in kinds(TRI, "2")
    assert child("R", TRI, "2").status != ChildStatus.VERIFIED


def test_t3d_triangle_in_wave_a_rejected():
    e = ev("C13", TRI, "A")
    assert e.rejected and e.disputed_alternatives == []  # p20 "Never in wave 2 or A"


def test_t3e_e_longer_than_c_rejected():
    assert ev("C13", TRIE, "4").decision_of("ELEC") == Decision.FAIL  # p34


def test_t3f_expanding_drawing_conflict_child_is_disputed_not_verified():
    # p19-20 expanding drawing shows D past B: HOLD2 drawing conflict stays disputed (spec B3)
    c = child("R", (100, 108, 98, 112, 96, 115), "4")
    assert c.status == ChildStatus.UNCERTAIN and c.disputed == ("C14:HOLD2:DISPUTED_DRAWING_MATCH",)


# ====================================================================== T-4 triangle as final Y / Z

def test_t4a_triangle_y_child_disputed_not_impulse():
    # p21 "A triangle in a Combination should normally occur at the end"; FIG p21; spec B3
    c = child("R", TRI, "Y")
    assert c.status == ChildStatus.UNCERTAIN and "I" not in c.kinds
    assert any("TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE" in t for t in c.disputed)


def _zigzag_w():
    return child("R", (100, 120, 110, 130), "W")


def test_t4b_p21_combination_surfaces_as_unranked_disputed():
    w = child("R", (100, 120, 110, 130), "W")
    x = child("X", (100, 120, 110, 130), "X")
    y = child("R", TRI, "Y")
    e = ev("C16", (100, 120, 108, 126), children=(w, x, y))
    assert not e.rejected
    assert e.certainty == Certainty.DISPUTED and not e.complete
    assert finding(e, "CHILD_Y").decision == Decision.DISPUTED


def test_t4c_terminal_z_triangle_also_disputed():
    assert child("R", TRI, "Z").status == ChildStatus.UNCERTAIN
    e = ev("C13", TRI, "Z")
    assert e.disputed_alternatives == ["TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE"]


@pytest.mark.parametrize("role", ["W", "E", "2", "A"])
def test_t4d_triangle_other_roles_plain_fail(role):
    e = ev("C13", TRI, role)
    assert e.rejected and e.disputed_alternatives == []
    assert not child("R", TRI, role).disputed


def test_t4e_triangle_cannot_be_zigzag_y_of_double_zigzag():
    assert child("ZZ", TRI, "Y").status in (ChildStatus.FAIL, ChildStatus.PENDING)


# ====================================================================== T-5 Wave 1/A overlap exception

@pytest.mark.parametrize("role", ["1", "A"])
def test_t5a_ordinary_impulse_exception_disputed(role):
    e = ev("C01", OV, role)  # p10 "sometimes in wave 1 or A waves"
    assert e.outcome == "REJECTED_DISPUTED_ALTERNATIVE"
    assert e.disputed_alternatives == ["CLEAR4:DISPUTED_ROLE_1A_EXCEPTION"]


def test_t5b_child_relying_on_exception_is_never_verified():
    c = child("I", OV, "1")
    assert c.status == ChildStatus.UNCERTAIN
    assert any("CLEAR4:DISPUTED_ROLE_1A_EXCEPTION" in t for t in c.disputed)
    parent = ev("C01", (1000, 1035, 1020, 1080, 1060, 1100),
                children=(c, stub_child("R", "R"), stub_child("I", "I"), stub_child("R", "R"), stub_child("I", "I")))
    assert parent.certainty == Certainty.DISPUTED and not parent.complete
    assert finding(parent, "CHILD_1").decision == Decision.DISPUTED


@pytest.mark.parametrize("role", ["3", "5", "C"])
def test_t5c_no_exception_in_third_fifth_or_c(role):
    e = ev("C01", OV, role)  # p10 "never in a third wave"
    assert e.rejected and e.disputed_alternatives == []
    c = child("I", OV, role)
    assert c.status != ChildStatus.VERIFIED and not c.disputed


def test_t5d_touch_is_boundary_dispute():
    assert ev("C01", TOUCH, "1").decision_of("CLEAR4") == Decision.DISPUTED


def test_t5e_clean_impulse_passes():
    assert not ev("C01", CLR, "1").rejected


def test_t5f_unknown_role_kept_conditional_unranked():
    # U-9: unknown role -> conditional, never accepted
    e = ev("C01", OV, None)
    assert e.rejected and e.disputed_alternatives == ["CLEAR4:CONDITIONAL_ROLE_1A_EXCEPTION"]


# ====================================================================== T-6 extended impulses

@pytest.mark.parametrize("tid", ["C02", "C03", "C04"])
@pytest.mark.parametrize("role", ["1", "A", None])
def test_t6a_extensions_have_no_overlap_exception(tid, role):
    e = ev(tid, OV, role)  # p12 "Wave 4 cannot overlap wave 1."
    assert e.rejected and e.disputed_alternatives == []


def test_t6c_extension_touch_is_still_a_boundary_dispute():
    assert ev("C03", TOUCH, "1").decision_of("CLEAR4") == Decision.DISPUTED


# ====================================================================== T-7 M01 and Modern bases

@pytest.mark.parametrize("role", ["1", "A", "C", None])
def test_t7a_m01_no_overlap_exception(role):
    e = ev("M01", OV, role, prof="M")  # p24 "without penetrating the region of wave 1"
    assert e.rejected and e.disputed_alternatives == []


def test_t7b_m01_never_wave3():
    assert ev("M01", (100, 110, 105, 135, 117, 145), "3", prof="M").decision_of("NOT3") == Decision.FAIL


@pytest.mark.parametrize("role", ["1", "A"])
def test_t7d_mb_impulse_keeps_c01_exception(role):
    assert ev("MB_IMPULSE", OV, role, prof="M").disputed_alternatives == ["CLEAR4:DISPUTED_ROLE_1A_EXCEPTION"]


def test_t7e_mb_zigzag_and_flat_boundaries():
    assert ev("MB_ZIGZAG", (100, 1100, 482, 1500), prof="M").decision_of("BMAX") == Decision.PASS  # 61.8%
    assert ev("MB_ZIGZAG", (100, 1100, 481, 1500), prof="M").decision_of("BMAX") == Decision.FAIL
    assert ev("MB_FLAT", (100, 1100, 482, 1100), prof="M").decision_of("BMIN") == Decision.FAIL
    assert ev("MB_FLAT", (100, 1100, 481, 1100), prof="M").decision_of("BMIN") == Decision.PASS


def test_t7f_mb_running_flat_elon_alternative():
    e = ev("MB_RUNNING_FLAT", (100, 120, 104, 117), prof="M")
    assert e.disputed_alternatives == ["ELON:DISPUTED_B_NOT_BEYOND_ORIGIN"]


def test_t7g_mb_contracting_triangle_placement():
    assert not ev("MB_CONTRACTING_TRIANGLE", TRI, "4", prof="M").rejected
    assert ev("MB_CONTRACTING_TRIANGLE", TRI, "Y", prof="M").disputed_alternatives == [
        "TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE"]


@pytest.mark.parametrize("role,ok", [("1", True), ("5", True), ("C", True), ("3", False), ("A", False),
                                     ("B", False), ("4", False)])
def test_t7h_mb_diagonal1_placement(role, ok):
    assert ev("MB_DIAGONAL_1", D1, role, prof="M").rejected is (not ok)


@pytest.mark.parametrize("role,expected", [("1", "ok"), ("A", "ok"), ("5", "disputed"), ("C", "disputed"),
                                           ("3", "fail")])
def test_t7i_mb_diagonal2_placement(role, expected):
    e = ev("MB_DIAGONAL_2", D1, role, prof="M")
    if expected == "ok":
        assert not e.rejected
    elif expected == "disputed":
        assert e.outcome == "REJECTED_DISPUTED_ALTERNATIVE"
    else:
        assert e.rejected and not e.disputed_alternatives


def test_t7j_reference_bases_never_top_level():
    assert all(not t.top_level for k, t in modern.REGISTRY.items() if k.startswith("MB_"))
    assert sorted(k for k, t in modern.REGISTRY.items() if t.top_level) == [f"M0{i}" for i in range(1, 8)]


# ====================================================================== T-8 running-flat alternatives

def test_t8a_elon_sole_failure_disputed():
    e = ev("C20", (100, 120, 104, 117))  # spec B5 "Record alternative if B does not exceed origin"
    assert e.outcome == "REJECTED_DISPUTED_ALTERNATIVE"
    assert e.disputed_alternatives == ["ELON:DISPUTED_B_NOT_BEYOND_ORIGIN"]


def test_t8b_running_flat_positive_still_disputed_shortc():
    e = ev("C20", (100, 120, 99, 112))
    assert not e.rejected and e.certainty == Certainty.DISPUTED


def test_t8c_other_failures_remove_alternative():
    e = ev("C20", (100, 120, 104, 112))  # p22 "more than 60% of wave A" fails too
    assert e.rejected and e.disputed_alternatives == []


def test_t8d_b_exactly_at_origin():
    e = ev("C20", (100, 120, 100, 113))
    assert e.decision_of("ELON") == Decision.FAIL
    assert e.disputed_alternatives == ["ELON:DISPUTED_B_NOT_BEYOND_ORIGIN"]


def test_t8e_m05_vectors():
    assert not ev("M05", (100, 120, 99, 112), prof="M").rejected
    e = ev("M05", (100, 120, 104, 112), prof="M")
    assert e.rejected and e.disputed_alternatives == []  # MOD60 fails under both readings
    assert ev("M05", (100, 120, 85, 102), prof="M").decision_of("MOD60") == Decision.DISPUTED  # spec B15


# ====================================================================== T-9 fifth-wave near misses

def test_t9a_failure_positive():
    assert not ev("C07", (100, 120, 110, 140, 125, 139), "5").rejected


def test_t9b_equal_fifth_is_failure_not_impulse():
    p = (100, 120, 110, 140, 125, 140)
    assert not ev("C07", p, "5").rejected
    assert ev("C01", p, "5").decision_of("BEYOND5") == Decision.FAIL


def test_t9c_slight_excess_flagged_without_changing_validity():
    p = (100, 120, 110, 140, 125, 141)  # p14 "only slightly beyond the top of wave 3"
    assert ev("C07", p, "5").rejected
    e = ev("C01", p, "5")
    assert not e.rejected
    obs = finding(e, "OBS_FIFTH_EXCESS")
    assert obs.decision == Decision.NOT_APPLICABLE
    assert obs.observed["excess_ticks"] == 1 and obs.observed["near_miss_candidate"] is True


def test_t9d_large_excess_not_flagged():
    obs = finding(ev("C01", (100, 120, 110, 140, 125, 150), "5"), "OBS_FIFTH_EXCESS")
    assert obs.observed["excess_ticks"] == 10 and obs.observed["near_miss_candidate"] is False


@pytest.mark.parametrize("role", ["1", "3", "A"])
def test_t9e_failure_only_5_or_c(role):
    assert ev("C07", (100, 120, 110, 140, 125, 139), role).decision_of("ROLE5C") == Decision.FAIL


def test_t9f_developing_failure_watcher():
    # spec C5: watcher for every condition enforceable before the next pivot
    t = classic.REGISTRY["C07"]
    g = Geometry.from_prices((100, 120, 110, 140, 125), 5, role="5")
    w = [i for i in stage_invalidations(t, g) if i.rule_id == "NOTBEYOND5"]
    assert w and w[0].level_ticks == 140 and w[0].side == "above" and w[0].comparator == "strict"
    gm = Geometry.from_prices((500, 480, 490, 460, 475), 5, role="5")
    wm = [i for i in stage_invalidations(t, gm) if i.rule_id == "NOTBEYOND5"]
    assert wm and wm[0].level_ticks == 460 and wm[0].side == "below"


# ====================================================================== T-10 triangles in 4, B, X

def test_t10a_triangle_fourth_wave_verifies_parent():
    c4 = child("R", TRI, "4")
    assert c4.status == ChildStatus.VERIFIED
    kids = (stub_child("I", "I"), stub_child("R", "R"), stub_child("I", "I"), c4, stub_child("I", "I"))
    e = ev("C01", CLR, children=kids)
    assert e.complete and e.certainty == Certainty.VERIFIED_TO_DEPTH


@pytest.mark.parametrize("role", ["B", "X"])
def test_t10bc_triangle_b_and_x_verified(role):
    assert child("R", TRI, role).status == ChildStatus.VERIFIED


def test_t10d_expanding_triangle_fourth_wave():
    c = child("R", (100, 108, 98, 112, 99, 115), "4")  # text-compatible expanding triangle (p19)
    assert c.status == ChildStatus.VERIFIED and "I" not in c.kinds


# ====================================================================== invariants

def test_invariant_disputed_witness_never_verified():
    rng = random.Random(7)
    roles = ["1", "2", "3", "4", "5", "A", "B", "C", "X", "Y", "Z", "W"]
    for _ in range(400):
        p = [100]
        up = True
        for _ in range(5):
            step = rng.randint(1, 30)
            p.append(p[-1] + step if up else p[-1] - step)
            up = not up
        for prof in "CM":
            for role in roles:
                for req in ("I", "R"):
                    c = child(req, p, role, prof)
                    if c.disputed:
                        assert c.status == ChildStatus.UNCERTAIN
                    if c.status == ChildStatus.VERIFIED:
                        assert c.disputed == ()


def test_invariant_parent_with_disputed_child_never_complete():
    c = child("R", TRI, "Y")
    w = child("R", (100, 120, 110, 130), "W")
    for tid in ("C16", "C17"):
        n = classic.REGISTRY[tid].n_legs
        kids = [w, stub_child("X", "R"), c, stub_child("X", "R"), c][:n]
        path = (100, 120, 108, 126, 115, 130)[: n + 1]
        e = ev(tid, path, children=tuple(kids))
        assert not e.complete and e.certainty == Certainty.DISPUTED


def test_invariant_no_diagonal_or_triangle_witness_in_role_3_or_2():
    for p in itertools.islice(itertools.product(range(105, 125, 4), range(101, 119, 4)), 0, 40):
        path = (100, 125, p[1], 125 - 3, p[1] + 2, 120)
        try:
            Geometry.from_prices(path)
        except ValueError:
            continue
        for prof in "CM":
            for role in ("2", "3"):
                k = kinds(path, role, prof)
                assert not ({"R5"} & k)


# ====================================================================== DEF-12 13-wave extension

EXT13 = (100, 110, 105, 115, 110, 122, 116, 140, 132, 150, 143, 165, 155, 180)


def test_def12_thirteen_wave_extension_is_motive():
    # p11 "It is composed of 5, 9, 13 or 17 waves"; spec B3 k = 2 -> 13 leaves
    assert "I" in kinds(EXT13, "3")
    assert child("I", EXT13, "3").status == ChildStatus.VERIFIED


def test_def12_thirteen_wave_with_overlap_is_not_motive():
    bad = EXT13[:12] + (108, 180)  # outer wave 4 enters wave-1 territory (p12 "cannot overlap")
    assert "I" not in kinds(bad, "3")


# ====================================================================== DEF-17 memoisation is result-neutral

@pytest.mark.parametrize("prof", ["C", "M"])
def test_def17_kinds_cache_never_changes_child_evidence(prof):
    reg, pred, wit, wbr = PROFILES[prof]
    cache = {}
    for path in (D1, TRI, PAR, OV, TOUCH, CLR, TRIE, EXT13):
        for role in ("1", "3", "4", "5", "A", "B", "C", "Y"):
            for required in ("I", "R", "T", "ZZ"):
                args = (required, list(path), list(range(len(path))), _env(path), role, reg, pred, wit, 1.0, (), wbr)
                fresh = child_evidence(*args)
                cached = child_evidence(*args, kinds_cache=cache)
                again = child_evidence(*args, kinds_cache=cache)
                assert fresh.as_dict() == cached.as_dict() == again.as_dict()


def test_def12_seventeen_wave_extension_is_motive():
    # p11 "composed of 5, 9, 13 or 17 waves": wave 3 is itself a 13-wave extended five (k = 3)
    inner13 = tuple(p + 5 for p in EXT13)
    ext17 = (100, 110) + inner13 + (170, 195)  # wave 1, wave 2 end = inner start, wave 3 (13), 4, 5
    assert len(ext17) - 1 == 17
    assert "I" in kinds(ext17, "3")
    assert "I" not in kinds(ext17[:-2] + (108, 195), "3")  # outer wave 4 overlaps wave 1
