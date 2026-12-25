"""
Per-instrument session-gap profiling for crypto streams.

Built on the existing crypto session evidence rules (``services.elliott_wave.session_gaps``): a slot
(weekday, bar-of-day) is a SCHEDULED_BREAK only if it was empty in every one of at least ``MIN_WEEKS``
observed weeks, TRADED if bars were present in at least half of them, otherwise UNVERIFIED. Nothing
is assumed about crypto trading hours: every instrument gets its own profile from its own bars.

Each instrument's profile comes from its ``profile_timeframe`` stream (H1 by default, about six weeks
of history). That one profile judges the missing bars of every timeframe of the same instrument:

* a missing bar shorter than a profile slot is judged by the slot that contains it;
* a missing bar longer than a slot (H4, D1) is a break only if every slot it covers is a break, and
  missing if any covered slot normally trades.

When the profile timeframe has too few weeks, a stream falls back to its own profile (D1 history
usually spans many weeks). Without either, gaps are UNVERIFIED: never closures, never failures.
No declared broker schedule exists yet (the MetaTrader5 Python API does not expose sessions);
``SessionSchedule`` can be supplied when one is verified.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from services.elliott_wave.session_gaps import (MIN_WEEKS, MISSING_BARS, SCHEDULED_BREAK, UNVERIFIED,
                                                SessionProfile, SessionSchedule, observed_profile, slot_of)


def weeks_observed(profile: Optional[SessionProfile]) -> int:
    if profile is None:
        return 0
    return max((exp for _, exp in profile.occupancy.values()), default=0)


def usable(profile: Optional[SessionProfile]) -> bool:
    return weeks_observed(profile) >= MIN_WEEKS


def choose_profile(instrument_profile: Optional[SessionProfile], times: Sequence[int],
                   seconds: int) -> Optional[SessionProfile]:
    if usable(instrument_profile):
        return instrument_profile
    own = observed_profile(times, seconds) if len(times) > 1 else None
    return own if usable(own) else None


def judge_interval(profile: Optional[SessionProfile], start: int, seconds: int,
                   schedule: Optional[SessionSchedule] = None) -> str:
    """'BREAK', 'TRADED' or 'UNVERIFIED' for the bar interval [start, start + seconds)."""
    if schedule is not None and schedule.covers(start):
        return "BREAK"
    if profile is None:
        return "UNVERIFIED"
    if seconds <= profile.seconds:
        verdicts = [profile.judge(slot_of(start, profile.seconds))]
    else:
        verdicts = [profile.judge(slot_of(t, profile.seconds)) for t in range(start, start + seconds, profile.seconds)]
    if "TRADED" in verdicts:
        return "TRADED"
    if verdicts and all(v == SCHEDULED_BREAK for v in verdicts):
        return "BREAK"
    return "UNVERIFIED"


def classify_stream_gaps(times: Sequence[int], seconds: int, profile: Optional[SessionProfile],
                         schedule: Optional[SessionSchedule] = None, limit: int = 50) -> Dict[str, Any]:
    gaps: Dict[str, List[Dict[str, Any]]] = {MISSING_BARS: [], SCHEDULED_BREAK: [], UNVERIFIED: []}
    totals = {"missing_bars": 0, "break_bars": 0, "unverified_bars": 0}
    for a, b in zip(times, times[1:]):
        if b - a <= seconds:
            continue
        tally = {"TRADED": 0, "BREAK": 0, "UNVERIFIED": 0}
        for t in range(int(a) + seconds, int(b), seconds):
            tally[judge_interval(profile, t, seconds, schedule)] += 1
        if tally["TRADED"]:
            cls = MISSING_BARS
        elif tally["BREAK"] and not tally["UNVERIFIED"]:
            cls = SCHEDULED_BREAK
        else:
            cls = UNVERIFIED
        totals["missing_bars"] += tally["TRADED"]
        totals["break_bars"] += tally["BREAK"]
        totals["unverified_bars"] += tally["UNVERIFIED"]
        gaps[cls].append({"from": int(a), "to": int(b), "missing": sum(tally.values()), "class": cls,
                          "slots": tally})
    return {"missing": gaps[MISSING_BARS][-limit:], "breaks": gaps[SCHEDULED_BREAK][-limit:],
            "unverified": gaps[UNVERIFIED][-limit:], "counts": {k: len(v) for k, v in gaps.items()}, **totals}


def market_state(profile: Optional[SessionProfile], last_close: int, now: float, seconds: int,
                 schedule: Optional[SessionSchedule] = None) -> str:
    """
    Judge the bars that should have closed between the last stored close and now:
    'OPEN_MISSING' (a normally-traded slot passed without a bar), 'CLOSED' (only break slots), or
    'UNVERIFIED'.
    """
    verdicts = [judge_interval(profile, t, seconds, schedule)
                for t in range(int(last_close), int(now) - seconds + 1, seconds)]
    if not verdicts:
        return "CLOSED"
    if "TRADED" in verdicts:
        return "OPEN_MISSING"
    if all(v == "BREAK" for v in verdicts):
        return "CLOSED"
    return "UNVERIFIED"


def session_summary(profile: Optional[SessionProfile], timeframe: str) -> Dict[str, Any]:
    if not usable(profile):
        return {"status": "UNVERIFIED", "source": f"observed {timeframe} bars", "weeks_observed": weeks_observed(profile),
                "min_weeks": MIN_WEEKS, "recurring_break_slots": [],
                "note": "Not enough weeks of bars to profile this instrument's sessions."}
    return {"status": "OBSERVED", "source": f"observed {timeframe} bars (not a declared broker schedule)",
            "weeks_observed": weeks_observed(profile), "min_weeks": MIN_WEEKS, "slot_seconds": profile.seconds,
            "recurring_break_slots": profile.recurring_breaks()[:168]}
