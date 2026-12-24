"""
Research setup qualification and sizing (spec D7, D8). ANALYSIS_ONLY.

Nothing here places, checks or modifies an order. Outcomes are research
decisions: WATCH, REJECT, EXPIRED, CANCELLED or SIMULATED_QUALIFIED. Sizing
is a hypothetical calculation against a configured test budget; no default
money risk exists, so sizing is disabled unless a budget and verified
contract values are supplied.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from typing import Any, Dict, List, Optional, Sequence

TEMPLATE_VERSION = "D7-third-leg-1.0.0-proposed"
OUTCOMES = ("WATCH", "REJECT", "EXPIRED", "CANCELLED", "SIMULATED_QUALIFIED")


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


# ---------------------------------------------------------------- one-lot risk (D7)

@dataclass(frozen=True)
class ContractModel:
    tick_size: Decimal
    value_per_tick_loss: Optional[Decimal]      # verified account-currency value per tick per lot
    value_per_tick_profit: Optional[Decimal]
    volume_min: Optional[Decimal] = None
    volume_max: Optional[Decimal] = None
    volume_step: Optional[Decimal] = None
    linear: bool = True
    verified: bool = False
    stops_level_points: Optional[int] = None
    point: Optional[Decimal] = None


@dataclass(frozen=True)
class CostModel:
    fees_loss: Decimal = Decimal(0)        # remaining round-trip cost per lot on the loss path
    fees_gain: Decimal = Decimal(0)
    fee_minimum: Decimal = Decimal(0)      # per position, applied at candidate size
    known: bool = True


def one_lot_risk(direction: int, entry, stop_fill, target_fill, contract: ContractModel,
                 costs: CostModel) -> Dict[str, Any]:
    if direction not in (1, -1):
        raise ValueError("direction must be +1 or -1")
    h = _d(contract.tick_size)
    if h <= 0:
        return {"valid": False, "reason": "Nonpositive tick size."}
    if not contract.linear:
        return {"valid": False, "reason": "Unsupported nonlinear contract model."}
    if contract.value_per_tick_loss is None or contract.value_per_tick_profit is None or not contract.verified:
        return {"valid": False, "reason": "Contract tick value not verified."}
    if not costs.known:
        return {"valid": False, "reason": "Required costs unknown; profitability incomplete."}
    e, s, t = _d(entry), _d(stop_fill), _d(target_fill)
    n_loss = direction * (e - s) / h
    n_gain = direction * (t - e) / h
    if n_loss <= 0 or n_gain <= 0:
        return {"valid": False, "reason": "Stop and target must lie on opposite sides of entry in sign s.",
                "n_loss": str(n_loss), "n_gain": str(n_gain)}
    loss = n_loss * _d(contract.value_per_tick_loss) + _d(costs.fees_loss)
    gain = n_gain * _d(contract.value_per_tick_profit) - _d(costs.fees_gain)
    if loss <= 0:
        return {"valid": False, "reason": "Invalid loss."}
    if gain <= 0:
        return {"valid": False, "reason": "Nonpositive net gain after costs."}
    return {"valid": True, "n_loss": n_loss, "n_gain": n_gain, "loss": loss, "gain": gain,
            "reward_risk": gain / loss}


# ---------------------------------------------------------------- sizing (D8)

def size_position(risk: Dict[str, Any], contract: ContractModel, costs: CostModel, budget_cash,
                  remaining_exposure_lots=None, min_reward_risk=None) -> Dict[str, Any]:
    if not risk.get("valid"):
        return {"accepted": False, "reason": f"Risk invalid: {risk.get('reason')}"}
    if budget_cash is None:
        return {"accepted": False, "reason": "Sizing disabled: no configured hypothetical loss budget."}
    vmin, vmax, step = contract.volume_min, contract.volume_max, contract.volume_step
    if vmin is None or vmax is None or step is None:
        return {"accepted": False, "reason": "Sizing disabled: volume grid not verified."}
    vmin, vmax, step = _d(vmin), _d(vmax), _d(step)
    if step <= 0:
        return {"accepted": False, "reason": "Nonpositive volume step."}
    budget = _d(budget_cash)
    caps = [budget / risk["loss"], vmax]
    if remaining_exposure_lots is not None:
        caps.append(_d(remaining_exposure_lots))
    raw = min(caps)
    if raw < vmin:
        return {"accepted": False, "reason": f"Raw size {raw:.6f} below volume_min {vmin}; never rounded up."}
    lots = vmin + ((raw - vmin) / step).to_integral_value(rounding=ROUND_FLOOR) * step

    def cash_risk(l: Decimal) -> Decimal:
        variable = risk["n_loss"] * _d(contract.value_per_tick_loss) * l
        fees = max(_d(costs.fees_loss) * l, _d(costs.fee_minimum))
        return variable + fees

    while lots >= vmin and cash_risk(lots) > budget:
        lots -= step
    if lots < vmin:
        return {"accepted": False, "reason": "No grid size satisfies the risk cap after costs."}
    rr = risk["reward_risk"]
    if min_reward_risk is not None and rr < _d(min_reward_risk):
        return {"accepted": False, "lots": lots, "risk_cash": cash_risk(lots),
                "reason": f"Net reward/risk {rr:.4f} below configured floor {min_reward_risk}."}
    return {"accepted": True, "lots": lots, "risk_cash": cash_risk(lots), "reward_risk": rr}


def round_outward(price, direction: int, tick) -> Decimal:
    """Stops are rounded away from entry (outward) to the tick grid."""
    p, h = _d(price), _d(tick)
    q = p / h
    q = q.to_integral_value(rounding=ROUND_FLOOR if direction > 0 else ROUND_CEILING)
    return q * h


# ---------------------------------------------------------------- third-leg template (D7)

@dataclass
class SetupPolicy:
    buffer_ticks: int = 1
    expiry_bars: int = 10
    require_higher_context: bool = True
    require_lower_turn: bool = True
    min_reward_risk: Optional[Decimal] = None
    budget_cash: Optional[Decimal] = None
    max_spread_points: Optional[int] = None
    version: str = TEMPLATE_VERSION


@dataclass
class SetupContext:
    """Facts known at the decision bar; every field is as-of."""
    stream_clean: bool
    profile_verified: bool
    higher_context: Optional[str]          # ALIGNED/PARTIAL/CONFLICT/UNKNOWN/NOT_AVAILABLE
    opposing_dominant_higher: bool = False
    lower_turn_confirmed: Optional[bool] = None
    spread_points: Optional[int] = None
    market_open: Optional[bool] = None


def evaluate_third_leg(candidate: Dict[str, Any], closes_after_knowledge: Sequence[Dict[str, Any]],
                       ctx: SetupContext, policy: SetupPolicy, tick: float,
                       contract: Optional[ContractModel] = None, costs: Optional[CostModel] = None,
                       snapshot_id: Optional[str] = None) -> Dict[str, Any]:
    """
    ``closes_after_knowledge``: completed bars (dict index/time/close/high/low) strictly after the
    prefix's knowledge index, in order. A crossing before knowledge cannot trigger later.
    """
    rejected: List[Dict[str, str]] = []
    labels = candidate.get("labels", [])
    fam = candidate.get("family")
    branch = {"IMPULSE": "1-2", "FAILURE": "1-2", "DIAGONAL": "1-2", "ZIGZAG": "A-B"}.get(fam)
    base = {"template_version": policy.version, "count_id": candidate.get("id"), "snapshot_id": snapshot_id,
            "profile": candidate.get("profile"), "template": candidate.get("template"), "branch": branch,
            "stage": candidate.get("stage"), "mode": "ANALYSIS_ONLY", "rejected_tests": rejected}

    def out(outcome: str, reason: str, **extra) -> Dict[str, Any]:
        d = dict(base, outcome=outcome, reason=reason, **extra)
        key = f"{policy.version}|{candidate.get('id')}|{extra.get('trigger', {}).get('index') if extra.get('trigger') else ''}"
        d["dedupe_key"] = hashlib.sha256(key.encode()).hexdigest()[:20]
        return d

    if branch is None or candidate.get("stage") != 2 or len(labels) != 3:
        rejected.append({"test": "PREFIX", "reason": "Requires a confirmed 0-1-2 or 0-A-B prefix."})
        return out("REJECT", "Not a confirmed two-leg prefix.")
    s = 1 if candidate["direction_first_leg"] == "UP" else -1
    p0, p1, p2 = (_d(l["price"]) for l in labels)
    h = _d(tick)
    b = max(h, policy.buffer_ticks * h)
    base.update({"direction": "LONG" if s > 0 else "SHORT",
                 "structural_invalidation": [i for i in candidate.get("invalidations", [])],
                 "setup_invalidation": {"level": float(p2), "side": "below" if s > 0 else "above",
                                        "note": "P2 setup stop is distinct from the wave-2 structural origin test."}})
    # Gates.
    if candidate.get("lifecycle") == "INVALIDATED":
        return out("CANCELLED", "Prefix invalidated.")
    if not ctx.stream_clean:
        rejected.append({"test": "STREAM_CLEAN", "reason": "Data quality gate failed."})
    if not ctx.profile_verified:
        rejected.append({"test": "PROFILE_VERIFIED", "reason": "Profile manifest not verified."})
    if any(f["decision"] == "DISPUTED" for f in candidate.get("findings", [])):
        rejected.append({"test": "NO_DISPUTE", "reason": "A required predicate is disputed."})
    if any(c and c["status"] != "VERIFIED" for c in candidate.get("children", [])[:2]):
        rejected.append({"test": "CHILDREN_VERIFIED", "reason": "First two legs lack verified child structure."})
    if not candidate.get("invalidations"):
        rejected.append({"test": "INVALIDATION_RECORDED", "reason": "No recorded invalidation."})
    watch_reasons = []
    if policy.require_higher_context:
        if ctx.higher_context in (None, "NOT_AVAILABLE", "UNKNOWN"):
            watch_reasons.append("Higher context not available.")
        elif ctx.opposing_dominant_higher or ctx.higher_context == "CONFLICT":
            rejected.append({"test": "HIGHER_CONTEXT", "reason": "Higher frame opposes."})
    if policy.require_lower_turn and ctx.lower_turn_confirmed is not True:
        watch_reasons.append("No aligned confirmed lower turn after 2/B.")
    fibs = [f for f in candidate.get("fibonacci", []) if f["state"] == "PENDING" and f["target_leg"] in ("3", "C")
            and _d(f["target_raw"]) * s > p2 * s]
    k1 = [c for c in candidate.get("channels", []) if c["construction"] == "K1"]
    if not fibs:
        rejected.append({"test": "FIB_TARGET", "reason": "No eligible forward Fibonacci target."})
    if not k1:
        rejected.append({"test": "K1_GEOMETRY", "reason": "No valid K1 channel."})
    if rejected:
        return out("REJECT", "; ".join(r["reason"] for r in rejected))
    # Trigger: fresh close crossing beyond P1 by buffer, compared with prior close.
    level = p1 + s * b
    prior = None
    trigger = None
    for n, bar in enumerate(closes_after_knowledge):
        c = _d(bar["close"])
        extreme = _d(bar["low"] if s > 0 else bar["high"])
        if (extreme - p2) * s < 0:
            return out("CANCELLED", "Price breached P2 against the setup direction before trigger.",
                       cancel={"index": bar["index"]})
        if n >= policy.expiry_bars:
            return out("EXPIRED", f"No crossing within {policy.expiry_bars} final bars.")
        if prior is not None and (prior - level) * s <= 0 < (c - level) * s:
            trigger = {"index": bar["index"], "time": bar.get("time"), "close": float(c), "level": float(level)}
            break
        if prior is None and (c - level) * s > 0:
            # Already beyond at first knowable close: not a fresh crossing.
            prior = c
            continue
        prior = c
    if trigger is None:
        if watch_reasons:
            return out("WATCH", "; ".join(watch_reasons))
        return out("WATCH", "Awaiting a fresh buffered close beyond P1.", trigger_level=float(level))
    if watch_reasons:
        return out("WATCH", "; ".join(watch_reasons), trigger=trigger)
    if policy.max_spread_points is not None and ctx.spread_points is not None and ctx.spread_points > policy.max_spread_points:
        return out("REJECT", "Spread above configured limit at decision.", trigger=trigger)
    if ctx.market_open is False:
        return out("REJECT", "Market not available at decision.", trigger=trigger)
    entry = _d(trigger["close"])  # projected; the simulation fills on the next eligible quote
    stop = round_outward(p2 - s * b, s, h)
    candidates = sorted(fibs, key=lambda f: abs(_d(f["target_raw"]) - entry))
    target = next((f for f in candidates if (_d(f["target_raw"]) - entry) * s > 0), None)
    if target is None:
        return out("REJECT", "No still-favourable target beyond projected entry.", trigger=trigger)
    plan = {"entry_method": "NEXT_ELIGIBLE_QUOTE_AFTER_DECISION", "projected_entry": float(entry),
            "stop": float(stop), "target": float(_d(target["target_raw"])), "target_evidence": target["evidence_id"],
            "anchors": [l["pivot_id"] for l in labels], "frozen": True, "filled": False}
    sizing = None
    if contract is not None and costs is not None:
        risk = one_lot_risk(s, entry, stop, _d(target["target_raw"]), contract, costs)
        sizing = size_position(risk, contract, costs, policy.budget_cash, min_reward_risk=policy.min_reward_risk)
        sizing = {k: (str(v) if isinstance(v, Decimal) else v) for k, v in sizing.items()}
        if not sizing.get("accepted"):
            return out("REJECT", sizing["reason"], trigger=trigger, plan=plan, sizing=sizing)
    return out("SIMULATED_QUALIFIED", "All gates passed; research simulation only.", trigger=trigger, plan=plan,
               sizing=sizing, assumptions=["Projected entry; fills recomputed after gaps, spread and costs.",
                                           "No order is placed or checked."])
