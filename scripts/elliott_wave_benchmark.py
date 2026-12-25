"""
Elliott Wave engine benchmark (SYNTHETIC data only; no MT5, no database).

    python scripts/elliott_wave_benchmark.py [--streams 20] [--bars 300 600 1200]

Measures per-stream analysis time for nested synthetic paths at several
history lengths and projects a full-universe pass for a given symbol count.
The projection excludes terminal fetch time, which must be measured on the
real terminal (see docs/elliott-wave/release-assessment.md).
"""

from __future__ import annotations

import argparse
import json
import pathlib
import random
import statistics
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "tests" / "elliott_wave")]

from services.elliott_wave.engine import AnalysisEngine, InstrumentSpec  # noqa: E402
from services.elliott_wave.records import StreamKey  # noqa: E402
from synthetic import bars_through, nested_impulse  # noqa: E402


def path_for(seed: int, n_bars: int):
    rng = random.Random(seed)
    pts = [100.0]
    while len(pts) * 6 < n_bars:
        leg = nested_impulse(pts[-1], pts[-1] * (1 + rng.uniform(-0.3, 0.3)), 2)
        pts.extend(leg[1:])
    return pts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--streams", type=int, default=20)
    ap.add_argument("--bars", type=int, nargs="+", default=[300, 600, 1200])
    ap.add_argument("--universe", type=int, default=13087, help="symbol count for the projection")
    ap.add_argument("--timeframes", type=int, default=3)
    args = ap.parse_args()
    eng = AnalysisEngine()
    report = {"data": "SYNTHETIC_TEST", "python": sys.version.split()[0], "results": []}
    for n in args.bars:
        times = []
        for s in range(args.streams):
            bars = bars_through(path_for(s, n), bars_per_leg=6, seed=s)[-n:]
            t0 = time.perf_counter()
            eng.analyse(StreamKey("BENCH", f"S{s}", "H1"), InstrumentSpec(f"S{s}", 0.01), bars, timeframe_seconds=3600)
            times.append(time.perf_counter() - t0)
        times.sort()
        p95 = times[min(len(times) - 1, int(0.95 * len(times)))]
        row = {"bars": n, "streams": len(times), "mean_s": round(statistics.mean(times), 3),
               "p50_s": round(statistics.median(times), 3), "p95_s": round(p95, 3), "max_s": round(times[-1], 3),
               "projected_universe_pass_hours_compute_only":
                   round(statistics.mean(times) * args.universe * args.timeframes / 3600, 2)}
        report["results"].append(row)
        print(json.dumps(row))
    print(json.dumps({"note": "Compute only, single thread; excludes MT5 fetch and persistence. Not a trading metric."}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
