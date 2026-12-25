"""
Phase 5: engine-level analytical-state distinctions, checked against independent oracles
(constructed price paths with known geometry, not the engine's own output). SYNTHETIC.

  insufficient data  - too few bars: INSUFFICIENT_DATA, no primary, no forced count
  mirror symmetry    - the price-mirrored series yields the mirrored primary (same template, opposite bias)
  invalidation       - a bar beyond the primary's hard invalidation level removes it from the
                       ranked set and lists it as invalidated with the rule id
  no forced count    - alternates are retained; at most one primary per profile; profiles are never merged
  disputed           - disputed interpretations are never ranked as primary or alternate
  scores             - ranking scores are labelled as non-probabilities
  rulebooks          - 1.0.0 byte-identical; 1.1.0 still a proposal
"""
import hashlib
import json
import pathlib

import pytest

from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec
from services.elliott_wave.records import Bar, StreamKey

from synthetic import bars_through, nested_impulse

KEY = StreamKey("SYN", "SYN1", "H1")
SPEC = InstrumentSpec("SYN1", 0.01, 0.01, 2)
RULEBOOK_DIR = pathlib.Path(__file__).resolve().parents[2] / "backend" / "services" / "elliott_wave"


def _mirror(bars, about=400.0):
    return [Bar(index=b.index, time=b.time, open=about - b.open, high=about - b.low, low=about - b.high,
                close=about - b.close, tick_volume=b.tick_volume, spread_points=b.spread_points,
                real_volume=b.real_volume, available_at=b.available_at, final=b.final) for b in bars]


@pytest.fixture(scope="module")
def up_bars():
    return bars_through(nested_impulse(100, 200, 2) + [170, 185, 150], bars_per_leg=6)


@pytest.fixture(scope="module")
def up(up_bars):
    return AnalysisEngine().analyse(KEY, SPEC, up_bars, timeframe_seconds=3600)


@pytest.fixture(scope="module")
def down(up_bars):
    return AnalysisEngine().analyse(KEY, SPEC, _mirror(up_bars), timeframe_seconds=3600)


def test_insufficient_data_is_not_forced_into_a_count():
    few = bars_through([100, 110, 105], bars_per_leg=3, warmup=2)
    snap = AnalysisEngine().analyse(KEY, SPEC, few, timeframe_seconds=3600)
    for prof in snap["profiles"].values():
        assert prof["status"] in ("INSUFFICIENT_DATA", "NO_VALID_COUNT")
        assert prof["primary"] is None and not prof["alternates"]


def _shape(c):
    return (c["template"], c["scale"], c["stage"], tuple(l["label"] for l in c["labels"]))


def test_mirror_symmetry_of_primary(up, down):
    for name in ("CLASSIC_PROFILE", "MODERN_PROFILE"):
        a, b = up["profiles"][name]["primary"], down["profiles"][name]["primary"]
        assert (a is None) == (b is None)
        if a is None:
            continue
        mirror_template = {"M06": "M07", "M07": "M06"}
        assert mirror_template.get(a["template"], a["template"]) == b["template"]
        assert a["stage"] == b["stage"] and [l["label"] for l in a["labels"]] == [l["label"] for l in b["labels"]]
        sa = (up["profiles"][name]["scenarios"] or [{}])[0].get("bias")
        sb = (down["profiles"][name]["scenarios"] or [{}])[0].get("bias")
        if sa and sb and sa != "NEUTRAL":
            assert {sa, sb} == {"BULLISH", "BEARISH"}


def test_at_most_one_primary_alternates_retained_profiles_never_merged(up):
    assert "combined_primary" not in up
    for prof in up["profiles"].values():
        ranked = ([prof["primary"]] if prof["primary"] else []) + list(prof["alternates"])
        assert len(ranked) <= 3 and len({c["id"] for c in ranked}) == len(ranked)
        if prof["primary"] and prof["status"] != "DOMINANT":
            assert prof["dominance"].get("dominant") is False


def test_disputed_interpretations_are_never_ranked(up, down):
    for snap in (up, down):
        for prof in snap["profiles"].values():
            for c in ([prof["primary"]] if prof["primary"] else []) + list(prof["alternates"]):
                assert c["certainty"] != "DISPUTED" and not c.get("unranked")


def test_scores_are_labelled_non_probabilities(up):
    text = json.dumps(up).lower()
    assert "probability" not in text.replace("not a probability", "").replace("not probabilities", "")
    for prof in up["profiles"].values():
        if prof["primary"]:
            assert "score" in prof["primary"]["rank"]


def _breaches(bar, w):
    """Independent oracle: does this raw bar breach watcher ``w`` (level, side, comparator, basis)?"""
    lvl = w["level"]
    if w["side"] == "below":
        price = bar.low if w.get("basis", "wick") == "wick" else bar.close
        return price < lvl if w.get("comparator") == "strict" else price <= lvl
    price = bar.high if w.get("basis", "wick") == "wick" else bar.close
    return price > lvl if w.get("comparator") == "strict" else price >= lvl


@pytest.mark.parametrize("mirror", [False, True])
def test_every_claimed_invalidation_is_confirmed_by_raw_bars(up_bars, mirror):
    bars = _mirror(up_bars) if mirror else up_bars
    snap = AnalysisEngine().analyse(KEY, SPEC, bars, timeframe_seconds=3600)
    checked = 0
    for prof in snap["profiles"].values():
        ranked_ids = {c["id"] for c in ([prof["primary"]] if prof["primary"] else []) + prof["alternates"]}
        for c in prof["invalidated"]:
            by = c["invalidated_by"]
            assert c["lifecycle"] == "INVALIDATED" and by and by["rule_id"]
            assert c["id"] not in ranked_ids                                   # never ranked once invalidated
            w = next(w for w in c["invalidations"] if w["rule_id"] == by["rule_id"])
            bar = bars[by["bar_index"]]
            assert _breaches(bar, w), (c["template"], by)                      # the cited bar really breaches
            # ... and no earlier bar after the count's last boundary did (first breach is reported).
            last_boundary = max(l["index"] for l in c["labels"] if l.get("index") is not None) \
                if any(l.get("index") is not None for l in c["labels"]) else None
            if last_boundary is not None:
                assert not any(_breaches(bars[j], w) for j in range(last_boundary + 1, by["bar_index"]))
            checked += 1
    assert checked >= 5


def test_rulebook_versions_unchanged():
    one = (RULEBOOK_DIR / "rulebook_1.0.0-proposed.json").read_bytes()
    assert hashlib.sha256(one).hexdigest().startswith("fd09f92d")
    nxt = json.loads((RULEBOOK_DIR / "rulebook_1.1.0-proposed.json").read_text(encoding="utf-8"))
    assert nxt.get("status") == "DESIGN_FOR_REVIEW"
