"""
Session-aware gap classification for instruments without a fixed weekly closure (crypto).

The default ``quality_report`` rule treats any gap lying on a Saturday/Sunday as a routine weekly
closure. That is right for FX and indices but wrong for crypto CFDs, which usually trade at
weekends but may still have broker breaks (daily maintenance, a weekend pause, holidays). For
those instruments nothing is assumed in either direction:

* a gap is a ``SCHEDULED_BREAK`` only if every missing bar falls in a slot that is either covered by
  a DECLARED broker schedule (``SessionSchedule``, with its source), or was empty in every week of
  the series itself, observed over at least ``MIN_WEEKS`` weeks;
* a gap is ``MISSING_BARS`` if any missing bar falls in a slot that normally trades (bars present in
  at least ``TRADED_MIN_OCCUPANCY`` of at least ``MIN_WEEKS`` observed weeks);
* otherwise it is ``UNVERIFIED``: the evidence is insufficient or irregular. It is reported, never
  counted as a closure and never counted as missing data.

A "slot" is (weekday, bar-of-day) in the bars' own time basis. Holidays are irregular, so a holiday
pause in normally-traded slots is reported as ``MISSING_BARS`` unless a declared schedule covers it,
consistent with the existing rule that holidays stay gaps.

Limitation: with a daylight-saving broker clock converted to UTC, intraday slots shift by one hour
between seasons. Affected slots then show mixed occupancy and their gaps become ``UNVERIFIED`` (the
conservative outcome), never a closure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Tuple

MIN_WEEKS = 3
TRADED_MIN_OCCUPANCY = 0.5
SESSION_AWARE_CATEGORIES = frozenset({"CRYPTO"})

SCHEDULED_BREAK, MISSING_BARS, UNVERIFIED = "SCHEDULED_BREAK", "MISSING_BARS", "UNVERIFIED"

Slot = Tuple[int, int]


def session_aware(category: Optional[str]) -> bool:
    return (category or "").upper() in SESSION_AWARE_CATEGORIES


def slot_of(t: int, seconds: int) -> Slot:
    d = datetime.fromtimestamp(int(t), timezone.utc)
    if seconds >= 86400:
        return d.weekday(), 0
    return d.weekday(), (d.hour * 3600 + d.minute * 60 + d.second) // seconds


@dataclass(frozen=True)
class SessionSchedule:
    """
    Broker trading breaks DECLARED from a verified source (for example the broker's contract
    specification as shown by the terminal). ``breaks`` holds (weekday 0=Mon, start_second_of_day,
    end_second_of_day) in the same time basis as the bars; end is exclusive.
    """
    breaks: Tuple[Tuple[int, int, int], ...]
    source: str

    def covers(self, t: int) -> bool:
        d = datetime.fromtimestamp(int(t), timezone.utc)
        sod = d.hour * 3600 + d.minute * 60 + d.second
        return any(d.weekday() == wd and start <= sod < end for wd, start, end in self.breaks)


@dataclass
class SessionProfile:
    """Per-slot occupancy observed in a series: slot -> (weeks with a bar, weeks observed)."""
    seconds: int
    occupancy: Dict[Slot, Tuple[int, int]] = field(default_factory=dict)

    def judge(self, slot: Slot) -> str:
        present, expected = self.occupancy.get(slot, (0, 0))
        if expected < MIN_WEEKS:
            return UNVERIFIED
        if present == 0:
            return SCHEDULED_BREAK
        if present / expected >= TRADED_MIN_OCCUPANCY:
            return "TRADED"
        return UNVERIFIED

    def recurring_breaks(self) -> List[Dict[str, int]]:
        """Slots never traded over at least MIN_WEEKS weeks (evidence for an operator to verify)."""
        return [{"weekday": wd, "bar_of_day": i, "weeks_observed": exp}
                for (wd, i), (pres, exp) in sorted(self.occupancy.items()) if exp >= MIN_WEEKS and pres == 0]


def observed_profile(times: Sequence[int], seconds: int) -> SessionProfile:
    """Walk the regular grid from the first to the last bar and count, per slot, present vs expected."""
    profile = SessionProfile(seconds)
    if not times or seconds <= 0:
        return profile
    first, last = int(times[0]), int(times[-1])
    present = {(int(t) - first) // seconds for t in times}
    counts: Dict[Slot, List[int]] = {}
    for i in range((last - first) // seconds + 1):
        c = counts.setdefault(slot_of(first + i * seconds, seconds), [0, 0])
        c[1] += 1
        if i in present:
            c[0] += 1
    profile.occupancy = {k: (v[0], v[1]) for k, v in counts.items()}
    return profile


def classify_gap(start: int, end: int, seconds: int, profile: SessionProfile,
                 schedule: Optional[SessionSchedule] = None) -> Dict[str, object]:
    """Classify the bars missing strictly between two consecutive bar opens ``start`` and ``end``."""
    tally = {SCHEDULED_BREAK: 0, "TRADED": 0, UNVERIFIED: 0}
    declared = 0
    t = start + seconds
    while t < end:
        if schedule is not None and schedule.covers(t):
            tally[SCHEDULED_BREAK] += 1
            declared += 1
        else:
            tally[profile.judge(slot_of(t, seconds))] += 1
        t += seconds
    missing = sum(tally.values())
    if tally["TRADED"]:
        cls = MISSING_BARS
        basis = f"{tally['TRADED']} missing bar(s) in slots that normally trade"
    elif missing and tally[SCHEDULED_BREAK] == missing:
        cls = SCHEDULED_BREAK
        parts = []
        if declared:
            parts.append(f"declared schedule ({schedule.source})")
        if missing - declared:
            parts.append(f"slots empty in every observed week (>= {MIN_WEEKS} weeks)")
        basis = "; ".join(parts)
    else:
        cls = UNVERIFIED
        basis = f"{tally[UNVERIFIED]} missing bar(s) without sufficient session evidence"
    return {"from": start, "to": end, "missing_bars": missing, "class": cls, "basis": basis,
            "slots": {"break": tally[SCHEDULED_BREAK], "traded": tally["TRADED"], "unverified": tally[UNVERIFIED]}}


def classify_gaps(times: Sequence[int], seconds: int,
                  schedule: Optional[SessionSchedule] = None) -> Dict[str, object]:
    profile = observed_profile(times, seconds)
    missing, breaks, unverified = [], [], []
    for a, b in zip(times, times[1:]):
        if b - a > seconds:
            g = classify_gap(int(a), int(b), seconds, profile, schedule)
            {MISSING_BARS: missing, SCHEDULED_BREAK: breaks, UNVERIFIED: unverified}[g["class"]].append(g)
    weeks = max((exp for _, exp in profile.occupancy.values()), default=0)
    return {"missing": missing, "breaks": breaks, "unverified": unverified, "profile": profile,
            "evidence": {"policy": "SESSION_PROFILE", "weeks_observed": weeks, "min_weeks": MIN_WEEKS,
                         "declared_schedule": None if schedule is None else schedule.source,
                         "recurring_break_slots": profile.recurring_breaks()[:48]}}
