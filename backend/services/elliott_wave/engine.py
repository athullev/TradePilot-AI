"""
Analysis coordinator (spec C1 ordered data flow, C10 snapshot contract).

For one stream: admit completed bars known by the as-of cut, advance the
causal detectors per scale, run each profile independently, attach known
evidence, rank, build trajectories and publish one immutable snapshot with
a canonical output hash. A forming bar only produces a preview overlay.
Comparison pairs results; it never pools scores or builds a third count.
"""

from __future__ import annotations

import hashlib
import time as _time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import functools

from . import ENGINE_VERSION, MODE, SOURCE_PDF_SHA256, channeling, explain, multi_timeframe, ranking, signals, trajectory
from .counting import BarIndex, Counter, SearchBudget, canonical_hash, profile_specs, rank_candidate, result_status
from .manifest import manifest_digests, verify_rulebook
from .market_structure import DEFAULT_SCALES, DetectorConfig, ReversalDetector
from .records import Bar, StreamKey, relative_degree

SCHEMA_VERSION = "ew-snapshot-1.0.0"
SOURCE_KINDS = ("MT5_LIVE", "MT5_HISTORICAL", "HISTORICAL_FIXTURE", "SYNTHETIC_TEST")


@dataclass(frozen=True)
class InstrumentSpec:
    symbol: str
    tick: float
    point: Optional[float] = None
    digits: Optional[int] = None
    broker: str = "MT5"
    price_basis: str = "BID"
    contract_version: str = "unversioned"
    category: str = "UNKNOWN"


@dataclass
class EngineConfig:
    scales: Tuple[DetectorConfig, ...] = DEFAULT_SCALES
    budget: SearchBudget = field(default_factory=SearchBudget)
    max_scenarios: int = 3
    profiles: Tuple[str, ...] = ("CLASSIC_PROFILE", "MODERN_PROFILE")

    def digest(self) -> str:
        payload = {"scales": [s.as_dict() for s in self.scales], "budget": self.budget.__dict__,
                   "max_scenarios": self.max_scenarios, "profiles": list(self.profiles)}
        return canonical_hash(payload)


def _strip(rec: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in rec.items() if not k.startswith("_")}


@functools.lru_cache(maxsize=1)
def _profiles_verified() -> bool:
    return verify_rulebook() == []


def _channel_breaks(rec: Dict[str, Any], bars: BarIndex) -> List[Dict[str, Any]]:
    """
    D4 break events (two closes beyond, epsilon) for prospective two-line channels of one
    candidate, on completed bars strictly after the channel's availability. Evidence only.
    """
    out = []
    for ch in rec.get("_channels", []):
        avail = ch.get("available_at_index")
        if ch.get("_far") is None or ch.get("realized") or avail is None:
            continue
        rows = [(i, bars.high[i], bars.low[i], bars.close[i]) for i in range(avail + 1, len(bars))]
        if not rows:
            continue
        res = channeling.break_events(ch, rows, 1)
        out.append({"channel_id": ch["channel_id"], "construction": ch["construction"], "pages": ch["pages"],
                    "available_at_index": avail, "events": res["events"][-5:], "containment": res["containment"],
                    "policy": res["policy"]})
    return out


def _higher_context(links: Sequence[Dict[str, Any]]) -> str:
    states = {l.get("state") for l in links}
    if not links or states <= {"NOT_AVAILABLE"}:
        return "NOT_AVAILABLE"
    for state in ("CONFLICT", "ALIGNED", "PARTIAL"):
        if state in states:
            return state
    return "UNKNOWN"


def _research_setup(rec: Dict[str, Any], admitted: Sequence[Bar], tick: float,
                    quality: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """D7 third-leg research setup (ANALYSIS_ONLY) for a confirmed two-leg prefix."""
    if rec.get("stage") != 2 or rec.get("family") not in ("IMPULSE", "FAILURE", "DIAGONAL", "ZIGZAG"):
        return None
    after = [{"index": b.index, "time": b.time, "close": b.close, "high": b.high, "low": b.low}
             for b in admitted if b.index > rec["knowledge_index"]]
    clean = bool(quality) and quality.get("clean_ratio") == 1
    ctx = signals.SetupContext(stream_clean=clean, profile_verified=_profiles_verified(),
                               higher_context=_higher_context(rec.get("alignment_links", [])))
    return signals.evaluate_third_leg(_strip(rec), after, ctx, signals.SetupPolicy(), tick)


def _geometry_key(rec: Dict[str, Any]) -> Tuple:
    return (rec["scale"], rec["family"], tuple(l["pivot_id"] for l in rec["labels"]))


class AnalysisEngine:
    def __init__(self, config: Optional[EngineConfig] = None):
        self.config = config or EngineConfig()
        self.specs = profile_specs()

    def analyse(self, key: StreamKey, spec: InstrumentSpec, bars: Sequence[Bar], *, forming: Optional[Bar] = None,
                as_of: Optional[int] = None, timeframe_seconds: Optional[int] = None,
                source_kind: str = "SYNTHETIC_TEST", time_basis: str = "UTC",
                quality: Optional[Dict[str, Any]] = None,
                higher_snapshots: Optional[Dict[str, Optional[Dict[str, Any]]]] = None) -> Dict[str, Any]:
        if source_kind not in SOURCE_KINDS:
            raise ValueError(f"Unknown source kind {source_kind!r}.")
        started = _time.perf_counter()
        # 1. Admit only completed bars known by the cut.
        admitted = [b for b in bars if b.final and (as_of is None or
                                                     (b.available_at if b.available_at is not None else b.time) <= as_of)]
        admitted = [Bar(index=i, time=b.time, open=b.open, high=b.high, low=b.low, close=b.close,
                        tick_volume=b.tick_volume, spread_points=b.spread_points, real_volume=b.real_volume,
                        available_at=b.available_at, final=True) for i, b in enumerate(admitted)]
        stream_id = hashlib.sha256(key.id().encode()).hexdigest()[:12]  # opaque stream ID in pivot IDs
        bar_index = BarIndex(admitted, spec.tick)

        # 2. Causal detectors per scale.
        scales: Dict[str, Dict[str, Any]] = {}
        pivots_by_scale: Dict[str, list] = {}
        warm = False
        for cfg in self.config.scales:
            det = ReversalDetector(cfg, stream_id, spec.tick, spec.point)
            for bar in admitted:
                det.advance(bar)
            pivots_by_scale[cfg.scale] = det.pivots
            warm = warm or det.state.mode not in ("WARMUP",)
            preview = None
            if forming is not None and not forming.final:
                preview = det.preview(Bar(index=len(admitted), time=forming.time, open=forming.open,
                                          high=forming.high, low=forming.low, close=forming.close, final=False))
            prov = det.state.provisional
            scales[cfg.scale] = {
                "config": cfg.as_dict(),
                "pivots": [p.as_dict(spec.tick) for p in det.pivots[-self.config.budget.max_pivots:]],
                "pivot_count": len(det.pivots),
                "provisional": None if prov is None else {
                    "kind": prov.kind, "index": prov.index, "price": prov.price * spec.tick, "status": "PROVISIONAL",
                    "threshold_ticks": prov.threshold},
                "preview": preview, "mode": det.state.mode, "log": det.state.log[-20:],
            }
        pivots_by_id = {p.id: p for plist in pivots_by_scale.values() for p in plist}

        # 3-4. Independent profiles.
        higher_snapshots = higher_snapshots or {}
        profiles_out: Dict[str, Dict[str, Any]] = {}
        raw_by_profile: Dict[str, List[Dict[str, Any]]] = {}
        for pname in self.config.profiles:
            spec_p = self.specs[pname]
            counter = Counter(spec_p, stream_id, bar_index, self.config.budget)
            per_scale = []
            finer = None
            for cfg in self.config.scales:
                chain = pivots_by_scale[cfg.scale]
                per_scale.append(counter.run_scale(cfg.scale, chain, finer))
                finer = chain
            all_candidates = [c for r in per_scale for c in r["candidates"]]
            links = []
            alignment = None
            for htf, hsnap in higher_snapshots.items():
                links.append(multi_timeframe.link(hsnap, None, htf, pname))
            # Alignment is computed per candidate below; provisional link list kept for display.
            quality_ratio = None if not quality else quality.get("clean_ratio")
            current_cohort = []
            for r, cfg in zip(per_scale, self.config.scales):
                last_id = r.get("last_pivot_id")
                for c in r["candidates"]:
                    if c["labels"][-1]["pivot_id"] == last_id and c["lifecycle"] != "INVALIDATED":
                        current_cohort.append(c)
            scale_order = [cfg.scale for cfg in self.config.scales]
            for c in all_candidates + [d for r in per_scale for d in r["disputed"]]:
                c["degree"] = relative_degree(c["scale"], scale_order)
            for c in all_candidates:
                c_links = []
                for htf, hsnap in higher_snapshots.items():
                    c_links.append(multi_timeframe.link(hsnap, {"profiles": {pname: {"primary": c}}}, htf, pname))
                c["alignment_links"] = c_links
                align_val = multi_timeframe.alignment_value(c_links)
                c["rank"] = rank_candidate(c, pivots_by_id, spec.tick, alignment=align_val,
                                           alignment_applicable=bool(higher_snapshots), quality=quality_ratio)
                c["rank"]["verified_constraints"] = round(ranking.verified_constraints(c), 6)
            ordered = ranking.order(current_cohort)
            seen, visible, related = set(), [], {}
            for c in ordered:
                gk = _geometry_key(c)
                if gk in seen:
                    related.setdefault(gk, []).append(c["template"])
                    continue
                seen.add(gk)
                visible.append(c)
            for c in visible:
                c["related_labels"] = related.get(_geometry_key(c), [])
            search_limited = any(r["stats"]["search_limited"] for r in per_scale)
            dom = ranking.dominance(visible, search_complete=not search_limited)
            status, reason = result_status({r["scale"]: r["pivot_count"] for r in per_scale}, visible,
                                           search_limited, warm, dom)
            top = visible[: self.config.budget.visible]
            for c in top:
                c["channel_breaks"] = _channel_breaks(c, bar_index)
                c["research_setup"] = _research_setup(c, admitted, spec.tick, quality)
            raw_by_profile[pname] = top
            history = [c for c in all_candidates if c not in current_cohort]
            history = ranking.order(history)[:10]
            profiles_out[pname] = {
                "profile": pname, "version": spec_p.version, "status": status, "status_reason": reason,
                "dominance": dom,
                "primary": _strip(top[0]) if top else None,
                "alternates": [_strip(c) for c in top[1:]],
                "pending_or_developing": sum(1 for c in current_cohort if c["lifecycle"] == "DEVELOPING"),
                "invalidated": [_strip(c) for c in all_candidates if c["lifecycle"] == "INVALIDATED"][:10],
                "history": [_strip(c) for c in history],
                "disputed": [_strip(c) for r in per_scale for c in r["disputed"]][:20],
                "rejections": {"count": sum(r["stats"]["rejected"] for r in per_scale),
                               "sample": [x for r in per_scale for x in r["rejections"]][:50]},
                "search": {r["scale"]: r["stats"] for r in per_scale},
                "search_limited": search_limited,
                "alignment_links": links,
                "scenarios": trajectory.build_scenarios(
                    top, tick=spec.tick, timeframe_seconds=timeframe_seconds,
                    current_index=len(admitted) - 1, current_time=admitted[-1].time if admitted else None,
                    symbol=spec.symbol, timeframe=key.timeframe, max_scenarios=self.config.max_scenarios,
                    created_as_of=as_of,
                    bars_after=None),
            }
            profiles_out[pname]["summary"] = explain.deterministic_summary(profiles_out[pname], spec.symbol,
                                                                           key.timeframe)

        comparison = compare(profiles_out, raw_by_profile)
        last = admitted[-1] if admitted else None
        knowledge_time = None
        if last is not None:
            knowledge_time = last.available_at if last.available_at is not None else last.time
        snapshot = {
            "schema_version": SCHEMA_VERSION, "engine_version": ENGINE_VERSION, "mode": MODE,
            "source_pdf_sha256": SOURCE_PDF_SHA256, "manifests": manifest_digests(),
            "config_digest": self.config.digest(), "ranking_policy": ranking.POLICY_VERSION,
            "stream": {"broker": key.broker, "symbol": key.symbol, "timeframe": key.timeframe,
                       "price_basis": key.price_basis, "contract_version": key.contract_version,
                       "stream_id": stream_id, "category": spec.category},
            "instrument": {"tick_size": spec.tick, "point": spec.point, "digits": spec.digits},
            "source_kind": source_kind, "time_basis": time_basis,
            "as_of": as_of, "knowledge_time": knowledge_time,
            "source_start": admitted[0].time if admitted else None, "source_end": last.time if last else None,
            "watermark_index": len(admitted) - 1, "bar_count": len(admitted),
            "quality": quality or {"coverage": None, "note": "No batch quality supplied."},
            "scales": scales, "profiles": profiles_out, "comparison": comparison,
            "chart": {"bars": [{"i": b.index, "t": b.time, "o": b.open, "h": b.high, "l": b.low, "c": b.close}
                               for b in admitted[-400:]]},
        }
        snapshot["output_hash"] = canonical_hash({k: v for k, v in snapshot.items() if k != "chart"})
        snapshot["snapshot_id"] = snapshot["output_hash"][:24]
        snapshot["telemetry"] = {"compute_ms": round((_time.perf_counter() - started) * 1000, 2)}
        return snapshot


def compare(profiles_out: Dict[str, Dict[str, Any]], raw: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Pairs by scale, direction and ordered boundaries. No pooled primary."""
    names = list(raw)
    if len(names) < 2:
        return {"pairs": [], "note": "Only one profile evaluated."}
    left_name, right_name = names[0], names[1]
    left, right = raw[left_name], raw[right_name]
    pairs = []
    used_right = set()
    for lc in left:
        lb = tuple(l["pivot_id"] for l in lc["labels"])
        match = None
        for rc in right:
            rb = tuple(l["pivot_id"] for l in rc["labels"])
            if rc["scale"] == lc["scale"] and rb == lb:
                match = rc
                break
        if match is None:
            pairs.append({"left": lc["id"], "right": None, "class": "UNPAIRED", "left_template": lc["template"],
                          "explanation": "No counterpart with the same boundaries in the other profile."})
            continue
        used_right.add(match["id"])
        if lc["family"] == match["family"]:
            cls = "DIFFERENT_SUBTYPE" if lc["template"] != match["template"] else "EXACT_STRUCTURE_AGREEMENT"
        elif lc["direction_first_leg"] == match["direction_first_leg"]:
            cls = "COMPATIBLE_DIRECTION"
        else:
            cls = "CONFLICTING_TEST"
        conflicting = sorted({f["rule_id"] for f in lc["findings"] if f["decision"] == "FAIL"} ^
                             {f["rule_id"] for f in match["findings"] if f["decision"] == "FAIL"})
        pairs.append({"left": lc["id"], "right": match["id"], "class": cls, "left_template": lc["template"],
                      "right_template": match["template"], "shared_boundaries": list(lb),
                      "conflicting_checks": conflicting, "explanation": f"{lc['template']} vs {match['template']}"})
    for rc in right:
        if rc["id"] not in used_right:
            pairs.append({"left": None, "right": rc["id"], "class": "UNPAIRED", "right_template": rc["template"],
                          "explanation": "No counterpart with the same boundaries in the other profile."})
    return {"left_profile": left_name, "right_profile": right_name, "pairs": pairs,
            "note": "Profile-local primaries only; scores are never pooled."}
