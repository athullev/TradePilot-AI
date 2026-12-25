"""
Bounded wave search, lifecycle and ranking inputs (spec C4, C5, D6).

A candidate is an ordered parse of consecutive confirmed swings at one
scale (B2: "sample consecutive alternating boundaries at one chosen
degree"). Each leg's internals are checked at inspection depth 1 from the
next finer scale. Classic and Modern run as independent registries on
identical inputs.

Search budget (E, versioned): 300 confirmed pivots per scale, completed
structures ending within the last ``lookback`` pivots, every prefix (>=2
legs) ending at the last confirmed pivot. Totals for evaluated, rejected and
skipped windows are reported; a capped search sets SEARCH_LIMITED and can
never prove absence or unique dominance.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from . import channeling, fibonacci, ranking
from .numeric import ticks_to_decimal
from .patterns.geometry import ChildEvidence, Geometry
from .patterns.leaf import child_evidence
from .patterns.template import Template
from .patterns.validator import Evaluation, evaluate, invalidations, next_labels
from .records import Bar, Certainty, ChildStatus, Decision, Lifecycle, Pivot, ResultStatus


@dataclass(frozen=True)
class SearchBudget:
    max_pivots: int = 300
    lookback: int = 60
    min_prefix_legs: int = 2
    max_rejections_kept: int = 200
    visible: int = 3
    version: str = "C4-1.0.0-proposed"


@dataclass
class ProfileSpec:
    name: str
    version: str
    registry: Mapping[str, Template]
    predicates: Mapping
    witness: Mapping
    witness_by_role: Optional[Mapping[str, Tuple[str, ...]]] = None


def profile_specs() -> Dict[str, ProfileSpec]:
    from .patterns import classic, modern

    return {
        classic.PROFILE: ProfileSpec(classic.PROFILE, classic.VERSION, classic.REGISTRY, classic.PREDICATES,
                                     classic.WITNESS),
        modern.PROFILE: ProfileSpec(modern.PROFILE, modern.VERSION, modern.REGISTRY, modern.PREDICATES,
                                    modern.WITNESS, {"1": ("MB_DIAGONAL_1", "MB_DIAGONAL_2")}),
    }


class BarIndex:
    """Range queries over completed bars, in ticks."""

    def __init__(self, bars: Sequence[Bar], tick: float):
        from .numeric import to_ticks_lenient

        self.tick = tick
        self.high = [to_ticks_lenient(b.high, tick) for b in bars]
        self.low = [to_ticks_lenient(b.low, tick) for b in bars]
        self.close = [to_ticks_lenient(b.close, tick) for b in bars]
        self.time = [b.time for b in bars]
        self.available = [b.available_at if b.available_at is not None else b.time for b in bars]
        self._cache: Dict[Tuple[int, int], Tuple[int, int]] = {}

    def __len__(self):
        return len(self.high)

    def envelope(self, a: int, b: int) -> Tuple[int, int]:
        key = (a, b)
        hit = self._cache.get(key)
        if hit is None:
            hit = (min(self.low[a:b + 1]), max(self.high[a:b + 1]))
            self._cache[key] = hit
        return hit


def candidate_id(profile: str, version: str, stream: str, scale: str, template: str, pivot_ids: Sequence[str]) -> str:
    raw = "|".join([profile, version, stream, scale, template] + list(pivot_ids))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _sub_legs(parent_a: Pivot, parent_b: Pivot, finer: Sequence[Pivot], bars: BarIndex):
    """Finer alternating swings between two parent boundaries, or None if inconsistent."""
    inside = [p for p in finer if parent_a.index < p.index < parent_b.index]
    seq: List[Tuple[int, int, str, str]] = [(parent_a.index, parent_a.price_ticks, parent_a.kind.value, parent_a.id)]
    for p in inside:
        if seq and p.kind.value == seq[-1][2]:
            # Same-side neighbours: keep the more extreme, never replacing the parent boundary.
            last = seq[-1]
            more = p.price_ticks > last[1] if p.kind.value == "HIGH" else p.price_ticks < last[1]
            if more:
                if len(seq) == 1:
                    return None, "Finer extreme beyond the parent start boundary."
                seq[-1] = (p.index, p.price_ticks, p.kind.value, p.id)
            continue
        seq.append((p.index, p.price_ticks, p.kind.value, p.id))
    end = (parent_b.index, parent_b.price_ticks, parent_b.kind.value, parent_b.id)
    if seq[-1][2] == end[2]:
        last = seq[-1]
        beyond = last[1] > end[1] if end[2] == "HIGH" else last[1] < end[1]
        if beyond:
            return None, "Finer extreme beyond the parent end boundary."
        seq[-1] = end
        if len(seq) == 1:
            return None, "Degenerate child span."
    else:
        seq.append(end)
    prices = [s[1] for s in seq]
    times = [s[0] for s in seq]
    for a, b in zip(prices, prices[1:]):
        if a == b:
            return None, "Zero-length child leg."
    paths = [bars.envelope(a, b) for a, b in zip(times, times[1:])]
    return (prices, times, paths, [s[3] for s in seq]), ""


class Counter:
    """Runs one profile over the confirmed pivot chains of one stream."""

    def __init__(self, spec: ProfileSpec, stream_id: str, bars: BarIndex, budget: SearchBudget = SearchBudget()):
        self.spec = spec
        self.stream_id = stream_id
        self.bars = bars
        self.budget = budget
        self._child_cache: Dict[Tuple, Any] = {}
        self.known_at: Dict[str, int] = {}
        self._finer_by_id: Dict[str, Pivot] = {}
        self._kinds_cache: Dict[Tuple, Any] = {}
        self._prior_cache: Dict[Tuple, Any] = {}

    def _children(self, template: Template, chain: Sequence[Pivot], start: int, observed: int,
                  finer: Optional[Sequence[Pivot]]) -> List[ChildEvidence]:
        out = []
        for leg in range(1, observed + 1):
            required = template.children[leg - 1]
            role = template.labels[leg - 1]
            a, b = chain[start + leg - 1], chain[start + leg]
            if finer is None:
                out.append(child_evidence(required, None, None, None, role, self.spec.registry, self.spec.predicates,
                                          self.spec.witness, self.bars.tick,
                                          detail="Finest scale: no finer resolution inspected."))
                continue
            key = (a.id, b.id, required, role)
            hit = self._child_cache.get(key)
            if hit is None:
                sub, why = _sub_legs(a, b, finer, self.bars)
                if sub is None:
                    hit = ChildEvidence(required, ChildStatus.PENDING, None, (), why)
                else:
                    prices, times, paths, ids = sub
                    hit = child_evidence(required, prices, times, paths, role, self.spec.registry,
                                         self.spec.predicates, self.spec.witness, self.bars.tick, ids,
                                         self.spec.witness_by_role, kinds_cache=self._kinds_cache)
                self._child_cache[key] = hit
            out.append(hit)
        return out

    def _geometry(self, template: Template, chain: Sequence[Pivot], start: int, observed: int,
                  finer: Optional[Sequence[Pivot]]) -> Geometry:
        piv = chain[start:start + observed + 1]
        prices = tuple(p.price_ticks for p in piv)
        times = tuple(p.index for p in piv)
        paths = tuple(self.bars.envelope(a.index, b.index) for a, b in zip(piv, piv[1:]))
        children = tuple(self._children(template, chain, start, observed, finer))
        return Geometry(prices=prices, times=times, paths=paths, n_legs=template.n_legs, tick=self.bars.tick,
                        role=None, children=children, pivot_ids=tuple(p.id for p in piv))

    def run_scale(self, scale: str, chain_all: Sequence[Pivot], finer: Optional[Sequence[Pivot]],
                  prior_pivot: Optional[Pivot] = None) -> Dict[str, Any]:
        for p in list(chain_all) + list(finer or ()):
            self.known_at[p.id] = p.known_at_index
        self._finer_by_id = {p.id: p for p in list(chain_all) + list(finer or ())}
        self._kinds_cache, self._prior_cache = {}, {}  # memoisation within one pass only
        truncated = len(chain_all) > self.budget.max_pivots
        chain = list(chain_all[-self.budget.max_pivots:])
        last = len(chain) - 1
        stats = {"evaluated": 0, "rejected": 0, "kept": 0, "skipped_windows": 0, "truncated_pivots": truncated,
                 "search_limited": truncated}
        candidates: List[Dict[str, Any]] = []
        rejections: List[Dict[str, Any]] = []
        disputed: List[Dict[str, Any]] = []
        if last < self.budget.min_prefix_legs:
            return {"scale": scale, "candidates": [], "rejections": [], "disputed": [], "stats": stats,
                    "pivot_count": len(chain), "last_pivot_id": chain[last].id if chain else None}
        for template in self.spec.registry.values():
            if not template.top_level:
                continue
            n = template.n_legs
            windows: List[Tuple[int, int]] = []
            for start in range(0, last - n + 1):
                end = start + n
                if end >= last - self.budget.lookback:
                    windows.append((start, n))
                else:
                    stats["skipped_windows"] += 1
            for m in range(self.budget.min_prefix_legs, n):
                start = last - m
                if start >= 0:
                    windows.append((start, m))
            for start, observed in windows:
                stats["evaluated"] += 1
                try:
                    g = self._geometry(template, chain, start, observed, finer)
                except ValueError:
                    stats["rejected"] += 1
                    continue
                ev = evaluate(template, g, self.spec.predicates)
                piv = chain[start:start + observed + 1]
                if ev.rejected:
                    stats["rejected"] += 1
                    if ev.disputed_alternatives:
                        disputed.append(self._record(scale, template, ev, piv, chain, start, prior_pivot, unranked=True))
                    if len(rejections) < self.budget.max_rejections_kept:
                        rejections.append({"template": template.id, "scale": scale,
                                           "pivots": [p.id for p in piv],
                                           "reasons": [f"{f.rule_id}: {f.reason}" for f in ev.failures],
                                           "disputed_alternatives": ev.disputed_alternatives})
                    continue
                rec = self._record(scale, template, ev, piv, chain, start, prior_pivot)
                if ev.certainty == Certainty.DISPUTED:
                    rec["unranked"] = True
                    disputed.append(rec)
                    continue
                stats["kept"] += 1
                candidates.append(rec)
        stats["search_limited"] = bool(stats["skipped_windows"] or truncated)
        return {"scale": scale, "candidates": candidates, "rejections": rejections, "disputed": disputed,
                "stats": stats, "pivot_count": len(chain), "last_pivot_id": chain[last].id}

    # ------------------------------------------------------------------ records

    def _record(self, scale: str, template: Template, ev: Evaluation, piv: Sequence[Pivot], chain, start: int,
                prior_pivot: Optional[Pivot], unranked: bool = False) -> Dict[str, Any]:
        tick = self.bars.tick
        g = ev.geometry
        observed = g.observed
        lifecycle = Lifecycle.COMPLETED if (observed == template.n_legs) else Lifecycle.DEVELOPING
        labels = [{"label": "0", "pivot_id": piv[0].id, "index": piv[0].index, "time": piv[0].time,
                   "price": piv[0].price_ticks * tick, "known_at_index": piv[0].known_at_index}]
        for i, p in enumerate(piv[1:], start=1):
            labels.append({"label": template.labels[i - 1], "pivot_id": p.id, "index": p.index, "time": p.time,
                           "price": p.price_ticks * tick, "known_at_index": p.known_at_index})
        knowledge_index = max(p.known_at_index for p in piv)
        for c in ev.children:
            for pid in (c.pivot_ids if c is not None else ()):
                known = self.known_at.get(pid)
                if known is not None:
                    knowledge_index = max(knowledge_index, known)
        record: Dict[str, Any] = {
            "id": candidate_id(self.spec.name, self.spec.version, self.stream_id, scale, template.id,
                               [p.id for p in piv]),
            "profile": self.spec.name, "profile_version": self.spec.version, "scale": scale,
            "template": template.id, "name": template.name, "family": template.family, "pages": template.pages,
            "labels": labels, "direction_first_leg": "UP" if g.s == 1 else "DOWN",
            "lifecycle": lifecycle.value, "certainty": ev.certainty.value, "outcome": ev.outcome,
            "complete": ev.complete, "stage": observed, "expected_legs": template.n_legs,
            "next_labels": next_labels(template, g), "confirmed_boundaries": observed + 1,
            "findings": [f.as_dict() for f in ev.findings],
            "children": [None if c is None else c.as_dict() for c in ev.children],
            "disputed_alternatives": ev.disputed_alternatives, "info": ev.info,
            "knowledge_index": knowledge_index, "unranked": unranked,
            "invalidations": [], "invalidated_by": None,
        }
        # Watchers for a developing prefix: completed bars after the last boundary.
        if lifecycle == Lifecycle.DEVELOPING and not unranked:
            watchers = invalidations(template, g)
            record["invalidations"] = [w.as_dict(tick) for w in watchers]
            last_index = piv[-1].index
            for j in range(last_index + 1, len(self.bars)):
                for w in watchers:
                    if w.breached(self.bars.low[j], self.bars.high[j], self.bars.close[j]):
                        record["lifecycle"] = Lifecycle.INVALIDATED.value
                        record["invalidated_by"] = {"rule_id": w.rule_id, "bar_index": j, "time": self.bars.time[j],
                                                    "level": w.as_dict(tick)["level"], "reason": w.reason}
                        break
                if record["invalidated_by"]:
                    break
        # Evidence (Fibonacci, channels) computed only from known anchors.
        prices_dec = [ticks_to_decimal(p.price_ticks, tick) for p in piv]
        context: Dict[str, Any] = {}
        if start > 0:
            context["PREV"] = ticks_to_decimal(chain[start - 1].price_ticks, tick)
        hypotheses: Tuple[str, ...] = ("EXTENDED_5",) if template.id == "C04" else ()
        prior = self._prior_impulse(chain, start) if template.labels[0] == "A" else None
        if prior is not None:
            context.update(prior)
            hypotheses = hypotheses + (fibonacci.AFTER_IMPULSE,)
        fib = fibonacci.projections_for(template.family, template.labels, prices_dec, g.s, tick,
                                        context=context, hypotheses=hypotheses,
                                        knowable_index=[p.known_at_index for p in piv[1:]] + [None] * 5)
        record["fibonacci"] = fib
        k7, k7_known = self._k7_anchors(template, ev)
        channels = channeling.build_channels(template.family, [p.price_ticks for p in piv], [p.index for p in piv],
                                             [p.known_at_index for p in piv], tick, k7)
        for c in channels:
            if c["construction"] == "K7":
                c["available_at_index"] = k7_known
        record["_channels"] = channels
        record["channels"] = [channeling.public(c) for c in channels]
        return record

    def _prior_impulse(self, chain: Sequence[Pivot], start: int) -> Optional[Dict[str, Any]]:
        """
        FA/FAz anchors (spec D11): the five swings ending at the correction's origin, used only
        when they pass this profile's own impulse outer gates. All pivots precede the
        correction, so no future data is read. Evidence only; never affects eligibility.
        """
        if start < 5:
            return None
        piv = chain[start - 5:start + 1]
        key = tuple(p.id for p in piv)
        if key in self._prior_cache:
            return self._prior_cache[key]
        self._prior_cache[key] = result = self._prior_impulse_uncached(piv)
        return result

    def _prior_impulse_uncached(self, piv: Sequence[Pivot]) -> Optional[Dict[str, Any]]:
        base_id = "C01" if "C01" in self.spec.registry else "MB_IMPULSE"
        base = self.spec.registry.get(base_id)
        if base is None:
            return None
        try:
            g = Geometry(prices=tuple(p.price_ticks for p in piv), times=tuple(p.index for p in piv),
                         paths=tuple(self.bars.envelope(a.index, b.index) for a, b in zip(piv, piv[1:])),
                         n_legs=5, tick=self.bars.tick)
        except ValueError:
            return None
        ev = evaluate(base, g, self.spec.predicates)
        if ev.rejected or ev.certainty == Certainty.DISPUTED:
            return None
        tick = self.bars.tick
        return {"IMPULSE_START": ticks_to_decimal(piv[0].price_ticks, tick),
                "IMPULSE_P4": ticks_to_decimal(piv[4].price_ticks, tick),
                "IMPULSE_END": ticks_to_decimal(piv[5].price_ticks, tick),
                "impulse_s": g.s, "impulse_pivots": [p.id for p in piv], "impulse_base": base_id}

    def _k7_anchors(self, template: Template, ev: Evaluation):
        """
        K7 (p31; spec D5 convention E): line through the first zigzag's origin and B, parallel
        through its A. Built only for double/triple zigzags whose W child is a verified
        three-leg zigzag at the finer scale, from already-confirmed finer pivots.
        """
        if template.id not in ("C09", "C10") or not ev.children or ev.children[0] is None:
            return None, None
        w = ev.children[0]
        if w.status != ChildStatus.VERIFIED or w.observed_legs != 3 or "ZZ" not in w.kinds or len(w.pivot_ids) < 3:
            return None, None
        pts = [self._finer_by_id.get(pid) for pid in w.pivot_ids[:3]]
        if any(p is None for p in pts):
            return None, None
        return (tuple((p.index, p.price_ticks) for p in pts), max(p.known_at_index for p in pts))


# ------------------------------------------------------------------ ranking features

def rank_candidate(rec: Dict[str, Any], pivots_by_id: Mapping[str, Pivot], tick: float,
                   alignment: Optional[float] = None, alignment_applicable: bool = False,
                   quality: Optional[float] = None) -> Dict[str, Any]:
    n = rec["expected_legs"]
    children = rec["children"]
    verified = sum(1 for c in children if c and c["status"] == ChildStatus.VERIFIED.value)
    completeness = verified / n
    realized_fib = [f for f in rec["fibonacci"] if f["state"] == "REALIZED"]
    fib_value = fibonacci.fibonacci_score(rec["fibonacci"])
    realized_ch = [c for c in rec.get("_channels", []) if c.get("realized")]
    labels = rec["labels"]
    if realized_ch:
        ref = abs(labels[1]["price"] - labels[0]["price"])
        tau = max(2 * tick, 0.02 * ref)
        ch_value = channeling.channel_score(realized_ch, tau)
    else:
        ch_value = None
    swing = []
    for a, b in zip(labels, labels[1:]):
        p = pivots_by_id.get(b["pivot_id"])
        if p is not None and p.threshold_ticks:
            dist = abs(b["price"] - a["price"]) / tick
            swing.append(min(1.0, dist / (2 * p.threshold_ticks)))
    swing_value = (sum(swing) / len(swing)) if swing else None
    soft = []
    if rec["family"] in ("IMPULSE", "FAILURE") and rec["stage"] >= 4:
        c2, c4 = children[1], children[3]
        if c2 and c4 and c2["status"] == "VERIFIED" and c4["status"] == "VERIFIED":
            soft.append(1.0 if set(c2["kinds"]) != set(c4["kinds"]) else 0.0)
    if rec["family"] in ("IMPULSE", "FAILURE") and rec["stage"] == 5:
        l1 = abs(labels[1]["price"] - labels[0]["price"])
        l3 = abs(labels[3]["price"] - labels[2]["price"])
        l5 = abs(labels[5]["price"] - labels[4]["price"])
        soft.append(min(l1, l5) / max(l1, l5))
        sp = lambda i: abs(labels[i]["price"] - labels[i - 1]["price"]) / max(1, labels[i]["index"] - labels[i - 1]["index"])  # noqa: E731
        soft.append(1.0 if sp(3) >= sp(1) and sp(3) >= sp(5) else 0.0)
    features = {
        "completeness": {"applicable": True, "value": completeness},
        "fibonacci": {"applicable": bool(realized_fib), "value": fib_value},
        "channel": {"applicable": bool(realized_ch), "value": ch_value},
        "swing_quality": {"applicable": True, "value": swing_value},
        "alignment": {"applicable": alignment_applicable, "value": alignment},
        "price_structure": {"applicable": bool(soft), "value": (sum(soft) / len(soft)) if soft else None},
        "maturity": {"applicable": True, "value": rec["confirmed_boundaries"] / (n + 1)},
        "quality": {"applicable": quality is not None, "value": quality},
    }
    return ranking.score(features)


def result_status(pivot_counts: Mapping[str, int], ranked: Sequence[Dict[str, Any]], search_limited: bool,
                  warmup_done: bool, dominance: Dict[str, Any]) -> Tuple[str, str]:
    if not warmup_done or max(pivot_counts.values(), default=0) < 3:
        return ResultStatus.INSUFFICIENT_DATA.value, "Too few confirmed pivots or volatility warm-up incomplete."
    if ranked:
        if dominance.get("dominant"):
            return ResultStatus.DOMINANT.value, dominance["reason"]
        return ResultStatus.VIABLE.value, "One or more qualified interpretations."
    if search_limited:
        return ResultStatus.UNCERTAIN.value, "Search was budget-limited; absence is not proven."
    return ResultStatus.NO_VALID_COUNT.value, "Complete permitted search eliminated every candidate."


def canonical_hash(payload: Any) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()
