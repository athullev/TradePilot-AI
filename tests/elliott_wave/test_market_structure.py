"""F-T04 minimal OHLC witness, D2 threshold arithmetic, causality (SYNTHETIC)."""

import math
import random

import pytest

from services.elliott_wave.market_structure import (
    DetectorConfig, FractalDetector, ReversalDetector, WilderATR, fractal_chain, threshold_ticks,
    volatility_regime,
)
from services.elliott_wave.records import Bar, PivotKind

BASE = 1_700_000_000  # synthetic epoch (10:00 UTC stand-in)


def bars_from(ohlc, start=BASE, step=60, available=None):
    out = []
    for i, (o, h, l, c) in enumerate(ohlc):
        avail = (available or {}).get(i, start + (i + 1) * step)
        out.append(Bar(index=i, time=start + i * step, open=o, high=h, low=l, close=c, available_at=avail))
    return out


FT04 = [(8, 10, 7, 9), (9, 12, 8, 11), (11, 15, 9, 13), (13, 14, 10, 11), (11, 13, 8, 9)]


def test_ft04_fractal_confirms_only_after_both_right_bars():
    det = FractalDetector("S", tick=1, left=2, right=2)
    bars = bars_from(FT04)
    for bar in bars[:4]:
        assert det.advance(bar) == []           # at 10:04 only one right bar is final
    found = det.advance(bars[4])                 # at 10:05 both are final
    assert len(found) == 1 and found[0].kind == PivotKind.HIGH and found[0].price_ticks == 15
    assert found[0].index == 2 and found[0].confirmed_time == BASE + 5 * 60


def test_ft04_delayed_last_bar_confirms_later():
    det = FractalDetector("S", tick=1)
    bars = bars_from(FT04, available={4: BASE + 6 * 60 + 10})
    for bar in bars:
        found = det.advance(bar)
    assert found[0].confirmed_time == BASE + 6 * 60 + 10


def test_ft04_higher_right_bar_prevents_confirmation():
    det = FractalDetector("S", tick=1)
    ohlc = FT04[:4] + [(11, 16, 8, 9)]
    for bar in bars_from(ohlc):
        assert all(p.index != 2 for p in det.advance(bar))


def test_ft04_confirmed_pivot_is_byte_identical_after_new_high():
    det = FractalDetector("S", tick=1)
    for bar in bars_from(FT04):
        det.advance(bar)
    before = repr(det.observations[0])
    more = bars_from(FT04 + [(9, 10, 8, 9), (9, 20, 9, 19), (19, 19, 15, 16), (16, 17, 14, 15)])
    for bar in more[5:]:
        det.advance(bar)
    assert repr(det.observations[0]) == before


def test_fractal_rejects_simultaneous_high_and_low_on_one_candle():
    det = FractalDetector("S", tick=1, left=1, right=1)
    for bar in bars_from([(5, 6, 4, 5), (5, 9, 1, 5), (5, 6, 4, 5)]):
        det.advance(bar)
    assert det.observations == [] and det.log[0]["event"] == "SIMULTANEOUS_HIGH_LOW_REJECTED"


def test_fractal_equal_highs_choose_earliest():
    det = FractalDetector("S", tick=1, left=1, right=2)
    for bar in bars_from([(1, 2, 1, 1), (1, 5, 1, 1), (1, 5, 1, 1), (1, 3, 1, 1), (1, 2, 1, 1)]):
        det.advance(bar)
    highs = [p for p in det.observations if p.kind == PivotKind.HIGH]
    assert [p.index for p in highs] == [1]


def test_fractal_chain_forks_on_more_extreme_same_side():
    det = FractalDetector("S", tick=1, left=1, right=1)
    seq = [(5, 6, 5, 5), (5, 10, 5, 9), (9, 9, 3, 4), (4, 7, 4, 6), (6, 12, 6, 11), (11, 11, 2, 3), (3, 4, 1, 2)]
    for bar in bars_from(seq):
        det.advance(bar)
    chain = fractal_chain(det.observations)
    assert chain["active"]


# ---------------------------------------------------------------- thresholds (D2)

def test_d2_worked_example_threshold():
    cfg = DetectorConfig(atr_multiplier=1.5, price_fraction=0.002, point_count=30, min_ticks=2)
    h = 0.05
    # A=2.0 -> 40 ticks; b*|P| = 0.20 -> 4 ticks; c*u = 0.30 -> 6 ticks (u=0.01 => 0.2 ticks per point)
    t = threshold_ticks(cfg, atr_ticks=2.0 / h, price_ticks=int(100 / h), point_in_ticks=0.01 / h)
    assert t * h == pytest.approx(3.00)


def test_threshold_requires_warmup_and_min_ticks():
    cfg = DetectorConfig(atr_multiplier=1.0, min_ticks=5)
    assert threshold_ticks(cfg, None, 100) is None
    assert threshold_ticks(cfg, 0.4, 100) == 5


def test_config_rejects_invalid_values():
    with pytest.raises(ValueError):
        DetectorConfig(min_ticks=0)
    with pytest.raises(ValueError):
        DetectorConfig(method="MAGIC")
    with pytest.raises(ValueError):
        DetectorConfig(atr_multiplier=0, price_fraction=0, point_count=0)


def test_wilder_atr_seed_and_recursion():
    atr = WilderATR(3)
    values = [atr.update(h, l, c) for h, l, c in [(10, 8, 9), (11, 9, 10), (12, 10, 11), (13, 11, 12), (14, 10, 11)]]
    assert values[:3] == [None, None, None]
    assert values[3] == pytest.approx(2.0)
    assert values[4] == pytest.approx((2 * 2.0 + 4) / 3)


def test_volatility_regime_clip_and_warmup():
    assert volatility_regime([1.0] * 10, window=50) is None
    assert volatility_regime([1.0] * 50 + [10.0], window=50) == 2.0
    assert volatility_regime([1.0] * 50 + [0.1], window=50) == 0.5


# ---------------------------------------------------------------- reversal detector

def zigzag_bars(points, bars_per_leg=6, start_index=0, noise=0.0, seed=0):
    """Piecewise-linear synthetic path through ``points`` with small wicks."""
    rng = random.Random(seed)
    closes = []
    for a, b in zip(points, points[1:]):
        for k in range(bars_per_leg):
            closes.append(a + (b - a) * (k + 1) / bars_per_leg)
    ohlc, prev = [], points[0]
    for c in closes:
        jitter = rng.uniform(-noise, noise) if noise else 0.0
        o, cc = prev, c + jitter
        ohlc.append((round(o, 2), round(max(o, cc) + 0.05, 2), round(min(o, cc) - 0.05, 2), round(cc, 2)))
        prev = cc
    return bars_from(ohlc)


def warm(n=20, price=100.0):
    return [(price, price + 0.5, price - 0.5, price)] * n


def test_reversal_detector_confirms_alternating_pivots_causally():
    path = [100, 110, 105, 125, 117, 132, 120]
    bars = bars_from(warm(20) + [(b.open, b.high, b.low, b.close) for b in zigzag_bars(path)])
    det = ReversalDetector(DetectorConfig(scale="S1", atr_multiplier=2.0, min_bars=2), "T", tick=0.01)
    for bar in bars:
        events = det.advance(bar)
        for e in events:
            if e["type"] == "PIVOT_CONFIRMED":
                assert e["pivot"].known_at_index > e["pivot"].index  # never on the extreme bar itself
    kinds = [p.kind for p in det.pivots]
    assert all(a != b for a, b in zip(kinds, kinds[1:]))
    prices = [round(p.price_ticks * 0.01, 2) for p in det.pivots]
    assert any(abs(p - 110.05) < 0.2 for p in prices) and any(abs(p - 125.05) < 0.2 for p in prices)


def test_prefix_equivalence_confirmed_pivots_are_append_only():
    path = [100, 112, 104, 130, 118, 140, 122, 128, 110]
    raw = warm(20) + [(b.open, b.high, b.low, b.close) for b in zigzag_bars(path, noise=0.4, seed=3)]
    bars = bars_from(raw)
    cfg = DetectorConfig(scale="S1", atr_multiplier=2.0)
    full = ReversalDetector(cfg, "T", tick=0.01)
    for bar in bars:
        full.advance(bar)
    for cut in range(5, len(bars), 3):
        fresh = ReversalDetector(cfg, "T", tick=0.01)
        for bar in bars[:cut]:
            fresh.advance(bar)
        assert fresh.pivots == full.pivots[: len(fresh.pivots)]
        assert all(p.known_at_index < cut for p in fresh.pivots)


def test_checkpoint_restore_reproduces_state():
    path = [100, 112, 104, 130, 118, 140]
    bars = bars_from(warm(20) + [(b.open, b.high, b.low, b.close) for b in zigzag_bars(path)])
    cfg = DetectorConfig(atr_multiplier=2.0)
    a = ReversalDetector(cfg, "T", tick=0.01)
    for bar in bars[:30]:
        a.advance(bar)
    cp = a.checkpoint()
    b = ReversalDetector(cfg, "T", tick=0.01)
    b.restore(cp)
    for bar in bars[30:]:
        a.advance(bar)
        b.advance(bar)
    assert a.pivots == b.pivots


def test_future_randomisation_never_changes_earlier_output():
    path = [100, 112, 104, 130, 118, 140]
    base = warm(20) + [(b.open, b.high, b.low, b.close) for b in zigzag_bars(path)]
    cfg = DetectorConfig(atr_multiplier=2.0)
    cut = 40
    ref = ReversalDetector(cfg, "T", tick=0.01)
    for bar in bars_from(base[:cut]):
        ref.advance(bar)
    rng = random.Random(7)
    for _ in range(5):
        future = [(p, p + rng.uniform(0, 5), p - rng.uniform(0, 5), p + rng.uniform(-4, 4))
                  for p in [rng.uniform(80, 160) for _ in range(20)]]
        future = [(round(o, 2), round(max(h, o, c), 2), round(min(l, o, c), 2), round(c, 2)) for o, h, l, c in future]
        det = ReversalDetector(cfg, "T", tick=0.01)
        bars = bars_from(base[:cut] + future)
        for bar in bars:
            det.advance(bar)
        early = [p for p in det.pivots if p.known_at_index < cut]
        assert early == ref.pivots


def test_forming_bar_rejected_by_advance_and_preview_is_disposable():
    bars = bars_from(warm(20) + [(100, 101, 99, 100.5)] * 3)
    det = ReversalDetector(DetectorConfig(atr_multiplier=1.0), "T", tick=0.01)
    for bar in bars:
        det.advance(bar)
    forming = Bar(index=len(bars), time=0, open=100, high=130, low=99, close=129, final=False)
    with pytest.raises(ValueError):
        det.advance(forming)
    before = det.checkpoint()["state"].__dict__.copy()
    det.preview(forming)
    assert det.checkpoint()["state"].__dict__ == before


def test_non_contiguous_bars_rejected():
    det = ReversalDetector(DetectorConfig(), "T", tick=0.01)
    det.advance(Bar(index=0, time=0, open=1, high=1, low=1, close=1))
    with pytest.raises(ValueError):
        det.advance(Bar(index=2, time=0, open=1, high=1, low=1, close=1))


def test_hybrid_waits_for_fractal_right_bars():
    path = [100, 110, 105, 125, 117, 132]
    bars = bars_from(warm(20) + [(b.open, b.high, b.low, b.close) for b in zigzag_bars(path)])
    rev = ReversalDetector(DetectorConfig(method="REVERSAL", atr_multiplier=1.0), "T", tick=0.01)
    hyb = ReversalDetector(DetectorConfig(method="HYBRID", atr_multiplier=1.0, fractal_right=3), "T", tick=0.01)
    for bar in bars:
        rev.advance(bar)
        hyb.advance(bar)
    for p in hyb.pivots:
        assert p.known_at_index >= p.index + 3
