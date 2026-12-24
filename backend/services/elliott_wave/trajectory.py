"""
Price trajectory and scenario projection (spec H3, D3, D4).

A target price alone is not a trajectory. Each scenario carries the current
anchor, the next leg's target zones (from Fibonacci records whose anchors
are known) and channel boundaries projected against a bar-count horizon,
the remaining label sequence without prices, confirmation and invalidation
conditions, and transparent evidence. Branching is explicit: only the next
leg gets zones; later legs are labels only, because their anchors do not
exist yet. Scores are never probabilities.

Horizon (E, uncalibrated): the next leg's duration range is
[0.5 x shortest, 2.0 x longest] duration of comparable completed legs of the
same candidate (motive vs corrective), in closed bars after the last
boundary. Calendar time is estimated as bars x timeframe seconds and is
labelled approximate (sessions and closures are not modelled).
"""

from __future__ import annotations

import hashlib
from decimal import Decimal
from typing import Any, Dict, List, Optional, Sequence

from . import channeling
from .numeric import decimal_str, round_to_tick

HORIZON_POLICY = "H3-horizon-1.0.0-proposed (0.5x-2.0x comparable leg durations)"
STATUSES = ("DEVELOPING", "ACTIVE", "CONFIRMED", "INVALIDATED", "EXPIRED", "SUPERSEDED", "INSUFFICIENT_DATA")
MOTIVE = {"1", "3", "5", "A", "C", "W", "Y", "Z"}


def _bias(rec: Dict[str, Any], next_dir: Optional[int]) -> str:
    fam = rec["family"]
    if fam.startswith("TRIANGLE") or fam in ("FLAT", "COMBINATION"):
        return "NEUTRAL"
    if next_dir is None:
        return "NEUTRAL"
    return "BULLISH" if next_dir > 0 else "BEARISH"


def _confirmation(rec: Dict[str, Any], tick: float) -> List[Dict[str, Any]]:
    labels = rec["labels"]
    stage = rec["stage"]
    s = 1 if rec["direction_first_leg"] == "UP" else -1
    side = lambda d: "above" if d > 0 else "below"  # noqa: E731
    out = []
    fam = rec["family"]
    if fam in ("IMPULSE", "FAILURE") and stage == 2:
        out.append({"condition": "CLOSE_BEYOND_END_OF_WAVE_1", "level": labels[1]["price"], "side": side(s),
                    "basis": "close", "source": "D7 third-leg template (E)"})
    elif fam in ("IMPULSE",) and stage == 4:
        out.append({"condition": "CLOSE_BEYOND_END_OF_WAVE_3", "level": labels[3]["price"], "side": side(s),
                    "basis": "close", "source": "BEYOND5 (H)"})
    elif fam == "ZIGZAG" and stage == 2:
        out.append({"condition": "CLOSE_BEYOND_END_OF_A", "level": labels[1]["price"], "side": side(s),
                    "basis": "close", "source": "CBEYOND (H)"})
    out.append({"condition": "NEXT_PIVOT_CONFIRMED_WITH_STRUCTURE_VALID", "level": None, "side": None,
                "basis": "confirmed pivot", "source": "C5 lifecycle"})
    return out


def _warnings(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    labels = rec["labels"]
    stage = rec["stage"]
    s = 1 if rec["direction_first_leg"] == "UP" else -1
    if stage < 1 or stage >= rec["expected_legs"]:
        return []
    last = labels[stage]
    d = s * (-1) ** (stage - 1)  # direction of the last observed leg
    return [{"warning": "PRICE_BEYOND_LAST_BOUNDARY_EXTENDS_PREVIOUS_LEG", "level": last["price"],
             "side": "above" if d > 0 else "below",
             "meaning": f"The last labelled leg ({last['label']}) would be extending, not finished; "
                        "the count is revised, not necessarily invalidated."}]


def _horizon(rec: Dict[str, Any], next_label: Optional[str], last_index: int, timeframe_seconds: Optional[int],
             last_time: Optional[int]) -> Dict[str, Any]:
    labels = rec["labels"]
    durations = {}
    for a, b in zip(labels, labels[1:]):
        durations[b["label"]] = b["index"] - a["index"]
    if next_label is None:
        pool = list(durations.values())
    else:
        motive_next = next_label in MOTIVE
        pool = [d for lab, d in durations.items() if (lab in MOTIVE) == motive_next] or list(durations.values())
    if not pool:
        return {"bars_min": None, "bars_max": None, "policy": HORIZON_POLICY, "reason": "No completed leg to compare."}
    lo = max(1, int(0.5 * min(pool)))
    hi = max(lo, int(round(2.0 * max(pool))))
    out = {"from_index": last_index, "bars_min": lo, "bars_max": hi, "index_min": last_index + lo,
           "index_max": last_index + hi, "policy": HORIZON_POLICY, "time_basis": "TRADING_BAR_COUNT"}
    if timeframe_seconds and last_time is not None:
        out["approx_time_min"] = last_time + lo * timeframe_seconds
        out["approx_time_max"] = last_time + hi * timeframe_seconds
        out["approx_note"] = "Approximate: bars x timeframe; market closures not modelled."
    return out


def build_scenarios(ranked: Sequence[Dict[str, Any]], *, tick: float, timeframe_seconds: Optional[int],
                    current_index: int, current_time: Optional[int], symbol: str, timeframe: str,
                    max_scenarios: int = 3, created_as_of: Optional[int] = None,
                    bars_after: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    roles = ("PRIMARY", "ALTERNATE_1", "ALTERNATE_2")
    out = []
    for i, rec in enumerate(ranked[:max_scenarios]):
        role = roles[i] if i < len(roles) else "RETAINED"
        labels = rec["labels"]
        stage = rec["stage"]
        s = 1 if rec["direction_first_leg"] == "UP" else -1
        n = rec["expected_legs"]
        anchor = labels[-1]
        if stage < n:
            next_label = rec["next_labels"][0]
            next_dir = s * (-1) ** stage
            remaining = rec["next_labels"]
        else:
            next_label = None
            next_dir = -(s * (-1) ** (n - 1))  # reaction against the final leg
            remaining = []
        zones = []
        for f in rec["fibonacci"]:
            if f["state"] != "PENDING" or f["target_leg"] != next_label:
                continue
            zones.append({"evidence_id": f["evidence_id"], "row": f["row"], "class": f["class"], "ratio": f["ratio"],
                          "target_raw": f["target_raw"], "target_display": f["target_display"],
                          "low": f["zone"][0], "high": f["zone"][1], "tolerance": f["tolerance"],
                          "anchors": f["reference"] + [f["origin"]]})
        zones.sort(key=lambda z: (Decimal(z["target_raw"]) * next_dir, z["evidence_id"]))
        horizon = _horizon(rec, next_label, anchor["index"], timeframe_seconds, anchor["time"])
        channel_paths = []
        if horizon.get("bars_min") is not None:
            targets = {"3": "K1", "C": "K1", "4": "K2", "5": ("K3", "K4"), "D": "K5", "E": "K6"}.get(next_label or "", ())
            targets = (targets,) if isinstance(targets, str) else targets
            for ch in rec.get("_channels", []):
                if ch["construction"] not in targets:
                    continue
                points = []
                for idx in sorted({horizon["index_min"], (horizon["index_min"] + horizon["index_max"]) // 2,
                                   horizon["index_max"]}):
                    proj = channeling.project_at(ch, idx, tick)
                    points.append({"index": idx, **{k: v for k, v in proj.items() if v is not None}})
                channel_paths.append({"channel_id": ch["channel_id"], "construction": ch["construction"],
                                      "pages": ch["pages"], "time_basis": "TRADING_BAR_INDEX", "points": points})
        status = "DEVELOPING"
        if rec["lifecycle"] == "INVALIDATED":
            status = "INVALIDATED"
        elif horizon.get("index_max") is not None and current_index > horizon["index_max"]:
            status = "EXPIRED"
        confirmation = _confirmation(rec, tick)
        if status == "DEVELOPING" and bars_after is not None:
            closes = bars_after.get("closes", [])
            for cond in confirmation:
                if cond["level"] is None:
                    continue
                lvl = cond["level"]
                if any((c > lvl) if cond["side"] == "above" else (c < lvl) for c in closes):
                    status = "ACTIVE"
                    cond["met"] = True
        scenario_id = hashlib.sha256(f"scenario|{rec['id']}".encode()).hexdigest()[:20]
        body = {
            "scenario_id": scenario_id, "count_id": rec["id"], "profile": rec["profile"], "scale": rec["scale"],
            "template": rec["template"], "name": rec["name"], "symbol": symbol, "timeframe": timeframe,
            "role": role, "bias": _bias(rec, next_dir), "next_leg_direction": "UP" if next_dir > 0 else "DOWN",
            "lifecycle": rec["lifecycle"], "certainty": rec["certainty"], "status": status,
            "created_as_of": created_as_of, "current_index": current_index, "current_time": current_time,
            "anchor": {"label": anchor["label"], "pivot_id": anchor["pivot_id"], "price": anchor["price"],
                       "index": anchor["index"], "time": anchor["time"]},
            "projected_sequence": remaining, "next_label": next_label,
            "path": [{"step": 1, "label": next_label, "zones": zones, "horizon": horizon,
                      "kind": "TARGET_ZONES" if zones else "DIRECTION_ONLY"}] if next_label else [],
            "post_completion": None if next_label else {
                "expectation": "Reaction against the completed structure; no source ratio applies without a "
                               "larger-degree context.", "direction": "UP" if next_dir > 0 else "DOWN",
                "horizon": horizon},
            "channels": channel_paths,
            "confirmation": confirmation,
            "invalidation": rec.get("invalidations", []),
            "partial_warnings": _warnings(rec),
            "earliest_knowable": "next completed bar close after the condition",
            "evidence": {"rank": rec.get("rank"), "fibonacci_rows": sorted({z["row"] for z in zones}),
                         "pages": rec["pages"]},
            "assumptions": ["Zones only for the next leg; later legs depend on unknown anchors.",
                            "Scores are evidence diagnostics, not probabilities.",
                            HORIZON_POLICY],
            "price_context": {"tick_size": tick, "basis": "broker OHLC (bid)", "tolerance_policy": "D3 tau=max(2h,0.02L)"},
        }
        body["revision_digest"] = hashlib.sha256(repr(sorted(
            (k, repr(v)) for k, v in body.items() if k not in ("current_index", "current_time"))).encode()).hexdigest()[:20]
        out.append(body)
    return out


def evaluate_outcome(scenario: Dict[str, Any], later_bars: Sequence[Dict[str, float]]) -> Dict[str, Any]:
    """
    Score a forecast only once its horizon has matured (or it was invalidated).
    ``later_bars``: completed bars after the anchor, dicts with index/high/low/close.
    """
    if not scenario.get("path"):
        return {"state": "NOT_SCORABLE", "reason": "No projected leg."}
    step = scenario["path"][0]
    horizon = step["horizon"]
    if horizon.get("index_max") is None:
        return {"state": "NOT_SCORABLE", "reason": "No horizon."}
    last_seen = max((b["index"] for b in later_bars), default=scenario["anchor"]["index"])
    invalid_hit = None
    for inv in scenario.get("invalidation", []):
        if inv.get("level") is None:
            continue
        for b in later_bars:
            if b["index"] > horizon["index_max"]:
                break
            price = b["low"] if inv["side"] == "below" else b["high"]
            beyond = (price < inv["level"]) if inv["side"] == "below" else (price > inv["level"])
            if inv["comparator"] == "inclusive":
                beyond = beyond or price == inv["level"]
            if beyond:
                invalid_hit = {"rule_id": inv["rule_id"], "bar_index": b["index"]}
                break
        if invalid_hit:
            break
    if last_seen < horizon["index_max"] and not invalid_hit:
        return {"state": "PENDING_HORIZON", "reason": "Horizon not yet matured; never scored early."}
    touch = close_in = False
    first_touch = None
    window = [b for b in later_bars if horizon["index_min"] <= b["index"] <= horizon["index_max"]]
    for z in step["zones"]:
        lo, hi = float(z["low"]), float(z["high"])
        for b in window:
            if b["low"] <= hi and b["high"] >= lo:
                touch = True
                first_touch = first_touch or {"evidence_id": z["evidence_id"], "bar_index": b["index"]}
            if lo <= b["close"] <= hi:
                close_in = True
    return {"state": "MATURED", "target_touch": touch, "target_close": close_in, "first_touch": first_touch,
            "invalidated": invalid_hit is not None, "invalidation": invalid_hit,
            "bars_in_window": len(window),
            "note": "Touch, close and invalidation are separate events; wave completion is judged from later counts."}
