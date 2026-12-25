"""
Timeframes and degree alignment (spec C6, H2).

At decision time T only snapshots with knowledge_time <= T and source end
<= T are eligible. A higher-frame pivot is an interval covering its whole
candle; a lower-frame structure links to the higher leg whose permissible
occurrence window contains it. Child net movement is compared with that
specific leg, so a falling wave 2 agrees with a rising parent.

A missing or stale frame is NOT_AVAILABLE / UNKNOWN, never bullish,
bearish or neutral evidence. No forced agreement.
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

TIMEFRAMES: Dict[str, int] = {
    "MN1": 2_592_000,  # nominal; MN1 boundaries follow actual broker opens, never synthetic 30-day bars
    "W1": 604_800, "D1": 86_400, "H4": 14_400, "H1": 3_600, "M30": 1_800, "M15": 900, "M5": 300, "M1": 60,
}
ORDER = ("MN1", "W1", "D1", "H4", "H1", "M30", "M15", "M5", "M1")  # slow to fast
LINK_VALUE = {"ALIGNED": 1.0, "PARTIAL": 0.5, "CONFLICT": 0.0}


def higher_frames(timeframe: str) -> List[str]:
    return list(ORDER[:ORDER.index(timeframe)])


def select_asof(snapshots: Sequence[Dict[str, Any]], decision_time: int) -> Optional[Dict[str, Any]]:
    """Latest snapshot known at T whose source data ends by T. Never a future snapshot."""
    eligible = [s for s in snapshots
                if s.get("knowledge_time") is not None and s["knowledge_time"] <= decision_time
                and s.get("source_end") is not None and s["source_end"] <= decision_time]
    if not eligible:
        return None
    return max(eligible, key=lambda s: (s["knowledge_time"], s.get("snapshot_id", "")))


def _leg_windows(candidate: Dict[str, Any], tf_seconds: int, watermark_time: Optional[int]) -> List[Dict[str, Any]]:
    labels = candidate["labels"]
    s = 1 if candidate["direction_first_leg"] == "UP" else -1
    out = []
    for i in range(1, len(labels)):
        a, b = labels[i - 1], labels[i]
        out.append({"label": b["label"], "start": a["time"], "end": b["time"] + tf_seconds,
                    "direction": s * (-1) ** (i - 1), "developing": False})
    if candidate["stage"] < candidate["expected_legs"] and watermark_time is not None:
        i = len(labels)
        out.append({"label": candidate["next_labels"][0], "start": labels[-1]["time"], "end": watermark_time,
                    "direction": s * (-1) ** (i - 1), "developing": True})
    return out


def link(higher: Optional[Dict[str, Any]], lower: Optional[Dict[str, Any]], higher_tf: str,
         profile: str) -> Dict[str, Any]:
    if higher is None:
        return {"state": "NOT_AVAILABLE", "higher_timeframe": higher_tf, "reason": "No eligible higher snapshot."}
    hp = (higher.get("profiles", {}).get(profile) or {}).get("primary")
    lp = (lower.get("profiles", {}).get(profile) or {}).get("primary") if lower else None
    if hp is None or lp is None:
        return {"state": "UNKNOWN", "higher_timeframe": higher_tf,
                "reason": "No primary count on one side; absence is not evidence."}
    tf_sec = TIMEFRAMES[higher_tf]
    start, end = lp["labels"][0]["time"], lp["labels"][-1]["time"]
    if start is None or end is None:
        return {"state": "UNKNOWN", "higher_timeframe": higher_tf, "reason": "Missing times."}
    lower_dir = 1 if lp["labels"][-1]["price"] > lp["labels"][0]["price"] else -1
    containing = [w for w in _leg_windows(hp, tf_sec, higher.get("source_end"))
                  if w["start"] <= start and end <= w["end"]]
    # Most specific leg first (latest start). Inside the starting pivot's candle the order of
    # extremes is ambiguous: accept only if the child's first extreme matches that pivot within a tick.
    containing.sort(key=lambda w: -w["start"])
    tick = (higher.get("instrument") or {}).get("tick_size") or 0.0
    for w in containing[:1]:
        start_label = next((l for l in hp["labels"] if l["time"] == w["start"]), None)
        in_candle = start < w["start"] + tf_sec
        if in_candle and start_label is not None and abs(lp["labels"][0]["price"] - start_label["price"]) > tick + 1e-12:
            return {"state": "UNKNOWN", "higher_timeframe": higher_tf, "higher_count_id": hp["id"],
                    "lower_count_id": lp["id"], "reason": "Child starts inside the parent pivot's candle without a "
                    "matching extreme; finer ordered evidence required."}
        if True:
            agree = lower_dir == w["direction"]
            if not agree:
                state = "CONFLICT"
            elif w["developing"] or lp["stage"] < lp["expected_legs"]:
                state = "PARTIAL"
            else:
                state = "ALIGNED"
            return {"state": state, "higher_timeframe": higher_tf, "higher_count_id": hp["id"],
                    "lower_count_id": lp["id"], "higher_leg": w["label"],
                    "higher_leg_direction": "UP" if w["direction"] > 0 else "DOWN",
                    "lower_net_direction": "UP" if lower_dir > 0 else "DOWN",
                    "reason": "Lower structure lies inside the higher leg's occurrence window."}
    return {"state": "UNKNOWN", "higher_timeframe": higher_tf, "higher_count_id": hp["id"],
            "lower_count_id": lp["id"], "reason": "Lower structure is not contained in one higher leg."}


def alignment_value(links: Sequence[Dict[str, Any]]) -> Optional[float]:
    values = [LINK_VALUE[l["state"]] for l in links if l["state"] in LINK_VALUE]
    return (sum(values) / len(values)) if values else None


def matrix(snapshots_by_tf: Mapping[str, Optional[Dict[str, Any]]], profile: str, now: Optional[int]) -> List[Dict[str, Any]]:
    """Per-timeframe row for the Multi-Timeframe Matrix (profiles never collapsed)."""
    rows = []
    for tf in ORDER:
        snap = snapshots_by_tf.get(tf)
        if snap is None:
            rows.append({"timeframe": tf, "state": "NOT_AVAILABLE", "reason": "No snapshot for this frame."})
            continue
        prof = snap.get("profiles", {}).get(profile) or {}
        primary = prof.get("primary")
        last_bar = snap.get("source_end")
        stale = None
        freshness = "NOT_CHECKED"
        if snap.get("time_basis") != "UTC":
            # Spec E3: broker-server bar times have an unknown UTC offset; comparing them with
            # the host UTC clock would be biased, so staleness is not judged (UNKNOWN).
            freshness = "UNKNOWN_OFFSET"
        elif now is not None and last_bar is not None:
            stale = (now - last_bar) > 3 * TIMEFRAMES[tf]
            freshness = "STALE" if stale else "FRESH"
        rows.append({
            "timeframe": tf, "state": prof.get("status", "UNKNOWN"), "snapshot_id": snap.get("snapshot_id"),
            "count": None if primary is None else primary["template"], "name": None if primary is None else primary["name"],
            "scale": None if primary is None else primary["scale"],
            "direction": None if primary is None else primary["direction_first_leg"],
            "stage": None if primary is None else f"{primary['stage']}/{primary['expected_legs']}",
            "alternates": len(prof.get("alternates", [])), "last_completed_bar": last_bar,
            "knowledge_time": snap.get("knowledge_time"), "stale": stale, "freshness": freshness, "coverage": snap.get("quality", {}).get("coverage"),
            "links": prof.get("alignment_links", []),
        })
    return rows
