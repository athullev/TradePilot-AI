"""
Explanation layer (spec C5).

The authoritative text is deterministic and built only from snapshot facts.
An optional model commentary (none is configured in this build) would have
to pass ``validate_commentary``: every number, rule ID and status must
appear in the snapshot, and probability language or instructions are
rejected. On any mismatch the deterministic text is used.
"""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

_BANNED = re.compile(r"\b(probabilit\w*|likely to|guarantee\w*|will (?:rise|fall|reach)|buy now|sell now|"
                     r"place (?:an )?order|enter (?:a )?trade)\b", re.IGNORECASE)
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")


def deterministic_summary(profile_result: Dict[str, Any], symbol: str, timeframe: str) -> str:
    status = profile_result.get("status")
    primary = profile_result.get("primary")
    if primary is None:
        return f"{symbol} {timeframe} ({profile_result.get('profile')}): {status}. {profile_result.get('status_reason', '')}"
    lab = " ".join(f"{l['label']}={l['price']:g}" for l in primary["labels"])
    parts = [
        f"{symbol} {timeframe} ({primary['profile']}): status {status}.",
        f"Primary: {primary['template']} {primary['name']} at scale {primary['scale']}, "
        f"stage {primary['stage']}/{primary['expected_legs']} ({primary['lifecycle']}, {primary['certainty']}).",
        f"Boundaries: {lab}.",
    ]
    rank = primary.get("rank") or {}
    if rank.get("score") is not None:
        parts.append(f"Evidence score {rank['score']:.1f} (coverage {rank['coverage']:.2f}); a diagnostic, not a probability.")
    inv = [i for i in primary.get("invalidations", []) if i.get("level") is not None]
    if inv:
        parts.append("Invalidation: " + "; ".join(f"{i['rule_id']} {i['side']} {i['level']:g}" for i in inv) + ".")
    pend = [f["rule_id"] for f in primary.get("findings", []) if f["decision"] == "PENDING"]
    if pend:
        parts.append("Pending rules: " + ", ".join(pend) + ".")
    alts = profile_result.get("alternates", [])
    if alts:
        parts.append("Alternates: " + "; ".join(f"{a['template']} {a['name']} ({a['scale']})" for a in alts) + ".")
    parts.append("Analysis only; no order is implied.")
    return " ".join(parts)


def validate_commentary(text: str, snapshot: Dict[str, Any]) -> Dict[str, Any]:
    problems = []
    if _BANNED.search(text):
        problems.append("Probability, promise or instruction language.")
    blob = json.dumps(snapshot, default=str)
    for number in _NUMBER.findall(text):
        if number not in blob:
            problems.append(f"Number {number} is not in the snapshot.")
    for rule in re.findall(r"\b[A-Z][A-Z0-9]{2,}\b", text):
        if rule not in blob:
            problems.append(f"Token {rule} is not in the snapshot.")
    return {"accepted": not problems, "problems": problems}


def choose_text(model_text: Optional[str], snapshot: Dict[str, Any], deterministic: str) -> Dict[str, Any]:
    if not model_text:
        return {"text": deterministic, "source": "deterministic"}
    check = validate_commentary(model_text, snapshot)
    if not check["accepted"]:
        return {"text": deterministic, "source": "deterministic", "rejected_model_text": check["problems"]}
    return {"text": model_text, "source": "model_validated", "deterministic": deterministic}
