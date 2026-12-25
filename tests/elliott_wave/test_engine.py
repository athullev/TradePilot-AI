"""Engine, counting, trajectories and multi-timeframe joins (SYNTHETIC)."""

import ast
import pathlib

import pytest

from services.elliott_wave import multi_timeframe, trajectory
from services.elliott_wave.counting import BarIndex, Counter, SearchBudget, profile_specs
from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec
from services.elliott_wave.manifest import verify_rulebook
from services.elliott_wave.records import Bar, Pivot, PivotKind, PivotStatus, StreamKey

from synthetic import bars_through, nested_impulse

KEY = StreamKey("SYN", "SYN1", "H1")
SPEC = InstrumentSpec("SYN1", 0.01, 0.01, 2)


@pytest.fixture(scope="module")
def bars():
    return bars_through(nested_impulse(100, 200, 2) + [170, 185, 150], bars_per_leg=6)


@pytest.fixture(scope="module")
def snap(bars):
    return AnalysisEngine().analyse(KEY, SPEC, bars, timeframe_seconds=3600)


def test_rulebook_consistency():
    assert verify_rulebook() == []


def test_snapshot_contract(snap):
    assert snap["mode"] == "ANALYSIS_ONLY" and snap["source_kind"] == "SYNTHETIC_TEST"
    assert set(snap["profiles"]) == {"CLASSIC_PROFILE", "MODERN_PROFILE"}
    for p in snap["profiles"].values():
        assert p["status"] in ("INSUFFICIENT_DATA", "NO_VALID_COUNT", "UNCERTAIN", "VIABLE", "DOMINANT")
        assert len(p["alternates"]) <= 2
        assert "probability" not in str(p).lower().replace("not a probability", "").replace("not probabilities", "")
    assert snap["comparison"]["note"].startswith("Profile-local primaries only")
    assert "combined_primary" not in snap


def test_determinism_same_input_same_hash(bars, snap):
    again = AnalysisEngine().analyse(KEY, SPEC, bars, timeframe_seconds=3600)
    assert again["output_hash"] == snap["output_hash"]


def test_profile_order_independence(bars):
    from services.elliott_wave.engine import EngineConfig

    a = AnalysisEngine(EngineConfig(profiles=("CLASSIC_PROFILE", "MODERN_PROFILE"))).analyse(KEY, SPEC, bars)
    b = AnalysisEngine(EngineConfig(profiles=("MODERN_PROFILE", "CLASSIC_PROFILE"))).analyse(KEY, SPEC, bars)
    for name in ("CLASSIC_PROFILE", "MODERN_PROFILE"):
        assert a["profiles"][name]["primary"] == b["profiles"][name]["primary"]
        assert a["profiles"][name]["alternates"] == b["profiles"][name]["alternates"]
    c = AnalysisEngine(EngineConfig(profiles=("CLASSIC_PROFILE",))).analyse(KEY, SPEC, bars)
    assert c["profiles"]["CLASSIC_PROFILE"]["primary"] == a["profiles"]["CLASSIC_PROFILE"]["primary"]


def test_as_of_cut_equals_truncated_input(bars):
    eng = AnalysisEngine()
    for cut in (60, 110, 150):
        as_of = bars[cut - 1].available_at
        a = eng.analyse(KEY, SPEC, bars, as_of=as_of)
        b = eng.analyse(KEY, SPEC, bars[:cut], as_of=as_of)
        assert a["output_hash"] == b["output_hash"]
        assert a["watermark_index"] == cut - 1
        for p in a["profiles"].values():
            for c in ([p["primary"]] if p["primary"] else []) + p["alternates"]:
                assert c["knowledge_index"] <= a["watermark_index"]


def test_insufficient_data_short_history():
    short = bars_through([100, 101], bars_per_leg=3, warmup=5)
    s = AnalysisEngine().analyse(KEY, SPEC, short)
    assert all(p["status"] == "INSUFFICIENT_DATA" and p["primary"] is None for p in s["profiles"].values())


def test_forming_bar_is_preview_only(bars):
    eng = AnalysisEngine()
    base = eng.analyse(KEY, SPEC, bars)
    forming = Bar(index=len(bars), time=bars[-1].time + 3600, open=150, high=260, low=149, close=255, final=False)
    with_preview = eng.analyse(KEY, SPEC, bars, forming=forming)
    assert with_preview["profiles"] == base["profiles"]
    assert any(v["preview"] for v in with_preview["scales"].values())


def test_unknown_source_kind_rejected(bars):
    with pytest.raises(ValueError):
        AnalysisEngine().analyse(KEY, SPEC, bars, source_kind="LIVE_GUESS")


def test_scenarios_have_zones_horizon_and_invalidation(snap):
    for p in snap["profiles"].values():
        for s in p["scenarios"]:
            assert s["status"] in trajectory.STATUSES
            assert s["role"] in ("PRIMARY", "ALTERNATE_1", "ALTERNATE_2")
            for step in s["path"]:
                assert step["horizon"].get("time_basis") in (None, "TRADING_BAR_COUNT")
                for z in step["zones"]:
                    assert float(z["low"]) <= float(z["target_raw"]) <= float(z["high"])
            assert "probability" not in s


def test_outcome_never_scored_before_horizon():
    scen = {"anchor": {"index": 10}, "invalidation": [{"rule_id": "ORIGIN2", "level": 90.0, "side": "below",
                                                      "comparator": "strict"}],
            "path": [{"zones": [{"evidence_id": "F03:1", "low": "119", "high": "121"}],
                      "horizon": {"index_min": 12, "index_max": 20}}]}
    early = [{"index": i, "high": 120.5, "low": 118, "close": 120} for i in range(11, 15)]
    assert trajectory.evaluate_outcome(scen, early)["state"] == "PENDING_HORIZON"
    full = [{"index": i, "high": 120.5, "low": 118, "close": 120} for i in range(11, 22)]
    out = trajectory.evaluate_outcome(scen, full)
    assert out["state"] == "MATURED" and out["target_touch"] and out["target_close"] and not out["invalidated"]
    broken = [{"index": 11, "high": 100, "low": 89, "close": 95}]
    assert trajectory.evaluate_outcome(scen, broken)["invalidated"] is True


def test_exhaustive_oracle_agrees_with_budgeted_search_on_short_chain():
    bars = bars_through([100, 110, 105, 125, 117, 132, 120, 128], bars_per_leg=4, warmup=20)
    idx = BarIndex(bars, 0.01)
    pts = [100, 110, 105, 125, 117, 132, 120, 128]
    pivots = []
    for i, p in enumerate(pts):
        k = PivotKind.LOW if i % 2 == 0 else PivotKind.HIGH
        bi = 20 + 4 * i - 1 if i else 19
        pivots.append(Pivot(id=f"p{i}", kind=k, index=bi, price_ticks=int(round(p * 100)), known_at_index=bi + 1,
                            status=PivotStatus.CONFIRMED, scale="S2", method="TEST", threshold_ticks=100))
    spec = profile_specs()["CLASSIC_PROFILE"]
    unlimited = Counter(spec, "s", idx, SearchBudget(lookback=10_000)).run_scale("S2", pivots, None)
    capped = Counter(spec, "s", idx, SearchBudget(lookback=10_000, max_pivots=300)).run_scale("S2", pivots, None)
    ids = lambda r: sorted(c["id"] for c in r["candidates"])  # noqa: E731
    assert ids(unlimited) == ids(capped) and not unlimited["stats"]["search_limited"]
    tight = Counter(spec, "s", idx, SearchBudget(lookback=0)).run_scale("S2", pivots, None)
    assert tight["stats"]["search_limited"] and set(ids(tight)) <= set(ids(unlimited))


def test_watcher_invalidates_developing_prefix():
    # 0-1-2 prefix (wave 3 developing), then price breaks below the origin.
    pts = [100, 110, 105]
    bars = bars_through(pts + [99], bars_per_leg=4, warmup=20)
    idx = BarIndex(bars, 0.01)
    pivots = [Pivot("a", PivotKind.LOW, 19, 10000, 20, PivotStatus.CONFIRMED, "S2", "T", 100),
              Pivot("b", PivotKind.HIGH, 23, 11000, 24, PivotStatus.CONFIRMED, "S2", "T", 100),
              Pivot("c", PivotKind.LOW, 27, 10500, 28, PivotStatus.CONFIRMED, "S2", "T", 100)]
    r = Counter(profile_specs()["CLASSIC_PROFILE"], "s", idx).run_scale("S2", pivots, None)
    c01 = next(c for c in r["candidates"] if c["template"] == "C01")
    assert c01["lifecycle"] == "INVALIDATED" and c01["invalidated_by"]["rule_id"] == "ORIGIN2"


# ---------------------------------------------------------------- multi-timeframe (C6)

def test_c6_delayed_hourly_close_is_not_visible_early():
    h1_snapshots = [
        {"snapshot_id": "h09", "knowledge_time": 36000 + 3, "source_end": 32400},       # 09:00 bar, known 10:00:03
        {"snapshot_id": "h10", "knowledge_time": 39600 + 3, "source_end": 36000},       # 10:00 bar, known 11:00:03
    ]
    assert multi_timeframe.select_asof(h1_snapshots, 38220)["snapshot_id"] == "h09"   # 10:37
    assert multi_timeframe.select_asof(h1_snapshots, 39601)["snapshot_id"] == "h09"   # 11:00:01
    assert multi_timeframe.select_asof(h1_snapshots, 39603)["snapshot_id"] == "h10"   # 11:00:03
    assert multi_timeframe.select_asof(h1_snapshots, 30000) is None


def _cand(prices, times, labels, expected=None, cid="c"):
    lab = [{"label": l, "price": p, "time": t, "pivot_id": f"{cid}{i}", "index": i}
           for i, (l, p, t) in enumerate(zip(labels, prices, times))]
    return {"id": cid, "labels": lab, "direction_first_leg": "UP" if prices[1] > prices[0] else "DOWN",
            "stage": len(prices) - 1, "expected_legs": expected or len(prices) - 1,
            "next_labels": [], "template": "C01", "name": "Impulse", "scale": "S2"}


def test_link_falling_wave2_agrees_with_rising_parent_and_conflict():
    parent = _cand([100, 120, 110, 140], [0, 3600, 7200, 10800], ["0", "1", "2", "3"], expected=5, cid="P")
    parent["next_labels"] = ["4", "5"]
    higher = {"profiles": {"CLASSIC_PROFILE": {"primary": parent}}, "source_end": 14400}
    down_child = _cand([120, 112, 116, 110], [3700, 4500, 5400, 7000], ["0", "A", "B", "C"], cid="L")
    lower = {"profiles": {"CLASSIC_PROFILE": {"primary": down_child}}}
    assert multi_timeframe.link(higher, lower, "H1", "CLASSIC_PROFILE")["state"] == "ALIGNED"
    up_child = _cand([120, 126, 123, 128], [3700, 4500, 5400, 7000], ["0", "A", "B", "C"], cid="U")
    assert multi_timeframe.link(higher, {"profiles": {"CLASSIC_PROFILE": {"primary": up_child}}},
                                "H1", "CLASSIC_PROFILE")["state"] == "CONFLICT"
    # Inside the parent pivot's candle without a matching extreme: ambiguous, left unlinked.
    odd = _cand([110, 118, 114, 119], [3700, 4500, 5400, 7000], ["0", "A", "B", "C"], cid="O")
    assert multi_timeframe.link(higher, {"profiles": {"CLASSIC_PROFILE": {"primary": odd}}},
                                "H1", "CLASSIC_PROFILE")["state"] == "UNKNOWN"
    assert multi_timeframe.link(None, lower, "H1", "CLASSIC_PROFILE")["state"] == "NOT_AVAILABLE"


def test_matrix_marks_missing_frames_unavailable(snap):
    rows = multi_timeframe.matrix({"H1": snap}, "CLASSIC_PROFILE", now=snap["source_end"])
    assert len(rows) == 9
    assert next(r for r in rows if r["timeframe"] == "D1")["state"] == "NOT_AVAILABLE"
    assert next(r for r in rows if r["timeframe"] == "H1")["state"] != "NOT_AVAILABLE"


def test_matrix_does_not_judge_staleness_on_broker_clock(snap):
    """Spec E3 / DEF-MTF-FRESH: bar times on the broker-server clock (unknown UTC offset) must not
    be compared with the host UTC clock, so staleness is UNKNOWN (None), never fresh or stale."""
    hour = 3600
    for basis in ("BROKER_SERVER_CLOCK", "UNKNOWN", None):
        s = dict(snap, time_basis=basis)
        for now in (snap["source_end"], snap["source_end"] + 100 * hour):
            row = next(r for r in multi_timeframe.matrix({"H1": s}, "CLASSIC_PROFILE", now=now) if r["timeframe"] == "H1")
            assert row["stale"] is None and row["freshness"] == "UNKNOWN_OFFSET"
    utc = dict(snap, time_basis="UTC")
    fresh = next(r for r in multi_timeframe.matrix({"H1": utc}, "CLASSIC_PROFILE", now=snap["source_end"]) if r["timeframe"] == "H1")
    old = next(r for r in multi_timeframe.matrix({"H1": utc}, "CLASSIC_PROFILE", now=snap["source_end"] + 100 * hour) if r["timeframe"] == "H1")
    assert (fresh["stale"], fresh["freshness"]) == (False, "FRESH")
    assert (old["stale"], old["freshness"]) == (True, "STALE")


# ---------------------------------------------------------------- dependency rule

PURE = ["records", "numeric", "market_structure", "counting", "fibonacci", "channeling", "ranking",
        "multi_timeframe", "trajectory", "signals", "backtesting", "engine", "explain", "manifest",
        "patterns/geometry", "patterns/predicates", "patterns/template", "patterns/validator", "patterns/leaf",
        "patterns/classic", "patterns/modern"]
FORBIDDEN = ("MetaTrader5", "sqlite3", "fastapi", "starlette", "services.mt5", "services.execution",
             "services.strategy", "services.amt", "services.trading", "services.notification", "services.risk")


@pytest.mark.parametrize("module", PURE)
def test_numerical_core_imports_no_terminal_db_web_or_execution(module):
    root = pathlib.Path(__file__).resolve().parents[2] / "backend" / "services" / "elliott_wave"
    tree = ast.parse((root / f"{module}.py").read_text(encoding="utf-8"))
    names = [n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    names += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [n for n in names if n.startswith(FORBIDDEN)], names
