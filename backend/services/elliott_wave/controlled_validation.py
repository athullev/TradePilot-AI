"""
Controlled real-market validation (Phase 8): bounded, read-only, live-candle observation.

Run ONLY against a DEDICATED terminal that cannot trade. It refuses, before any market-data
request, unless every gate holds:

  1. ``--i-confirm-dedicated-read-only-terminal`` is given (the operator confirms: not the shared
     terminal; logged in with an investor (read-only) password or a terminal with no trading).
  2. ``terminal_info().trade_allowed`` is False (Algo Trading disabled). The tool never changes it.
  3. The broker clock is configured (``TRADEPILOT_MT5_SERVER_TZ`` or
     ``TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS``); otherwise freshness cannot be judged live.
  4. Bounds: at most 10 symbols, 3 timeframes (M1/M5/M15 only), 60 minutes, poll interval >= 30 s.
  5. Each symbol must already be visible in Market Watch; hidden symbols are skipped with no
     history request (nothing is selected).

A stream is LIVE_CANDLE_VERIFIED only if at least two completed-bar advances are observed, each at
the expected bar boundary (within one poll interval plus a grace period), with freshness LIVE. A
closed market, a holiday, or a quote that does not advance gives NOT_A_LIVE_TEST, never a pass.

    python -m services.elliott_wave.controlled_validation --symbols EURUSD,XAUUSD --timeframes M1,M5 \
        --minutes 20 --i-confirm-dedicated-read-only-terminal --out validation.json

Analysis only: the allowlisted gateway has no order, position or account function.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from typing import Any, Callable, Dict, List, Optional

from .broker_time import clock_from_env
from .mt5_port import TIMEFRAME_SECONDS, ReadOnlyMT5Port, quality_report

MAX_SYMBOLS, MAX_TIMEFRAMES, MAX_MINUTES, MIN_INTERVAL = 10, 3, 60, 30.0
ALLOWED_TIMEFRAMES = ("M1", "M5", "M15")
GRACE_SECONDS = 30.0


class Refused(Exception):
    pass


def check_gates(port: ReadOnlyMT5Port, symbols: List[str], timeframes: List[str], minutes: float,
                interval: float, confirmed: bool) -> Dict[str, Any]:
    if not confirmed:
        raise Refused("Operator confirmation --i-confirm-dedicated-read-only-terminal is required.")
    if not symbols or len(symbols) > MAX_SYMBOLS:
        raise Refused(f"Between 1 and {MAX_SYMBOLS} symbols are required.")
    if not timeframes or len(timeframes) > MAX_TIMEFRAMES or any(t not in ALLOWED_TIMEFRAMES for t in timeframes):
        raise Refused(f"1-{MAX_TIMEFRAMES} timeframes from {ALLOWED_TIMEFRAMES} are required.")
    if not (0 < minutes <= MAX_MINUTES) or interval < MIN_INTERVAL:
        raise Refused(f"Duration must be <= {MAX_MINUTES} min and the interval >= {MIN_INTERVAL:.0f} s.")
    clock = clock_from_env(None)
    if not clock.known:
        raise Refused("Broker clock not configured (TRADEPILOT_MT5_SERVER_TZ or "
                      "TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS); live freshness cannot be judged.")
    status = port.status()
    if status.get("state") != "CONNECTED":
        raise Refused(f"Terminal not connected ({status.get('state')}).")
    if status.get("trade_allowed") is not False:
        raise Refused("Terminal Algo Trading is enabled or unknown (trade_allowed must be False). "
                      "This tool never changes it; use a terminal that cannot trade.")
    return {"broker_clock": clock.describe(), "terminal": {k: status.get(k) for k in ("state", "build", "trade_allowed",
                                                                                       "tradeapi_disabled")}}


def observe(port: ReadOnlyMT5Port, symbols: List[str], timeframes: List[str], minutes: float, interval: float,
            sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time) -> Dict[str, Any]:
    clock = clock_from_env(None)
    streams: Dict[str, Dict[str, Any]] = {}
    skipped = {}
    for sym in symbols:
        if port.symbol_visible(sym) is not True:
            skipped[sym] = "not visible in Market Watch: no history requested"
    live_syms = [s for s in symbols if s not in skipped]
    for sym in live_syms:
        for tf in timeframes:
            streams[f"{sym} {tf}"] = {"symbol": sym, "timeframe": tf, "polls": [], "advances": []}
    end = now() + minutes * 60
    while True:
        for sym in live_syms:
            t0 = time.perf_counter()
            quote = port.quote(sym)
            server_now = quote.get("server_time") if quote.get("available") else None
            for tf in timeframes:
                st = streams[f"{sym} {tf}"]
                r = port.rates(sym, tf, 50, server_now=server_now)
                q = quality_report(r, now=now(), advanced=None if not st["polls"] else
                                   (r.bars[-1].time if r.bars else None) != st["polls"][-1]["last_bar"],
                                   quote_live_seconds=3 * TIMEFRAME_SECONDS[timeframes[0]])
                last = r.bars[-1].time if r.bars else None
                poll = {"at": now(), "latency_s": round(time.perf_counter() - t0, 3), "last_bar": last,
                        "server_now": server_now, "freshness": q["freshness"], "lag_bars": q.get("lag_bars"),
                        "error": r.error and r.error.get("class")}
                if st["polls"] and last is not None and st["polls"][-1]["last_bar"] is not None \
                        and last > st["polls"][-1]["last_bar"]:
                    close_utc = clock.to_utc(r.last_server_open + TIMEFRAME_SECONDS[tf]) if r.last_server_open else None
                    delay = None if close_utc is None else poll["at"] - close_utc
                    st["advances"].append({"bar": last, "observed_delay_s": None if delay is None else round(delay, 1),
                                           "on_time": delay is not None and 0 <= delay <= interval + GRACE_SECONDS,
                                           "freshness": q["freshness"]})
                st["polls"].append(poll)
        if now() + interval > end:
            break
        sleep(interval)
    for st in streams.values():
        st["verdict"], st["reason"] = verdict(st)
    return {"streams": streams, "skipped": skipped}


def verdict(st: Dict[str, Any]) -> tuple:
    adv = st["advances"]
    quotes_moved = len({p["server_now"] for p in st["polls"] if p["server_now"] is not None}) > 1
    if not quotes_moved:
        return "NOT_A_LIVE_TEST", "The quote never advanced (market closed, holiday or no ticks)."
    good = [a for a in adv if a["on_time"] and a["freshness"] == "LIVE"]
    if len(good) >= 2:
        return "LIVE_CANDLE_VERIFIED", f"{len(good)} completed-bar advances observed on time with freshness LIVE."
    return "NOT_VERIFIED", f"{len(adv)} advance(s), {len(good)} on time with LIVE freshness (need >= 2)."


def main(argv: Optional[List[str]] = None, port: Optional[ReadOnlyMT5Port] = None) -> int:
    p = argparse.ArgumentParser(description="Bounded read-only live-candle validation (dedicated terminal only).")
    p.add_argument("--symbols", required=True)
    p.add_argument("--timeframes", default="M1,M5")
    p.add_argument("--minutes", type=float, default=20)
    p.add_argument("--interval", type=float, default=30)
    p.add_argument("--out", default="controlled_validation.json")
    p.add_argument("--i-confirm-dedicated-read-only-terminal", dest="confirmed", action="store_true")
    a = p.parse_args(argv)
    symbols = [s.strip() for s in a.symbols.split(",") if s.strip()]
    tfs = [t.strip().upper() for t in a.timeframes.split(",") if t.strip()]
    port = port or ReadOnlyMT5Port(allow_symbol_select=False)
    try:
        gates = check_gates(port, symbols, tfs, a.minutes, a.interval, a.confirmed)
    except Refused as why:
        print(f"REFUSED: {why}", file=sys.stderr)
        return 2
    result = {"mode": "ANALYSIS_ONLY", "gates": gates, "started": time.time(),
              **observe(port, symbols, tfs, a.minutes, a.interval)}
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, indent=1, default=str)
    print(json.dumps({k: v["verdict"] for k, v in result["streams"].items()}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
