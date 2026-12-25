"""F-T01 / F-T02 / F-T03 Modern fixtures and profile isolation (SYNTHETIC)."""

import ast
import pathlib

import pytest

from services.elliott_wave.patterns import classic, modern
from services.elliott_wave.patterns.geometry import Geometry, stub_child
from services.elliott_wave.patterns.validator import evaluate
from services.elliott_wave.records import Certainty, Decision

REG, PRED = modern.REGISTRY, modern.PREDICATES
KIND = {"I": "I", "R": "R", "R3": "R", "I5": "I"}
LEGS = {"R3": 3, "I5": 5}


def run(tid, prices, role=None, children=None, mirror=False, tick=1.0, registry=REG, predicates=PRED):
    t = registry[tid]
    if children is None:
        children = [stub_child(k, KIND.get(k, "R"), LEGS.get(k)) for k in t.children][: len(prices) - 1]
    g = Geometry.from_prices(prices, t.n_legs, role=role, children=children, tick=tick)
    if mirror:
        g = g.mirrored(about=500)
    return evaluate(t, g, predicates)


both = pytest.mark.parametrize("mirror", [False, True])


@both
def test_m01_deep_fourth(mirror):
    assert not run("M01", [100, 110, 105, 135, 117, 145], role="1", mirror=mirror).rejected
    assert run("M01", [100, 110, 105, 135, 117, 145], role="3", mirror=mirror).rejected
    assert run("M01", [100, 110, 105, 135, 116, 145], role="1", mirror=mirror).decision_of("DEEP4") == Decision.FAIL


def test_m01_exact_edges_and_grid():
    assert run("M01", [100, 120, 110, 310, 207, 330], role="1").decision_of("DEEP4") == Decision.PASS  # 51.5%
    assert run("M01", [100, 120, 110, 310, 206.8, 330], role="1", tick=0.1).decision_of("DEEP4") == Decision.PASS
    assert run("M01", [100, 120, 110, 310, 186, 330], role="1").decision_of("DEEP4") == Decision.PASS  # 62%
    assert run("M01", [100, 120, 110, 310, 207.1, 330], role="1", tick=0.1).decision_of("DEEP4") == Decision.FAIL
    assert run("M01", [100, 120, 110, 310, 185.9, 330], role="1", tick=0.1).decision_of("DEEP4") == Decision.FAIL


def test_c01_does_not_acquire_m01_limits():
    ev = run("C01", [100, 120, 110, 310, 250, 330], registry=classic.REGISTRY, predicates=classic.PREDICATES,
             children=[stub_child(k, KIND[k]) for k in classic.REGISTRY["C01"].children])
    assert not ev.rejected and "DEEP4" not in [f.rule_id for f in ev.findings]


@both
def test_m02_zigzagflat_split(mirror):
    assert not run("M02", [100, 120, 105, 130], mirror=mirror).rejected
    assert run("M02", [100, 120, 110, 130], mirror=mirror).decision_of("BDEEP") == Decision.FAIL
    assert run("M02", [100, 120, 105, 120], mirror=mirror).decision_of("CBEYOND") == Decision.FAIL


def test_m02_and_c08_split_exactly_at_618():
    cz = lambda p: run("C08", p, registry=classic.REGISTRY, predicates=classic.PREDICATES,  # noqa: E731
                       children=[stub_child(k, KIND[k]) for k in ("I", "R", "I")])
    assert not cz([100, 1100, 482, 1200]).rejected and run("M02", [100, 1100, 482, 1200]).rejected
    assert cz([100, 1100, 481, 1200]).rejected and not run("M02", [100, 1100, 481, 1200]).rejected
    assert not cz([100, 1100, 483, 1200]).rejected and run("M02", [100, 1100, 483, 1200]).rejected
    # No Classic validator accepts the deep B.
    assert cz([100, 120, 105, 130]).rejected


@both
def test_m03_running_zigzag(mirror):
    assert not run("M03", [100, 120, 110, 117], mirror=mirror).rejected
    assert not run("M03", [100, 120, 110, 120], mirror=mirror).rejected
    assert run("M03", [100, 120, 110, 121], mirror=mirror).rejected
    kids = [stub_child("I", "R", 3), stub_child("R", "R"), stub_child("I", "I")]
    assert run("M03", [100, 120, 110, 117], children=kids, mirror=mirror).rejected


@both
def test_m04_failed_flat(mirror):
    assert not run("M04", [100, 120, 100, 114], mirror=mirror).rejected
    assert run("M04", [100, 120, 100, 120], mirror=mirror).decision_of("CBEFORE") == Decision.FAIL
    assert run("M04", [100, 120, 111, 114], mirror=mirror).decision_of("BMIN") == Decision.FAIL


@both
def test_m05_both_denominators_reported(mirror):
    ev = run("M05", [100, 120, 85, 102], mirror=mirror)
    assert ev.decision_of("MOD60") == Decision.DISPUTED and ev.certainty == Certainty.DISPUTED
    mod = next(f for f in ev.findings if f.rule_id == "MOD60")
    assert mod.observed["over_60pct_of_A"] is True and mod.observed["over_60pct_of_B"] is False
    assert run("M05", [100, 120, 85, 120], mirror=mirror).decision_of("CBEFORE") == Decision.FAIL
    assert run("M05", [100, 120, 85, 108], mirror=mirror).decision_of("MOD60") == Decision.PASS


def test_m06_m07_slopes():
    ev = run("M06", [100, 120, 104, 118, 111, 116], role="B")
    assert ev.decision_of("UP") == Decision.PASS
    up = next(f for f in ev.findings if f.rule_id == "UP")
    assert up.observed["m_AC_ticks_per_bar"] == "-1" and up.observed["m_BD_ticks_per_bar"] == "7/2"
    assert up.observed["mid_slope"] == "5/4"
    ev = run("M07", [100, 80, 96, 82, 89, 84], role="4")
    assert ev.decision_of("DOWN") == Decision.PASS
    assert next(f for f in ev.findings if f.rule_id == "DOWN").observed["mid_slope"] == "-5/4"
    assert run("M06", [100, 80, 96, 82, 89, 84], role="4").decision_of("UP") == Decision.FAIL
    assert run("M07", [100, 80, 96, 82, 89, 84], role="A").decision_of("TRI") == Decision.FAIL


def test_m06_level_midline_fails():
    ev = run("M06", [100, 120, 104, 118, 106, 116], role="B")
    assert ev.decision_of("UP") == Decision.FAIL


def test_reference_bases_are_not_discoveries():
    named = [t for t in REG.values() if t.top_level]
    assert sorted(t.id for t in named) == ["M01", "M02", "M03", "M04", "M05", "M06", "M07"]
    assert all(t.profile == "MODERN_PROFILE" for t in REG.values())


def test_modern_module_never_imports_classic():
    source = pathlib.Path(modern.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    imported = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    imported += [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not any("classic" in (m or "") for m in imported)
    assert "classic" not in source.split('"""', 2)[2].replace("Classic", "")


def test_classic_has_no_modern_templates_and_c20_cannot_leak():
    assert not any(tid.startswith("M") for tid in classic.REGISTRY)
    assert "C20" not in REG and "MOD60" not in classic.PREDICATES and "DEEP4" not in classic.PREDICATES
