"""
Final-validation catalogue (Gate 3): every top-level template of both profiles, checked
in both orientations for
  positive     - its source fixture is not rejected,
  negative     - a single-pivot perturbation exists that is rejected by one of the
                 template's own class-H gates (seeded search; the rejecting gate is
                 attributed),
  wrong child  - a child of the wrong kind fails the parent (spec B17 negative control),
  incomplete   - an unfinished prefix is never rejected on account of the unseen legs.
All paths are SYNTHETIC; real-market behaviour is covered separately.
"""
import random

import pytest

from services.elliott_wave.patterns import classic, modern
from services.elliott_wave.patterns.geometry import Geometry, stub_child
from services.elliott_wave.patterns.predicates import GATE_CLASSES
from services.elliott_wave.patterns.validator import evaluate
from services.elliott_wave.records import Decision

PROFILES = {"C": (classic.REGISTRY, classic.PREDICATES), "M": (modern.REGISTRY, modern.PREDICATES)}
TEMPLATES = [(p, tid) for p, (reg, _) in PROFILES.items() for tid, t in reg.items()
             if t.top_level and t.synthetic_path]
GOOD = {"I": "I", "R": "R", "R3": "R", "I5": "I", "ZZ": "ZZ", "FL": "FL", "X": "R"}
LEGS = {"R3": 3, "I5": 5, "ZZ": 3, "FL": 3}
WRONG = {"I": ("R", 3), "I5": ("R", 3), "R": ("I", 5), "R3": ("I", 5), "ZZ": ("I", 5), "FL": ("I", 5), "X": ("I", 5)}


def _children(t, n):
    return [stub_child(k, GOOD[k], LEGS.get(k)) for k in t.children][:n]


def _eval(prof, tid, prices, mirror=False, children=None, role=None):
    reg, pred = PROFILES[prof]
    t = reg[tid]
    g = Geometry.from_prices(prices, t.n_legs, role=role,
                             children=children if children is not None else _children(t, len(prices) - 1))
    if mirror:
        g = g.mirrored(about=1000)
    return evaluate(t, g, pred)


def _alternates(prices):
    s = [b - a for a, b in zip(prices, prices[1:])]
    return all(x != 0 for x in s) and all((a > 0) != (b > 0) for a, b in zip(s, s[1:]))


@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("prof,tid", TEMPLATES)
def test_positive_fixture_not_rejected(prof, tid, mirror):
    reg, _ = PROFILES[prof]
    # M06 (rising midline) and M07 (falling midline) are direction-specific: the mirror image
    # of one is the other (p23 ascending / descending triangle).
    target = {"M06": "M07", "M07": "M06"}.get(tid, tid) if mirror else tid
    ev = _eval(prof, target, list(reg[tid].synthetic_path), mirror)
    # A fixture may be a recorded source conflict (disputed) but is never a plain rejection.
    assert ev.outcome != "REJECTED", (tid, [(f.rule_id, f.decision.value, f.reason) for f in ev.findings
                                            if f.decision == Decision.FAIL])


STRUCTURAL_GATES = {"LINK", "BRIDGE"}


def _hard(prof, tid):
    return {g for g in PROFILES[prof][0][tid].tests if GATE_CLASSES.get(g) == "H"}


def test_only_combinations_lack_price_hard_gates():
    # p20-21 define combinations by component kinds (corrective W/Y/Z, corrective X); the
    # source gives them no price restriction, so their negatives are child-based (LINK).
    structural = {tid for p, tid in TEMPLATES if _hard(p, tid) <= STRUCTURAL_GATES}
    assert structural == {"C09", "C10", "C16", "C17", "C18", "C19"}


@pytest.mark.parametrize("prof,tid", [(p, t) for p, t in TEMPLATES if _hard(p, t) <= STRUCTURAL_GATES])
def test_combination_negative_is_rejected_by_link(prof, tid):
    reg, _ = PROFILES[prof]
    t = reg[tid]
    prices = list(t.synthetic_path)
    kids = _children(t, len(prices) - 1)
    kids[0] = stub_child(t.children[0], "I", 5)  # W must be corrective (p20)
    ev = _eval(prof, tid, prices, children=kids)
    assert ev.outcome == "REJECTED" and ev.decision_of("LINK") == Decision.FAIL


@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("prof,tid", [(p, t) for p, t in TEMPLATES if not _hard(p, t) <= STRUCTURAL_GATES])
def test_negative_perturbation_rejected_by_own_hard_gate(prof, tid, mirror):
    reg, _ = PROFILES[prof]
    t = reg[tid]
    base = list(t.synthetic_path)
    hard = {g for g in t.tests if GATE_CLASSES.get(g) == "H"}
    rng = random.Random(f"{prof}{tid}{mirror}")
    span = max(base) - min(base)
    found = None
    for _ in range(4000):
        p = list(base)
        i = rng.randrange(1, len(p))
        p[i] = p[i] + rng.randint(-int(span), int(span))
        if not _alternates(p):
            continue
        ev = _eval(prof, tid, p, mirror)
        if ev.outcome == "REJECTED":
            fails = {f.rule_id for f in ev.findings if f.decision == Decision.FAIL}
            if fails & hard:
                found = (p, sorted(fails & hard))
                break
    assert found is not None, f"{tid}: no single-pivot negative rejected by its own H gates {sorted(hard)}"


@pytest.mark.parametrize("prof,tid", [(p, t) for p, t in TEMPLATES if PROFILES[p][0][t].children])
def test_wrong_kind_child_fails_parent(prof, tid):
    reg, _ = PROFILES[prof]
    t = reg[tid]
    prices = list(t.synthetic_path)
    kids = _children(t, len(prices) - 1)
    slot = next(i for i, k in enumerate(t.children[:len(prices) - 1]) if k in WRONG)
    kind, legs = WRONG[t.children[slot]]
    kids[slot] = stub_child(t.children[slot], kind, legs)
    ev = _eval(prof, tid, prices, children=kids)
    assert ev.rejected, (tid, slot, ev.outcome)
    assert any(f.decision == Decision.FAIL and f.rule_id.startswith("CHILD") for f in ev.findings), \
        [(f.rule_id, f.decision.value) for f in ev.findings]


@pytest.mark.parametrize("prof,tid", TEMPLATES)
def test_incomplete_prefix_is_pending_not_rejected_for_unseen_legs(prof, tid):
    reg, _ = PROFILES[prof]
    t = reg[tid]
    full = list(t.synthetic_path)
    for k in range(2, len(full)):
        ev = _eval(prof, tid, full[:k])
        assert not ev.complete
        # Whatever fails on a prefix must be decidable from the pivots already seen: the same
        # gate must also fail on the full fixture, otherwise the prefix was judged on unseen legs.
        full_ev = _eval(prof, tid, full)
        prefix_fails = {f.rule_id for f in ev.findings if f.decision == Decision.FAIL}
        full_fails = {f.rule_id for f in full_ev.findings if f.decision == Decision.FAIL}
        assert prefix_fails <= full_fails, (tid, k, prefix_fails - full_fails)
