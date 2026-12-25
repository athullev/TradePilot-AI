"""
Template evaluation (spec B2, B3, B17).

- Run every named test on the candidate (prefix) as soon as operands are
  final. PASS, FAIL, PENDING, DISPUTED and NOT_APPLICABLE stay distinct.
- The first proven non-conflicting mandatory failure invalidates the
  interpretation; all failure reasons are retained.
- If a known source conflict is the sole obstacle, the strict failure is
  preserved and an unranked DISPUTED interpretation is recorded.
- Completion needs every boundary, every test PASS and every required child
  VERIFIED at the declared inspection depth (1). Otherwise the shape is
  partial and its certainty UNCERTAIN.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Dict, List, Mapping, Optional

from ..records import Certainty, ChildStatus, Decision, Finding
from . import predicates as _p
from .geometry import ChildEvidence, Geometry
from .template import Template, stage_invalidations

INSPECTION_DEPTH = 1

# Engineering tolerance (class E) reused from the D1/D3 projection tolerance: k=2 ticks,
# dr=0.02 of the reference leg (wave 5). Used only to tag a near-miss observation; it never
# changes eligibility, certainty or ranking (p14 gives no numeric threshold).
NEAR_MISS_K_TICKS = 2
NEAR_MISS_DELTA_R = Fraction(2, 100)


@dataclass(frozen=True)
class Evaluation:
    template: Template
    geometry: Geometry
    findings: List[Finding]
    children: List[Optional[ChildEvidence]]
    rejected: bool
    complete: bool
    certainty: Certainty
    disputed_alternatives: List[str] = field(default_factory=list)
    info: Dict[str, Any] = field(default_factory=dict)

    @property
    def failures(self) -> List[Finding]:
        return [f for f in self.findings if f.decision == Decision.FAIL]

    @property
    def pending(self) -> List[Finding]:
        return [f for f in self.findings if f.decision == Decision.PENDING]

    @property
    def disputes(self) -> List[Finding]:
        return [f for f in self.findings if f.decision == Decision.DISPUTED]

    @property
    def outcome(self) -> str:
        if self.rejected:
            return "REJECTED_DISPUTED_ALTERNATIVE" if self.disputed_alternatives else "REJECTED"
        if self.certainty == Certainty.DISPUTED:
            return "DISPUTED"
        return "COMPLETE" if self.complete else "PARTIAL"

    def decision_of(self, rule_id: str) -> Optional[Decision]:
        for f in self.findings:
            if f.rule_id == rule_id:
                return f.decision
        return None

    def verified_slots(self) -> int:
        return sum(1 for c in self.children if c is not None and c.status == ChildStatus.VERIFIED)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "template": self.template.id, "profile": self.template.profile, "outcome": self.outcome,
            "rejected": self.rejected, "complete": self.complete, "certainty": self.certainty.value,
            "findings": [f.as_dict() for f in self.findings],
            "children": [None if c is None else c.as_dict() for c in self.children],
            "disputed_alternatives": list(self.disputed_alternatives), "info": self.info,
            "inspection_depth": INSPECTION_DEPTH,
        }


def evaluate(template: Template, g: Geometry, predicates: Mapping[str, _p.PredicateFn]) -> Evaluation:
    if g.n_legs != template.n_legs:
        raise ValueError(f"{template.id} needs {template.n_legs} legs, geometry declares {g.n_legs}.")
    findings: List[Finding] = []
    for gate in template.tests:
        fn = predicates.get(gate)
        if fn is None:
            raise KeyError(f"Unregistered predicate {gate} in {template.profile}.")
        decision, observed, reason, alternative = fn(g)
        if gate == "CLEAR4" and alternative and template.id not in _p.CLEAR4_EXCEPTION_SCOPE:
            # p12 "Wave 4 cannot overlap wave 1." (extensions); p24 M01 "without penetrating the
            # region of wave 1": the p10 1/A exception does not extend to these templates.
            alternative = None
            reason += " No 1/A exception for this template (p12, p24; rulebook CLEAR4)."
        findings.append(Finding(gate, _p.GATE_CLASSES[gate], decision, observed, reason, template.pages, alternative))

    info: Dict[str, Any] = {}
    disputed_alternatives: List[str] = []

    # ---- template-specific source-conflict handling (B3) ----
    if template.id == "C14":
        _c14_drawing(g, findings, disputed_alternatives, info)
    if template.id == "C15":
        info["base"] = _c15_base(g)
    if template.family in ("RUNNING_FLAT",):
        info["c_territory"] = _territory(g)
    if template.family == "ZIGZAG" and g.has(2) and g.q(2) < 0:
        findings.append(Finding("OBS_B_BEYOND_ORIGIN", "E", Decision.NOT_APPLICABLE, {"qB": g.q(2)},
                                "Observation only: B passed the origin of A; the named rule set imposes no limit "
                                "here (compare expanded flat).", template.pages))

    if template.family in ("IMPULSE", "FAILURE") and g.has(5) and g.q(5) > g.q(3):
        findings.append(_fifth_excess(g, template))
    if template.family == "DIAGONAL" and "CONVERGE" in template.tests and g.role == "A":
        findings.append(Finding("OBS_DIAG1_ROLE_A_UNLISTED", "E", Decision.NOT_APPLICABLE, {"role": g.role},
                                "Observation only: converging geometry fits, but the source lists no diagonal "
                                "type 1 placement in A (p13); the type 2 reading (p14, waves 1 and A) is "
                                "evaluated separately.", template.pages))

    # ---- child proof at depth 1 ----
    children: List[Optional[ChildEvidence]] = []
    for leg in range(1, template.n_legs + 1):
        children.append(g.child(leg) if leg <= g.observed else None)
    for leg, child in enumerate(children, start=1):
        if child is not None and child.status == ChildStatus.FAIL:
            findings.append(Finding(f"CHILD_{template.labels[leg - 1]}", "H", Decision.FAIL,
                                    {"required": template.children[leg - 1], "kinds": list(child.kinds),
                                     "observed_legs": child.observed_legs},
                                    f"Wave {template.labels[leg - 1]} child is a known {list(child.kinds)} "
                                    f"where {template.children[leg - 1]} is required.", template.pages))
        elif child is not None and child.disputed:
            findings.append(Finding(f"CHILD_{template.labels[leg - 1]}", "H", Decision.DISPUTED,
                                    {"required": template.children[leg - 1], "disputed": list(child.disputed),
                                     "observed_legs": child.observed_legs},
                                    f"Wave {template.labels[leg - 1]} child is supported only by a disputed source "
                                    f"interpretation ({', '.join(child.disputed)}); never a verified count.",
                                    template.pages))

    hard_failures = [f for f in findings if f.decision == Decision.FAIL]
    for f in hard_failures:
        if f.alternative:
            disputed_alternatives.append(f"{f.rule_id}:{f.alternative}")
    rejected = bool(hard_failures)
    if rejected and disputed_alternatives:
        # Disputed alternatives survive only when every failure carries a known conflict.
        if not all(f.alternative for f in hard_failures):
            disputed_alternatives = []

    all_pass = all(f.decision in (Decision.PASS, Decision.NOT_APPLICABLE) for f in findings)
    boundaries = g.observed == template.n_legs
    children_ok = all(c is not None and c.status == ChildStatus.VERIFIED for c in children)
    complete = (not rejected) and boundaries and all_pass and children_ok
    if any(f.decision == Decision.DISPUTED for f in findings):
        certainty = Certainty.DISPUTED
    elif complete:
        certainty = Certainty.VERIFIED_TO_DEPTH
    else:
        certainty = Certainty.UNCERTAIN
    if template.id == "C15" and info.get("base") == "UNPROVEN" and certainty == Certainty.VERIFIED_TO_DEPTH:
        certainty = Certainty.UNCERTAIN
        complete = False

    return Evaluation(template, g, findings, children, rejected, complete, certainty, disputed_alternatives, info)


def _fifth_excess(g: Geometry, template: Template) -> Finding:
    """p14 'Fifth waves which travel only slightly beyond the top of wave 3 can also be classified
    as a kind of failure' (spec B9: track a near miss separately). Observation only."""
    excess = g.q(5) - g.q(3)
    l5 = g.L(5)
    tau = max(Fraction(NEAR_MISS_K_TICKS), NEAR_MISS_DELTA_R * l5)
    # integer form of excess <= max(k, dr*L5) with dr = 2/100
    near = excess <= NEAR_MISS_K_TICKS or 100 * excess <= 2 * l5
    return Finding("OBS_FIFTH_EXCESS", "E", Decision.NOT_APPLICABLE,
                   {"excess_ticks": excess, "L5": l5, "excess_over_L5": f"{excess}/{l5}",
                    "tolerance_ticks": str(tau), "near_miss_candidate": near},
                   "Observation only: wave 5 ends beyond wave 3"
                   + (" by no more than the engineering tolerance (possible 'slight excess' failure, p14)."
                      if near else "."), template.pages)


def _c14_drawing(g: Geometry, findings: List[Finding], alternatives: List[str], info: Dict[str, Any]) -> None:
    """Drawing check: D crossing B and widening lines; never inverts the text."""
    if not g.has(5):
        return
    d_beyond_b = g.q(4) < g.q(2)  # normalised space: holds for both orientations
    widening = g.L(5) > g.L(3) > g.L(1) and g.L(4) > g.L(2)
    info["drawing"] = {"d_beyond_b": d_beyond_b, "widening": widening}
    hold2 = next((f for f in findings if f.rule_id == "HOLD2"), None)
    others_ok = all(f.decision == Decision.PASS for f in findings if f.rule_id not in ("HOLD2", "TRI"))
    if hold2 is not None and hold2.decision == Decision.FAIL and d_beyond_b and widening and others_ok:
        index = findings.index(hold2)
        findings[index] = Finding(hold2.rule_id, hold2.evidence_class, hold2.decision, hold2.observed,
                                  hold2.reason + " Expanding drawing shows D past B (source conflict).",
                                  hold2.pages, "DISPUTED_DRAWING_MATCH")


def _c15_base(g: Geometry) -> str:
    if not g.has(5):
        return "UNPROVEN"
    l = [g.L(i) for i in range(1, 6)]
    if l[0] >= max(l[1:]) and l[4] <= min(l[:4]) and l[4] <= l[2]:
        return "CONTRACTING"
    if l[0] <= min(l[1:]) and l[4] >= max(l[:4]):
        return "EXPANDING"
    return "UNPROVEN"


def _territory(g: Geometry) -> Dict[str, Any]:
    if not g.has(3):
        return {}
    a_low, a_high = g.path(1)
    c_low, c_high = g.path(3)
    return {"c_path_intersects_A_range": min(a_high, c_high) - max(a_low, c_low) >= 0,
            "c_reaches_A_end": g.q(3) >= g.q(1),
            "b_child": None if g.child(2) is None else g.child(2).status.value}


def next_labels(template: Template, g: Geometry) -> List[str]:
    return list(template.labels[g.observed:])


def invalidations(template: Template, g: Geometry):
    return stage_invalidations(template, g)
