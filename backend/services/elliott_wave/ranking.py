"""
Transparent evidence ranking (spec D6).

Mandatory compliance is a gate: a rejected candidate gets findings and no
score. Scores are sortable diagnostics on 0-100, never probabilities.

coverage = sum(w*k)/sum(w*a); observed = 100*sum(w*k*x)/sum(w*k);
ranking score = observed*coverage. Missing applicable data earns nothing;
no denominator means no score.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

WEIGHTS = {
    "completeness": 20, "fibonacci": 15, "channel": 10, "swing_quality": 10,
    "alignment": 15, "price_structure": 10, "maturity": 10, "quality": 10,
}
DOMINANCE = {"min_coverage": 0.80, "min_score": 75.0, "min_margin": 10.0}
POLICY_VERSION = "D6-1.0.0-proposed"


def score(features: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """
    ``features[name] = {"applicable": bool, "value": float|None}``; value in
    [0,1] when measured. Unknown families are rejected.
    """
    unknown = set(features) - set(WEIGHTS)
    if unknown:
        raise KeyError(f"Unknown evidence families: {sorted(unknown)}")
    applicable_w = measured_w = earned = 0.0
    components = {}
    for name, w in WEIGHTS.items():
        f = features.get(name, {"applicable": False, "value": None})
        a = bool(f.get("applicable"))
        x = f.get("value")
        k = a and x is not None
        if x is not None and not 0.0 <= x <= 1.0:
            raise ValueError(f"{name} feature {x} outside [0, 1].")
        if a:
            applicable_w += w
        if k:
            measured_w += w
            earned += w * x
        components[name] = {"weight": w, "applicable": a, "measured": k,
                            "value": None if x is None else round(x, 6),
                            "points": round(w * x, 6) if k else 0.0}
    if applicable_w == 0 or measured_w == 0:
        return {"score": None, "coverage": None, "observed": None, "components": components,
                "reason": "No applicable measured evidence: no denominator, no score.", "policy": POLICY_VERSION}
    coverage = measured_w / applicable_w
    observed = 100.0 * earned / measured_w
    return {"score": observed * coverage, "coverage": coverage, "observed": observed,
            "components": components, "reason": "", "policy": POLICY_VERSION}


def verified_constraints(candidate: Dict[str, Any]) -> float:
    """
    C4 ordering input: (mandatory gates PASS + required children VERIFIED) /
    (named gates + expected children). Pending operands earn nothing.
    """
    gates = [f for f in candidate.get("findings", []) if not f["rule_id"].startswith(("CHILD_", "OBS_"))]
    passed = sum(1 for f in gates if f["decision"] == "PASS")
    verified = sum(1 for c in candidate.get("children", []) if c and c["status"] == "VERIFIED")
    total = len(gates) + candidate.get("expected_legs", 0)
    return (passed + verified) / total if total else 0.0


def order(candidates: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Display order (E convention, documented): verified constraints first (C4),
    then descending unrounded D6 score, coverage, confirmed boundaries and
    stable ID (D6 tie keys).
    """
    def key(c):
        r = c["rank"]
        return (-round(verified_constraints(c), 9), -(r["score"] or 0.0), -(r["coverage"] or 0.0),
                -c.get("confirmed_boundaries", 0), c["id"])
    return sorted(candidates, key=key)


def dominance(ordered: Sequence[Dict[str, Any]], search_complete: bool) -> Dict[str, Any]:
    if not ordered:
        return {"dominant": False, "reason": "No ranked candidate."}
    top = ordered[0]["rank"]
    if top["score"] is None:
        return {"dominant": False, "reason": "Top candidate has no score."}
    reasons = []
    if not search_complete:
        reasons.append("search incomplete")
    if top["coverage"] < DOMINANCE["min_coverage"]:
        reasons.append(f"coverage {top['coverage']:.2f} < {DOMINANCE['min_coverage']}")
    if top["score"] < DOMINANCE["min_score"]:
        reasons.append(f"score {top['score']:.1f} < {DOMINANCE['min_score']}")
    if len(ordered) > 1 and ordered[1]["rank"]["score"] is not None:
        margin = top["score"] - ordered[1]["rank"]["score"]
        if margin < DOMINANCE["min_margin"]:
            reasons.append(f"margin {margin:.1f} < {DOMINANCE['min_margin']}")
    return {"dominant": not reasons, "reason": "; ".join(reasons) or "Trial dominance rule met (display only).",
            "rule": DOMINANCE}
