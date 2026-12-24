"""
SYNTHETIC market paths for engine tests (labelled synthetic everywhere).

A nested Elliott-like path: motive legs subdivide into five, corrective legs
into a three (zigzag shape), recursively. Bars interpolate the turning
points with deterministic small wicks. This exercises mathematics only; it
is not market data and proves nothing about trading performance.
"""

from __future__ import annotations

import random
from typing import List, Sequence, Tuple

from services.elliott_wave.records import Bar

IMPULSE_SHAPE = (0.0, 0.30, 0.18, 0.78, 0.62, 1.0)   # 1-2-3-4-5 as fractions of the move
ZIGZAG_SHAPE = (0.0, 0.60, 0.42, 1.0)                # A-B-C


def _subdivide(a: float, b: float, motive: bool, depth: int) -> List[float]:
    shape = IMPULSE_SHAPE if motive else ZIGZAG_SHAPE
    pts = [a + (b - a) * f for f in shape]
    if depth <= 1:
        return pts
    out = [pts[0]]
    kinds = (True, False, True, False, True) if motive else (True, False, True)
    for (x, y), k in zip(zip(pts, pts[1:]), kinds):
        out.extend(_subdivide(x, y, k, depth - 1)[1:])
    return out


def nested_impulse(start: float = 100.0, end: float = 200.0, depth: int = 2) -> List[float]:
    return _subdivide(start, end, True, depth)


def bars_through(points: Sequence[float], bars_per_leg: int = 5, start_time: int = 1_700_000_000, step: int = 3600,
                 warmup: int = 30, wick: float = 0.08, seed: int = 1, tick: float = 0.01) -> List[Bar]:
    rng = random.Random(seed)
    closes: List[float] = [points[0]] * warmup
    for a, b in zip(points, points[1:]):
        for k in range(1, bars_per_leg + 1):
            closes.append(a + (b - a) * k / bars_per_leg)
    bars = []
    prev = closes[0]
    for i, c in enumerate(closes):
        o = prev
        hi = max(o, c) + wick * rng.random()
        lo = min(o, c) - wick * rng.random()
        q = lambda x: round(round(x / tick) * tick, 10)  # noqa: E731
        bars.append(Bar(index=i, time=start_time + i * step, open=q(o), high=q(hi), low=q(lo), close=q(c),
                        tick_volume=100, available_at=start_time + (i + 1) * step))
        prev = c
    return bars
