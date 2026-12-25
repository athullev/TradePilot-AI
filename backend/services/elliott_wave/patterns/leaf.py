"""
Finite child proof at inspection depth 1 (spec B17 leaf contract).

The sub-legs of one parent leg are the alternating swings of the next finer
scale between the parent's two boundary pivots. A single primitive swing
carries no internal type. A leaf family check verifies arity, signed path,
outer price tests and the bound role; deeper internals are OUT_OF_SCOPE.

- 3 sub-legs: R3 if a corrective-three geometry of this profile is eligible.
- 5 sub-legs: I if a motive geometry is eligible; R5 if a triangle geometry
  is eligible (role-bound). Both -> UNCERTAIN fork.
- 7 / 11 sub-legs: compressed WXY / WXYXZ (3-1-3[-1-3]) corrective.
- 9 / 13 / 17 sub-legs: motive with one designated extension (5+4k), k = 1, 2, 3
  (p11 "composed of 5, 9, 13 or 17 waves"); k >= 2 groups the extended slot
  recursively within the same finer-scale swings.
- Anything else, or nothing eligible: PENDING (unresolved), never a guess.
- A required kind contradicted by the only eligible kinds: FAIL.
- A required kind supported only by a witness that is rejected solely by a known
  source conflict (disputed alternative): UNCERTAIN with ``disputed`` tags. The
  parent becomes DISPUTED and unranked; it can never be VERIFIED (spec B2, B3).
- The enclosing role (the parent label) is bound to every witness, so placement
  rules (DIAG1POS, TRI, ROLE12, ROLE5C, NOT3, CLEAR4 exception) apply recursively.

Witness templates come from the profile's own registry.
"""

from __future__ import annotations

from typing import Dict, List, Mapping, Optional, Sequence, Set, Tuple

from ..records import ChildStatus, Range
from .geometry import ChildEvidence, Geometry, _kind_satisfies
from .template import Template


_ROLE_PENDING_OK = ("TRI", "ROLE12", "ROLE5C", "NOT3", "DIAG1POS", "MDIAG1POS", "EXPAND1", "EXPAND3", "EXPAND5",
                    "LINK", "BRIDGE")

ELIGIBLE, DISPUTED, INELIGIBLE = "ELIGIBLE", "DISPUTED", "INELIGIBLE"


def _witness_outcome(template: Template, g: Geometry, predicates) -> Tuple[str, Tuple[str, ...]]:
    """
    ELIGIBLE: outer gates hold (children beyond depth are out of scope).
    DISPUTED: rejected only by known source conflicts (every hard failure carries an
    alternative); the shape is kept as an unranked disputed witness, never a verified one.
    INELIGIBLE: anything else.
    """
    from .validator import evaluate  # local import: validator <-> leaf

    ev = evaluate(template, g, predicates)
    blocking_pending = any(f.decision.value == "PENDING" and f.rule_id not in _ROLE_PENDING_OK for f in ev.findings)
    if blocking_pending:
        return INELIGIBLE, ()
    if not ev.rejected:
        return ELIGIBLE, ()
    if ev.disputed_alternatives:
        return DISPUTED, tuple(f"{template.id}:{a}" for a in ev.disputed_alternatives)
    return INELIGIBLE, ()


def _eligible(template: Template, g: Geometry, predicates) -> bool:
    """Outer gates only; children beyond depth are out of scope (not required)."""
    return _witness_outcome(template, g, predicates)[0] == ELIGIBLE


def _sub(prices: Sequence[int], times: Sequence[int], paths: Sequence[Range], start: int, legs: int,
         role: Optional[str], tick: float) -> Geometry:
    return Geometry(prices=tuple(prices[start:start + legs + 1]), times=tuple(times[start:start + legs + 1]),
                    paths=tuple(paths[start:start + legs]), n_legs=legs, tick=tick, role=role)


def witnessed_kinds(prices: Sequence[int], times: Sequence[int], paths: Sequence[Range], role: Optional[str],
                    registry: Mapping[str, Template], predicates, witness: Mapping, tick: float = 1.0,
                    witness_by_role: Optional[Mapping[str, Tuple[str, ...]]] = None) -> Tuple[Set[str], str]:
    kinds, _, _, notes = witnessed_kinds_detailed(prices, times, paths, role, registry, predicates, witness, tick,
                                                  witness_by_role)
    return kinds, notes


def witnessed_kinds_detailed(prices: Sequence[int], times: Sequence[int], paths: Sequence[Range],
                             role: Optional[str], registry: Mapping[str, Template], predicates, witness: Mapping,
                             tick: float = 1.0, witness_by_role: Optional[Mapping[str, Tuple[str, ...]]] = None
                             ) -> Tuple[Set[str], Set[str], Tuple[str, ...], str]:
    """
    Returns (kinds, disputed_kinds, disputed_tags, notes). ``kinds`` come from eligible
    witnesses only; ``disputed_kinds`` from witnesses rejected solely by a known source
    conflict. The enclosing role is bound to every witness (spec B17 role binding).
    """
    n = len(prices) - 1
    kinds: Set[str] = set()
    disputed_kinds: Set[str] = set()
    tags: List[str] = []
    notes: List[str] = []

    def scan(ids, g):
        hits, disputed = [], []
        for tid in dict.fromkeys(ids):
            outcome, t = _witness_outcome(registry[tid], g, predicates)
            if outcome == ELIGIBLE:
                hits.append(tid)
            elif outcome == DISPUTED:
                disputed.append(tid)
                tags.extend(t)
        return hits, disputed

    def motive_ids():
        ids = tuple(witness["I"])
        if witness_by_role and role in witness_by_role:
            ids = ids + tuple(witness_by_role[role])
        return ids

    if n == 3:
        g = _sub(prices, times, paths, 0, 3, role, tick)
        hits, disputed = scan(witness["R3"], g)
        if hits:
            kinds |= {"R", "R3"}
            notes.append(f"three: {hits}")
            if any(h in witness["ZZ"] for h in hits):
                kinds.add("ZZ")
            if any(h in witness["FL"] for h in hits):
                kinds.add("FL")
        if disputed:
            disputed_kinds |= {"R", "R3"}
            notes.append(f"disputed three: {disputed}")
    elif n == 5:
        g = _sub(prices, times, paths, 0, 5, role, tick)
        motive, motive_d = scan(motive_ids(), g)
        tri, tri_d = scan(witness["R5"], g)
        if motive:
            kinds.add("I")
            notes.append(f"motive five: {motive}")
        if tri:
            kinds |= {"R", "R5"}
            notes.append(f"triangle: {tri}")
        if motive_d:
            disputed_kinds.add("I")
            notes.append(f"disputed motive five: {motive_d}")
        if tri_d:
            disputed_kinds |= {"R", "R5"}
            notes.append(f"disputed triangle: {tri_d}")
    elif n in (7, 11):
        groups = [(0, 3), (4, 3)] if n == 7 else [(0, 3), (4, 3), (8, 3)]
        three_ids = tuple(witness["R3"])
        ok = all(scan(three_ids, _sub(prices, times, paths, s, l, None, tick))[0] for s, l in groups)
        tags.clear()  # component-level disputes are not propagated through compressed combinations
        if ok:
            kinds.add("R")
            notes.append(f"compressed {'WXY' if n == 7 else 'WXYXZ'} with corrective components")
    elif n in (9, 13, 17):
        k = (n - 5) // 4
        for slot in (1, 3, 5):
            outer = _compress_extension(prices, times, paths, slot, k)
            if outer is None:
                continue
            o_prices, o_times, o_paths, inner = outer
            og = Geometry(prices=tuple(o_prices), times=tuple(o_times), paths=tuple(o_paths), n_legs=5, tick=tick,
                          role=role)
            ig = Geometry(prices=tuple(inner[0]), times=tuple(inner[1]), paths=tuple(inner[2]),
                          n_legs=len(inner[0]) - 1, tick=tick, role=str(slot))
            if ig.n_legs == 5:
                inner_ok = any(_eligible(registry[t], ig, predicates) for t in witness["I"])
            else:
                # k >= 2: the extended slot is itself an extended five (p11-12: 5, 9, 13 or 17 waves);
                # same finer-scale swings, grouped recursively.
                inner_kinds, _ = witnessed_kinds(inner[0], inner[1], inner[2], str(slot), registry, predicates,
                                                 witness, tick)
                inner_ok = "I" in inner_kinds
            if any(_eligible(registry[t], og, predicates) for t in motive_ids()) and inner_ok:
                kinds.add("I")
                notes.append(f"extended motive ({n} leaves, slot {slot})")
                break
    else:
        notes.append(f"{n} sub-legs: no leaf template at depth 1")
    if not disputed_kinds:
        tags.clear()
    return kinds, disputed_kinds, tuple(dict.fromkeys(tags)), "; ".join(notes)


def _compress_extension(prices, times, paths, slot: int, k: int):
    """Collapse one designated motive slot of 4k+1 leaves (5+4k in all) back to 5 outer legs."""
    if k < 1:
        return None
    span = 4 * k + 1
    start = {1: 0, 3: 2, 5: 4}[slot]
    inner_idx = list(range(start, start + span + 1))
    if inner_idx[-1] >= len(prices):
        return None
    outer_idx = list(range(0, start + 1)) + list(range(start + span, len(prices)))
    if len(outer_idx) != 6:
        return None
    o_prices = [prices[i] for i in outer_idx]
    o_times = [times[i] for i in outer_idx]
    o_paths = []
    for a, b in zip(outer_idx, outer_idx[1:]):
        lows = [paths[j][0] for j in range(a, b)]
        highs = [paths[j][1] for j in range(a, b)]
        o_paths.append((min(lows), max(highs)))
    inner = ([prices[i] for i in inner_idx], [times[i] for i in inner_idx],
             [paths[j] for j in range(start, start + span)])
    # Alternation sanity of the collapsed outer path.
    for i in range(1, 6):
        if (o_prices[i] - o_prices[i - 1]) * (o_prices[1] - o_prices[0]) * (-1) ** (i - 1) <= 0:
            return None
    return o_prices, o_times, o_paths, inner


def child_evidence(required: str, sub_prices: Optional[Sequence[int]], sub_times: Optional[Sequence[int]],
                   sub_paths: Optional[Sequence[Range]], role: Optional[str], registry, predicates, witness,
                   tick: float = 1.0, pivot_ids: Sequence[str] = (), witness_by_role=None,
                   detail: str = "", kinds_cache: Optional[Dict] = None) -> ChildEvidence:
    if sub_prices is None:
        return ChildEvidence(required, ChildStatus.PENDING, None, (), detail or "No finer resolution available.")
    n = len(sub_prices) - 1
    if n == 1:
        return ChildEvidence(required, ChildStatus.PENDING, 1, (),
                             "Single primitive swing: internal kind not observable at this depth.", tuple(pivot_ids))
    key = (tuple(sub_prices), tuple(sub_times), tuple(sub_paths), role, tick)
    hit = kinds_cache.get(key) if kinds_cache is not None else None
    if hit is None:
        # Witnessed kinds depend on the path and the bound role only, not on the required kind.
        hit = witnessed_kinds_detailed(sub_prices, sub_times, sub_paths, role, registry, predicates, witness, tick,
                                       witness_by_role)
        if kinds_cache is not None:
            kinds_cache[key] = hit
    kinds, disputed_kinds, tags, notes = hit
    kinds_t = tuple(sorted(kinds))
    ok = bool(kinds) and _kind_satisfies(required, kinds_t, n)
    if not ok and disputed_kinds and _kind_satisfies(required, tuple(sorted(disputed_kinds)), n):
        # Supported only by a disputed source interpretation: never VERIFIED (spec B2/B3).
        return ChildEvidence(required, ChildStatus.UNCERTAIN, n, kinds_t,
                             f"Only a disputed interpretation fits: {notes}", tuple(pivot_ids), disputed=tags)
    if not kinds:
        return ChildEvidence(required, ChildStatus.PENDING, n, (), f"Unresolved at depth 1 ({notes or 'no template'}).",
                             tuple(pivot_ids))
    motive = "I" in kinds
    corrective = bool(kinds & {"R", "R3", "R5", "ZZ", "FL"})
    if ok and motive and corrective:
        return ChildEvidence(required, ChildStatus.UNCERTAIN, n, kinds_t, f"Both kinds fit: {notes}", tuple(pivot_ids))
    if ok:
        return ChildEvidence(required, ChildStatus.VERIFIED, n, kinds_t, notes, tuple(pivot_ids))
    return ChildEvidence(required, ChildStatus.FAIL, n, kinds_t, f"Known {kinds_t} where {required} is required: {notes}",
                         tuple(pivot_ids))
