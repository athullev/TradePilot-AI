"""
Typed predicate primitives (spec B4-B6).

Each function implements one gate of ``TradePilot_Rulebook.json`` exactly,
with integer arithmetic (cross multiplication for ratios, ``Fraction`` for
line geometry). Predicates are dispatched by ID; their text descriptions are
never evaluated.

Return value: ``(Decision, observed, reason, alternative)``. Missing operands
give PENDING; an unknown enclosing role gives PENDING for role gates; a
touch on a strict boundary gives DISPUTED; SHORTC (Q) always reports DISPUTED and
MOD60 (Q) reports DISPUTED only when its two readings disagree (spec B15).

These are shared typed primitives. Each profile builds its own registry
(``classic.py`` / ``modern.py``); no profile calls another's registry.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Callable, Dict, Optional, Tuple

from ..records import ChildStatus, Decision
from .geometry import Geometry

Result = Tuple[Decision, Dict[str, Any], str, Optional[str]]
PredicateFn = Callable[[Geometry], Result]

P, F, W, D, NA = Decision.PASS, Decision.FAIL, Decision.PENDING, Decision.DISPUTED, Decision.NOT_APPLICABLE


def _pending(need: str) -> Result:
    return W, {}, f"Operand not yet final: {need}.", None


def _ok(flag: bool, obs: Dict[str, Any], fail_reason: str, pass_reason: str = "") -> Result:
    return (P, obs, pass_reason, None) if flag else (F, obs, fail_reason, None)


# ------------------------------------------------------------------ B4 impulse and path

def ORIGIN2(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("P2")
    l1, l2, mq = g.L(1), g.L(2), g.min_q_of_leg(2)
    obs = {"L1": l1, "L2": l2, "min_q_leg2": mq}
    if l2 > l1:
        return F, obs, "Wave 2 is longer in price than wave 1.", None
    if mq < 0:
        return F, obs, "Wave 2 path went beyond the origin of wave 1.", None
    return P, obs, "Equality at origin allowed." if mq == 0 else "", None


def NS3(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("P3")
    l1, l3 = g.L(1), g.L(3)
    if not g.has(5):
        if l3 >= l1:
            return P, {"L1": l1, "L3": l3}, "Third is not shorter than the first; cannot be uniquely shortest.", None
        return _pending("P5 (third shorter than first)")
    l5 = g.L(5)
    obs = {"L1": l1, "L3": l3, "L5": l5}
    if l3 < l1 and l3 < l5:
        return F, obs, "Wave 3 is uniquely the shortest of 1, 3, 5.", None
    tie = l3 == min(l1, l5)
    return P, obs, "Tie with the shortest (E tie policy: tie passes)." if tie else "", None


CLEAR4_EXCEPTION = "DISPUTED_ROLE_1A_EXCEPTION"
CLEAR4_CONDITIONAL = "CONDITIONAL_ROLE_1A_EXCEPTION"
CLEAR4_EXCEPTION_SCOPE = frozenset({"C01", "MB_IMPULSE", "C07"})


def CLEAR4(g: Geometry) -> Result:
    if not g.has(4):
        return _pending("P4")
    width = g.overlap_width(1, 4)
    obs = {"overlap_width_1_4": width, "range1": list(g.path(1)), "range4": list(g.path(4))}
    if width < 0:
        return P, obs, "", None
    if width == 0:
        return D, obs, "Wave 4 path touches wave-1 territory (boundary dispute, no strict pass).", None
    # p10 / p15: "except ... sometimes in wave 1 or A waves, but never in a third wave".
    # Known role 1/A -> disputed exception; unknown role -> conditional (spec B17, U-9).
    # The validator strips this alternative outside the source-authorised templates
    # (C01, MB_IMPULSE, C07): no exception in extensions (p12) or M01 (p24).
    if g.role in ("1", "A"):
        alternative = CLEAR4_EXCEPTION
    elif g.role is None:
        alternative = CLEAR4_CONDITIONAL
    else:
        alternative = None
    return F, obs, "Wave 4 path overlaps wave-1 territory.", alternative


def BEYOND5(g: Geometry) -> Result:
    if not g.has(5):
        return _pending("P5")
    q3, q5 = g.q(3), g.q(5)
    return _ok(q5 > q3, {"q3": q3, "q5": q5}, "Wave 5 end does not exceed the end of wave 3.")


def NOTBEYOND5(g: Geometry) -> Result:
    if not g.has(5):
        return _pending("P5")
    q3, q5 = g.q(3), g.q(5)
    return _ok(q5 <= q3, {"q3": q3, "q5": q5}, "Fifth exceeds the third (not a failure).")


def _expand(slot: int) -> PredicateFn:
    def predicate(g: Geometry) -> Result:
        if not g.has(slot):
            return _pending(f"P{slot}")
        motive = [g.L(i) for i in (1, 3, 5) if g.has(i)]
        others = [g.L(i) for i in (1, 3, 5) if i != slot and g.has(i)]
        ratio = None
        if others:
            ratio = round(g.L(slot) / max(others), 6)
        child = g.child(slot)
        obs = {"designated_leg": slot, "prominence_ratio": ratio, "prominence_cut_E": 1.20,
               "prominent_E": None if ratio is None else ratio >= 1.20, "motive_lengths": motive}
        if child is None or child.observed_legs is None:
            return W, obs, f"No finer resolution inside wave {slot}; expansion unproven.", None
        obs["child_legs"] = child.observed_legs
        if child.observed_legs == 1:
            return F, obs, f"Wave {slot} shows no subdivision at the inspected scale (not expanded).", None
        if child.status == ChildStatus.VERIFIED and "I" in child.kinds and child.observed_legs in (5, 9, 13):
            leaves = 4 + child.observed_legs  # five outer legs with the designated leg expanded
            obs["flattened_leaves"] = leaves
            if leaves in (9, 13, 17):
                return P, obs, f"Wave {slot} expands into a verified motive five ({leaves} leaves).", None
        if child.status == ChildStatus.FAIL:
            return F, obs, f"Wave {slot} child is not a motive five.", None
        return W, obs, f"Expansion of wave {slot} not verified at the inspected depth.", None
    predicate.__name__ = f"EXPAND{slot}"
    return predicate


EXPAND1, EXPAND3, EXPAND5 = _expand(1), _expand(3), _expand(5)


def OVER14(g: Geometry) -> Result:
    if not g.has(4):
        return _pending("P4")
    width = g.overlap_width(1, 4)
    obs = {"overlap_width_1_4": width}
    if width > 0:
        return P, obs, "", None
    if width == 0:
        return D, obs, "Point contact only between 1 and 4 (disputed).", None
    return F, obs, "Waves 1 and 4 do not overlap.", None


def HOLD2(g: Geometry) -> Result:
    if not g.has(4):
        return _pending("P4")
    mq4, q2 = g.min_q_of_leg(4), g.q(2)
    return _ok(mq4 >= q2, {"min_q_leg4": mq4, "q2": q2}, "Wave 4 path went beyond the origin of wave 3.")


def _lengths(g: Geometry, legs) -> Optional[Dict[str, int]]:
    if not all(g.has(i) for i in legs):
        return None
    return {f"L{i}": g.L(i) for i in legs}


def LONG1(g: Geometry) -> Result:
    lens = _lengths(g, (1, 2, 3, 4, 5))
    if lens is None:
        partial = [g.L(i) for i in range(2, 6) if g.has(i)]
        if partial and g.L(1) < max(partial):
            return F, {"L1": g.L(1), "max_other_so_far": max(partial)}, "Wave 1 is not the longest.", None
        return _pending("all five legs")
    others = [lens[f"L{i}"] for i in (2, 3, 4, 5)]
    tie = lens["L1"] == max(others)
    flag = lens["L1"] >= max(others)
    return (P, lens, "Tie with another leg (sensitivity flagged)." if tie else "", None) if flag else \
        (F, lens, "Wave 1 is not the longest of the five.", None)


def SHORT5(g: Geometry) -> Result:
    lens = _lengths(g, (1, 2, 3, 4, 5))
    if lens is None:
        return _pending("all five legs")
    others = [lens[f"L{i}"] for i in (1, 2, 3, 4)]
    flag = lens["L5"] <= min(others)
    tie = lens["L5"] == min(others)
    return (P, lens, "Tie reviewed." if tie else "", None) if flag else \
        (F, lens, "Wave 5 is not the shortest of the five.", None)


def SHORT1(g: Geometry) -> Result:
    lens = _lengths(g, (1, 2, 3, 4, 5))
    if lens is None:
        partial = [g.L(i) for i in range(2, 6) if g.has(i)]
        if partial and g.L(1) > min(partial):
            return F, {"L1": g.L(1), "min_other_so_far": min(partial)}, "Wave 1 is not the shortest.", None
        return _pending("all five legs")
    flag = lens["L1"] <= min(lens[f"L{i}"] for i in (2, 3, 4, 5))
    return _ok(flag, lens, "Wave 1 is not the shortest (expanding triangle).")


def LONG5(g: Geometry) -> Result:
    lens = _lengths(g, (1, 2, 3, 4, 5))
    if lens is None:
        return _pending("all five legs")
    flag = lens["L5"] >= max(lens[f"L{i}"] for i in (1, 2, 3, 4))
    return _ok(flag, lens, "Wave 5 is not the longest (expanding triangle).")


def _line_at(t_a: int, p_a: int, t_b: int, p_b: int, t: int) -> Fraction:
    return Fraction(p_a) + Fraction(p_b - p_a, t_b - t_a) * (t - t_a)


def CONVERGE(g: Geometry) -> Result:
    if not g.has(5):
        return _pending("P5")
    t = g.times
    q = [g.q(i) for i in range(6)]
    gap2 = _line_at(t[1], q[1], t[3], q[3], t[2]) - _line_at(t[2], q[2], t[4], q[4], t[2])
    gap5 = _line_at(t[1], q[1], t[3], q[3], t[5]) - _line_at(t[2], q[2], t[4], q[4], t[5])
    obs = {"gap_t2": str(gap2), "gap_t5": str(gap5)}
    return _ok(gap2 > gap5 > 0, obs, "Diagonal channel lines 1-3 and 2-4 do not converge.")


def _role(allowed, rule):
    def predicate(g: Geometry) -> Result:
        obs = {"role": g.role, "allowed": list(allowed)}
        if g.role is None:
            return W, obs, f"Enclosing role unknown; conditional on role in {list(allowed)}.", None
        return _ok(g.role in allowed, obs, f"Role {g.role} not permitted ({rule}).")
    return predicate


ROLE5C = _role(("5", "C"), "ROLE5C")


def _role_with_disputed(allowed, disputed_roles, alternative, rule, disputed_reason):
    """Strict role list; listed source-conflict roles FAIL with an unranked disputed alternative."""
    def predicate(g: Geometry) -> Result:
        obs = {"role": g.role, "allowed": list(allowed)}
        if g.role is None:
            return W, obs, f"Enclosing role unknown; conditional on role in {list(allowed)}.", None
        if g.role in allowed:
            return P, obs, "", None
        if g.role in disputed_roles:
            return F, obs, f"Role {g.role} not permitted ({rule}); {disputed_reason}", alternative
        return F, obs, f"Role {g.role} not permitted ({rule}).", None
    return predicate


# p14 "Diagonal triangles type 2 occur in waves 1 and A"; p13 "Experience shows it can also
# occur in a wave 5 or C, though the Elliott Wave Principle does not allow this" (spec B5).
ROLE12 = _role_with_disputed(("1", "A"), ("5", "C"), "DISPUTED_OBSERVED_TERMINAL_VARIANT", "ROLE12",
                             "observed terminal variant kept as a disputed alternative (p13, spec B5).")

# p20 "Triangles occur only in waves B, X and 4. Never in wave 2 or A."; p21 "A triangle in a
# Combination should normally occur at the end" with figure triangle = Y (spec B3).
TRI = _role_with_disputed(("B", "X", "X1", "X2", "4"), ("Y", "Z"), "DISPUTED_TERMINAL_COMBINATION_TRIANGLE",
                          "TRI", "terminal combination triangle kept as the disputed p21 interpretation (spec B3).")


def _diag1_position(wave1_permitted: bool, rule: str):
    """
    Placement of diagonal type 1 (p13 "occur in waves 5, C and sometimes in wave 1").
    Position is the only discriminator from a contracting triangle at depth 1
    (p12 "Don't confuse them with corrective triangles").
    """
    def predicate(g: Geometry) -> Result:
        obs = {"role": g.role, "allowed": ["5", "C"] + (["1"] if wave1_permitted else [])}
        if g.role is None:
            return W, obs, "Enclosing role unknown; conditional on role in 5, C (or 1).", None
        if g.role in ("5", "C"):
            return P, obs, "", None
        if g.role == "1":
            if wave1_permitted:
                return P, obs, "Modern: wave 1 may contain a diagonal 1 (p23).", None
            return (F, obs, "Classic: 'sometimes in wave 1' (p13) states no condition; kept as a disputed "
                            "alternative, never an unconditional acceptance.", "DISPUTED_DIAG1_WAVE1")
        if g.role == "A":
            return F, obs, "Diagonal type 1 placement in A is not listed by the source (p13).", None
        return (F, obs, f"Diagonal type 1 cannot occupy role {g.role}: only waves 1, 3, 5, A and C can be "
                        "impulsive (p36) and wave 3 never overlaps (p10, p36).", None)
    return predicate


DIAG1POS = _diag1_position(False, "DIAG1POS")
MDIAG1POS = _diag1_position(True, "MDIAG1POS")


def NOT3(g: Geometry) -> Result:
    obs = {"role": g.role}
    if g.role is None:
        return W, obs, "Enclosing role unknown (NOT3 pending).", None
    return _ok(g.role != "3", obs, "Impulse 2 never occurs in a wave 3.")


# ------------------------------------------------------------------ B5 shape and component (ABC uses pivots 0,A=1,B=2,C=3)

def BMAX(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("PB")
    la, lb = g.L(1), g.L(2)
    return _ok(1000 * lb <= 618 * la, {"LA": la, "LB": lb, "lhs_1000LB": 1000 * lb, "rhs_618LA": 618 * la},
               "Wave B retraces more than 61.8% of A.")


def CBEYOND(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    qa, qc = g.q(1), g.q(3)
    return _ok(qc > qa, {"qA": qa, "qC": qc}, "Wave C does not pass the end of A.")


def BMIN(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("PB")
    la, lb = g.L(1), g.L(2)
    return _ok(1000 * lb > 618 * la, {"LA": la, "LB": lb}, "Wave B does not retrace more than 61.8% of A.")


def BORIGIN(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("PB")
    qb = g.q(2)
    return _ok(qb < 0, {"qB": qb}, "Wave B does not pass the origin of A.")


def ELEC(g: Geometry) -> Result:
    if not g.has(5):
        return _pending("PE")
    lc, le = g.L(3), g.L(5)
    return _ok(le <= lc, {"LC": lc, "LE": le}, "Wave E is longer than wave C.")


def ELON(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("PB")
    qb = g.q(2)
    if qb < 0:
        return P, {"qB": qb}, "", None
    # ELON is a proposed interpretation (P) of the p22 drawing; spec B5 "Record alternative
    # if B does not exceed origin".
    return F, {"qB": qb}, "B does not exceed the origin (elongated-B convention, P).", "DISPUTED_B_NOT_BEYOND_ORIGIN"


def CMAX(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    lb, lc = g.L(2), g.L(3)
    return _ok(lc <= lb, {"LB": lb, "LC": lc}, "Wave C retraces more than 100% of B.")


def C60A(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    la, lc = g.L(1), g.L(3)
    return _ok(5 * lc > 3 * la, {"LA": la, "LC": lc}, "Wave C does not exceed 60% of A (strict).")


def SHORTC(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    la, lb, lc = g.L(1), g.L(2), g.L(3)
    a_low, a_high = g.path(1)
    c_low, c_high = g.path(3)
    obs = {
        "LC_over_LA": f"{lc}/{la}", "LC_over_LB": f"{lc}/{lb}",
        "c_path_intersects_A_range": min(a_high, c_high) - max(a_low, c_low) >= 0,
        "c_reaches_A_end": g.q(3) >= g.q(1),
        "b_clear_three": None if g.child(2) is None else g.child(2).status.value,
    }
    return D, obs, "'Very short' C has no numeric cutoff in the source (Q): unresolved.", None


def LINK(g: Geometry) -> Result:
    if g.observed < g.n_legs:
        return _pending("all components")
    statuses = [g.child(i) for i in range(1, g.n_legs + 1)]
    obs = {"components": [None if c is None else c.status.value for c in statuses]}
    if any(c is not None and c.status == ChildStatus.FAIL for c in statuses):
        return F, obs, "A named component or connector is of the wrong kind.", None
    if all(c is not None and c.status == ChildStatus.VERIFIED for c in statuses):
        return P, obs, "", None
    return W, obs, "Component kinds not all verified at the inspected depth.", None


def BRIDGE(g: Geometry) -> Result:
    obs = {"role": g.role}
    if g.role is None:
        return W, obs, "X needs a parent with flanking corrections (pending).", None
    if g.role not in ("X", "X1", "X2"):
        return F, obs, "A connector outside an X slot is not permitted (no standalone X).", None
    return P, obs, "", None


# ------------------------------------------------------------------ B6 correction and subtype

def DEEP4(g: Geometry) -> Result:
    if not g.has(4):
        return _pending("P4")
    l3, l4 = g.L(3), g.L(4)
    obs = {"L3": l3, "L4": l4, "lower_edge": 515 * l3 <= 1000 * l4, "upper_edge": 1000 * l4 <= 620 * l3,
           "ratio_L4_L3": round(l4 / l3, 6)}
    return _ok(515 * l3 <= 1000 * l4 <= 620 * l3, obs, "Wave 4 retracement outside 51.5%-62% of wave 3.")


def BDEEP(g: Geometry) -> Result:
    if not g.has(2):
        return _pending("PB")
    la, lb = g.L(1), g.L(2)
    return _ok(1000 * lb > 618 * la, {"LA": la, "LB": lb}, "Wave B not deeper than 61.8% of A (ZigzagFlat split).")


def CSHORTA(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    return _ok(g.L(3) < g.L(1), {"LA": g.L(1), "LC": g.L(3)}, "Wave C is not shorter than A.")


def CNOTBEYOND(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    return _ok(g.q(3) <= g.q(1), {"qA": g.q(1), "qC": g.q(3)}, "Wave C passes the end of A.")


def CBEFORE(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    return _ok(g.q(3) < g.q(1), {"qA": g.q(1), "qC": g.q(3)}, "Wave C reaches the end of A.")


def CSHORTB(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    return _ok(g.L(3) < g.L(2), {"LB": g.L(2), "LC": g.L(3)}, "Wave C is not shorter than B.")


def MOD60(g: Geometry) -> Result:
    if not g.has(3):
        return _pending("PC")
    la, lb, lc = g.L(1), g.L(2), g.L(3)
    vs_a, vs_b = 5 * lc > 3 * la, 5 * lc > 3 * lb
    obs = {"LA": la, "LB": lb, "LC": lc, "over_60pct_of_A": vs_a, "over_60pct_of_B": vs_b}
    if vs_a and vs_b:
        return P, obs, "Both 60% readings pass; short-C description still logged.", None
    if vs_a or vs_b:
        return D, obs, "The 60% reference leg is not stated; the two readings disagree (Q).", None
    return F, obs, "C retraces 60% or less under both readings.", None


def _mid_slope(g: Geometry):
    t = g.times
    p = g.prices
    m_ac = Fraction(p[3] - p[1], t[3] - t[1])
    m_bd = Fraction(p[4] - p[2], t[4] - t[2])
    gap2 = _line_at(t[1], g.q(1), t[3], g.q(3), t[2]) - _line_at(t[2], g.q(2), t[4], g.q(4), t[2])
    gap5 = _line_at(t[1], g.q(1), t[3], g.q(3), t[5]) - _line_at(t[2], g.q(2), t[4], g.q(4), t[5])
    eps = Fraction(1, t[5] - t[1])  # one tick per (t5 - t1) bars, in ticks per bar
    return m_ac, m_bd, (m_ac + m_bd) / 2, eps, gap2, gap5


def _slope(direction: int):
    def predicate(g: Geometry) -> Result:
        if not g.has(5):
            return _pending("PE")
        m_ac, m_bd, mid, eps, gap2, gap5 = _mid_slope(g)
        obs = {"m_AC_ticks_per_bar": str(m_ac), "m_BD_ticks_per_bar": str(m_bd), "mid_slope": str(mid),
               "eps_slope": str(eps), "gap_t2": str(gap2), "gap_t5": str(gap5)}
        shrinking = gap2 > gap5 > 0
        if not shrinking:
            return F, obs, "Triangle sides do not show a shrinking positive width.", None
        if direction > 0:
            return _ok(mid > eps, obs, "Midline slope is not rising beyond eps (UP).")
        return _ok(mid < -eps, obs, "Midline slope is not falling beyond eps (DOWN).")
    return predicate


UP = _slope(+1)
DOWN = _slope(-1)


ALL_PREDICATES: Dict[str, PredicateFn] = {
    "ORIGIN2": ORIGIN2, "NS3": NS3, "CLEAR4": CLEAR4, "BEYOND5": BEYOND5, "NOTBEYOND5": NOTBEYOND5,
    "EXPAND1": EXPAND1, "EXPAND3": EXPAND3, "EXPAND5": EXPAND5, "OVER14": OVER14, "HOLD2": HOLD2,
    "LONG1": LONG1, "SHORT5": SHORT5, "SHORT1": SHORT1, "LONG5": LONG5, "CONVERGE": CONVERGE,
    "ROLE12": ROLE12, "ROLE5C": ROLE5C, "BMAX": BMAX, "CBEYOND": CBEYOND, "LINK": LINK, "BMIN": BMIN,
    "BORIGIN": BORIGIN, "TRI": TRI, "ELEC": ELEC, "ELON": ELON, "CMAX": CMAX, "C60A": C60A,
    "SHORTC": SHORTC, "BRIDGE": BRIDGE, "DEEP4": DEEP4, "NOT3": NOT3, "BDEEP": BDEEP, "CSHORTA": CSHORTA,
    "CNOTBEYOND": CNOTBEYOND, "CBEFORE": CBEFORE, "CSHORTB": CSHORTB, "MOD60": MOD60, "UP": UP, "DOWN": DOWN,
    "DIAG1POS": DIAG1POS, "MDIAG1POS": MDIAG1POS,
}

GATE_CLASSES: Dict[str, str] = {
    "ORIGIN2": "H", "NS3": "H", "CLEAR4": "H", "BEYOND5": "H", "NOTBEYOND5": "H", "EXPAND1": "P",
    "EXPAND3": "P", "EXPAND5": "P", "OVER14": "H", "HOLD2": "H", "LONG1": "H", "SHORT5": "H", "SHORT1": "H",
    "LONG5": "H", "CONVERGE": "H", "ROLE12": "H", "ROLE5C": "H", "BMAX": "H", "CBEYOND": "H", "LINK": "H",
    "BMIN": "H", "BORIGIN": "H", "TRI": "H", "ELEC": "H", "ELON": "P", "CMAX": "H", "C60A": "H", "SHORTC": "Q",
    "BRIDGE": "H", "DEEP4": "P", "NOT3": "H", "BDEEP": "P", "CSHORTA": "H", "CNOTBEYOND": "H", "CBEFORE": "H",
    "CSHORTB": "H", "MOD60": "Q", "UP": "P", "DOWN": "P", "DIAG1POS": "H", "MDIAG1POS": "H",
}
