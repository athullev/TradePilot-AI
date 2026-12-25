"""
Bounded, read-only live-data probe for ONE broker symbol (for example Alpari ``BITCOIN``).

What it does, in order, and only after every gate holds:

  1. Refuses unless ``--i-confirm-read-only-probe`` is given (the operator approves contacting the
     terminal).
  2. Terminal gate, checked from the process list before any worker exists:
     * with ``TRADEPILOT_ELLIOTT_MT5_PATH`` set (EXACT_PATH mode): exactly one process must run
       from that exact ``terminal64.exe``; terminals at other paths (the shared :8000 terminal)
       are ignored, never contacted;
     * otherwise (SINGLE_TERMINAL mode): exactly one ``terminal64.exe`` may be running.
     It never starts a terminal and never picks between several.
  3. Attaches through the isolated read-only worker (``IsolatedMT5Gateway``), which passes no login,
     password or server, so it cannot switch accounts. In EXACT_PATH mode the worker re-checks the
     path and verifies ``terminal_info().path`` after connecting. Refuses unless the terminal is CONNECTED to
     its broker and ``trade_allowed`` is False (Algo Trading off; this tool never changes it).
  4. Refuses unless the symbol is already visible in Market Watch (nothing is selected).
  5. Samples ticks; ticks are LIVE only if ``time_msc`` actually advances between reads.
  6. Measures the broker UTC offset from advancing ticks against the host UTC clock (never guessed);
     with no fresh ticks the offset stays UNDETERMINED and times stay on the server clock.
  7. Reads bounded OHLC history per timeframe (default H1, H4, D1), runs the existing integrity and
     freshness checks, and the existing Elliott engine IN MEMORY.
  8. Derives analysis alerts in memory. Nothing is emitted, delivered or stored.

It never reads account details (balance, login, number), never writes to any database, and never
changes environment variables, terminal settings or Market Watch. The port allowlist, the worker
tripwires and the static boundary test all apply to this module.

    python -m services.elliott_wave.live_probe --symbol BITCOIN --timeframes H1,H4,D1 \
        --i-confirm-read-only-probe --out live_probe_report.json

Analysis only: the output contains no orders and no trade recommendations.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from . import alerts, multi_timeframe
from .broker_time import BrokerClock
from .engine import AnalysisEngine, InstrumentSpec
from .mt5_port import TIMEFRAME_SECONDS, ReadOnlyMT5Port, quality_report
from .records import StreamKey
from .terminal_locator import PATH_ENV, check_terminal, configured_path, terminal_processes

ALLOWED_TIMEFRAMES = ("M15", "H1", "H4", "D1")
MAX_BARS, MIN_BARS_REQUEST = 1000, 50
MIN_ANALYSIS_BARS = 120                      # the scanner's default minimum
MAX_TICK_SAMPLES, MIN_TICK_SAMPLES = 30, 3
MIN_TICK_INTERVAL, MAX_TICK_INTERVAL = 1.0, 10.0
MAX_OFFSET_RESIDUAL_SECONDS = 120.0          # tick age plus host clock error tolerated in one sample
MIN_FRESH_ARRIVALS = 2
TERMINAL_IMAGE = "terminal64.exe"


class Refused(Exception):
    pass


# ---------------------------------------------------------------- helpers

def terminal_gate(path: Optional[str], lister: Optional[Callable[[], List[Any]]] = None) -> Dict[str, Any]:
    """Process-list gate (never contacts a terminal). EXACT_PATH when a path is configured."""
    if path is not None:
        return dict(check_terminal(path, lister), mode="EXACT_PATH")
    procs = (lister or terminal_processes)()
    if len(procs) != 1:
        return {"ok": False, "mode": "SINGLE_TERMINAL", "class": "NOT_EXACTLY_ONE", "pid": None,
                "other_terminals": None,
                "reason": f"Exactly one running {TERMINAL_IMAGE} is required (found {len(procs)}). This tool never "
                          f"starts a terminal; set {PATH_ENV} to target one terminal when several run."}
    return {"ok": True, "mode": "SINGLE_TERMINAL", "class": "OK", "pid": procs[0][0], "other_terminals": 0,
            "reason": None}


def _iso(seconds: Optional[float], suffix: str = "") -> Optional[str]:
    if seconds is None:
        return None
    return datetime.fromtimestamp(float(seconds), timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + suffix


def check_bounds(symbol: str, timeframes: List[str], bars: int, samples: int, interval: float) -> None:
    if not symbol or "," in symbol or len(symbol) > 64:
        raise Refused("Exactly one broker symbol is required.")
    if not timeframes or len(set(timeframes)) != len(timeframes) or any(t not in ALLOWED_TIMEFRAMES for t in timeframes):
        raise Refused(f"Timeframes must be distinct and from {ALLOWED_TIMEFRAMES}.")
    if not MIN_BARS_REQUEST <= bars <= MAX_BARS:
        raise Refused(f"Bars per timeframe must be {MIN_BARS_REQUEST}-{MAX_BARS}.")
    if not MIN_TICK_SAMPLES <= samples <= MAX_TICK_SAMPLES:
        raise Refused(f"Tick samples must be {MIN_TICK_SAMPLES}-{MAX_TICK_SAMPLES}.")
    if not MIN_TICK_INTERVAL <= interval <= MAX_TICK_INTERVAL:
        raise Refused(f"Tick interval must be {MIN_TICK_INTERVAL:g}-{MAX_TICK_INTERVAL:g} s.")


def check_attached_terminal(port: ReadOnlyMT5Port, gate: Dict[str, Any], symbol: str) -> Dict[str, Any]:
    """Gates that need the terminal. The process gate runs before any terminal contact."""
    if not gate.get("ok"):
        raise Refused(f"[{gate.get('mode')}/{gate.get('class')}] {gate.get('reason')}")
    status = port.status()
    if status.get("state") != "CONNECTED":
        raise Refused(f"Terminal not attached ({status.get('state')}: {status.get('reason') or status.get('error')}).")
    if status.get("connected") is not True:
        raise Refused("Terminal is not connected to its broker server.")
    if gate.get("mode") == "EXACT_PATH":
        health = port.isolation_health() or {}
        if not (health.get("containment") or {}).get("contained"):
            raise Refused("Exact-path mode requires a worker in verified launch containment (Job Object).")
    if status.get("trade_allowed") is not False:
        raise Refused("Terminal Algo Trading is enabled or unknown (trade_allowed must be False). "
                      "This tool never changes it.")
    if port.symbol_visible(symbol) is not True:
        raise Refused(f"{symbol} is not visible in Market Watch (or not found). Nothing is selected by this tool.")
    return {k: status.get(k) for k in ("state", "build", "connected", "trade_allowed", "tradeapi_disabled", "package",
                                       "isolation")}


def sample_ticks(port: ReadOnlyMT5Port, symbol: str, samples: int, interval: float,
                 sleep: Callable[[float], None], now: Callable[[], float]) -> Dict[str, Any]:
    rows: List[Dict[str, Any]] = []
    prev = None
    for i in range(samples):
        q = port.quote(symbol)
        host = now()
        server = q.get("server_time") if q.get("available") else None
        rows.append({"n": i, "host_utc": round(host, 3), "host_utc_iso": _iso(host, "Z"),
                     "available": bool(q.get("available")), "server_time": server,
                     "server_time_iso": _iso(server, " (server)"), "bid": q.get("bid"), "ask": q.get("ask"),
                     "advanced": prev is not None and server is not None and server > prev,
                     "error": None if q.get("available") else (q.get("error") or {}).get("class")})
        if server is not None:
            prev = server if prev is None else max(prev, server)
        if i + 1 < samples:
            sleep(interval)
    arrivals = sum(1 for r in rows if r["advanced"])
    available = [r for r in rows if r["available"]]
    if not available:
        verdict, reason = "NO_QUOTE", "No tick was returned."
    elif arrivals == 0:
        verdict, reason = "NO_FRESH_TICKS", "Tick time never advanced between reads (closed market, break or stale feed)."
    else:
        verdict, reason = "LIVE_TICKS_VERIFIED", f"Tick time advanced {arrivals} time(s) across {len(rows)} reads."
    latest = max((r["server_time"] for r in available), default=None)
    return {"samples": rows, "fresh_arrivals": arrivals, "live": arrivals > 0, "verdict": verdict, "reason": reason,
            "latest_server_time": latest, "latest_server_time_iso": _iso(latest, " (server)")}


def measure_offset(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Broker UTC offset from fresh tick arrivals: server wall time minus host UTC, rounded to 30 min.
    Accepted only with >= MIN_FRESH_ARRIVALS arrivals that agree, each within the residual bound.
    """
    fresh = [s for s in samples if s.get("advanced") and s.get("server_time") is not None]
    base = {"method": "fresh tick server time minus host UTC clock, rounded to 30 min",
            "fresh_arrivals": len(fresh),
            "assumption": "The host clock is synchronised to UTC (not verified by this tool).",
            "dst_note": "One measurement gives the CURRENT offset only; it does not establish a DST rule."}
    if len(fresh) < MIN_FRESH_ARRIVALS:
        return dict(base, status="UNDETERMINED", offset_hours=None,
                    reason=f"{len(fresh)} fresh tick arrival(s); at least {MIN_FRESH_ARRIVALS} are required.")
    candidates, residuals = [], []
    for s in fresh:
        diff = float(s["server_time"]) - float(s["host_utc"])
        steps = round(diff / 1800.0)
        candidates.append(steps / 2.0)
        residuals.append(round(diff - steps * 1800.0, 1))
    base.update(candidates=sorted(set(candidates)), residuals_s=residuals)
    if len(set(candidates)) != 1:
        return dict(base, status="UNDETERMINED", offset_hours=None, reason="Fresh ticks disagree on the offset.")
    if max(abs(r) for r in residuals) > MAX_OFFSET_RESIDUAL_SECONDS:
        return dict(base, status="UNDETERMINED", offset_hours=None,
                    reason=f"Residual beyond {MAX_OFFSET_RESIDUAL_SECONDS:.0f} s (old ticks or host clock error).")
    offset = candidates[0]
    if not -14 <= offset <= 14:
        return dict(base, status="UNDETERMINED", offset_hours=None, reason="Offset outside -14..+14 h.")
    return dict(base, status="MEASURED", offset_hours=offset, reason=None)


def _compact_candidate(c: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not c:
        return None
    return {k: c[k] for k in ("id", "template", "name", "family", "scale", "degree", "stage", "expected_legs",
                              "lifecycle", "direction_first_leg", "labels", "fibonacci", "invalidations", "rank")
            if k in c}


def summarise_snapshot(snap: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"snapshot_id": snap["snapshot_id"], "source_kind": snap["source_kind"],
                           "time_basis": snap["time_basis"], "bar_count": snap["bar_count"],
                           "source_end": snap["source_end"], "profiles": {}}
    for name, prof in snap["profiles"].items():
        out["profiles"][name] = {
            "status": prof["status"], "status_reason": prof["status_reason"], "summary": prof.get("summary"),
            "primary": _compact_candidate(prof.get("primary")),
            "alternates": [_compact_candidate(c) for c in prof.get("alternates", [])],
            "disputed_count": len(prof.get("disputed", [])),
            "invalidated_count": len(prof.get("invalidated", [])),
            "scenarios": prof.get("scenarios", []),
        }
    out["comparison"] = snap.get("comparison")
    return out


# ---------------------------------------------------------------- probe

def run_probe(port: ReadOnlyMT5Port, symbol: str, timeframes: List[str], bars: int = 600, samples: int = 6,
              interval: float = 2.0, gate: Optional[Dict[str, Any]] = None,
              sleep: Callable[[float], None] = time.sleep, now: Callable[[], float] = time.time) -> Dict[str, Any]:
    gate = terminal_gate(configured_path()) if gate is None else gate
    terminal = check_attached_terminal(port, gate, symbol)
    meta = port.symbol_details(symbol) or {}
    if meta.get("name") not in (None, symbol):
        raise Refused(f"Terminal returned metadata for {meta.get('name')!r}, not {symbol!r}.")
    tick = meta.get("trade_tick_size") or meta.get("point")
    ticks = sample_ticks(port, symbol, samples, interval, sleep, now)
    offset = measure_offset(ticks["samples"])
    if offset["status"] == "MEASURED":
        clock = BrokerClock("UTC" if offset["offset_hours"] == 0 else "FIXED_OFFSET", offset["offset_hours"], None,
                            "measured from live ticks (live_probe)")
    else:
        clock = BrokerClock(source="undetermined (live_probe)")
    # Same gateway and allowlist; only the broker clock differs. No environment variable is changed.
    data = ReadOnlyMT5Port(port.gateway, allow_symbol_select=False, clock=now, broker_clock=clock)
    server_now = ticks["latest_server_time"]
    source_kind = "MT5_LIVE" if ticks["live"] else "MT5_HISTORICAL"
    live_window = 3 * min(TIMEFRAME_SECONDS[t] for t in timeframes)
    engine = AnalysisEngine()
    spec = InstrumentSpec(symbol=symbol, tick=float(tick), point=meta.get("point"), digits=meta.get("digits"),
                          broker="PROBE", category=meta.get("category", "UNKNOWN")) if tick else None
    frames: Dict[str, Any] = {}
    analysis: Dict[str, Any] = {}
    derived: List[Dict[str, Any]] = []
    published: Dict[str, Dict[str, Any]] = {}
    for tf in sorted(timeframes, key=multi_timeframe.ORDER.index):          # slow to fast, for context
        r = data.rates(symbol, tf, bars, server_now=server_now)
        if r.error or not r.bars:
            frames[tf] = {"available": False, "requested": bars, "received": r.received,
                          "error": r.error, "completed": len(r.bars)}
            analysis[tf] = {"analysed": False, "reason": "No completed bars available for this timeframe."}
            continue
        q = quality_report(r, now=now(), quote_live_seconds=live_window, category=meta.get("category"))
        last_close_server = (r.last_server_open + TIMEFRAME_SECONDS[tf]) if r.last_server_open is not None else None
        frames[tf] = {
            "available": True, "requested": bars, "received": r.received, "completed": len(r.bars),
            "time_basis": r.time_basis,
            "latest_completed_open_server": _iso(r.last_server_open, " (server)"),
            "latest_completed_open_utc": _iso(r.bars[-1].time, "Z") if clock.known else None,
            "latest_completed_close_utc": _iso(clock.to_utc(last_close_server), "Z")
            if clock.known and last_close_server is not None else None,
            "forming_open": None if r.forming is None else _iso(r.forming.time, "Z" if clock.known else " (server)"),
            "quality": q,
        }
        if spec is None:
            analysis[tf] = {"analysed": False, "reason": "No tick size or point in contract metadata."}
            continue
        if len(r.bars) < MIN_ANALYSIS_BARS:
            analysis[tf] = {"analysed": False, "reason": f"{len(r.bars)} completed bars < minimum {MIN_ANALYSIS_BARS}."}
            continue
        knowledge = r.bars[-1].available_at or r.bars[-1].time
        higher = {h: published[h] for h in multi_timeframe.higher_frames(tf)
                  if h in published and (published[h].get("knowledge_time") or 0) <= knowledge}
        snap = engine.analyse(StreamKey("PROBE", symbol, tf), spec, r.bars, forming=r.forming,
                              timeframe_seconds=TIMEFRAME_SECONDS[tf], source_kind=source_kind,
                              time_basis=r.time_basis, quality=q, higher_snapshots=higher or None)
        published[tf] = snap
        analysis[tf] = dict(summarise_snapshot(snap), analysed=True)
        # Pure derivations only: alerts.emit/emit_all (which write to the store) are never called.
        derived.extend(alerts.derive_events(None, snap))
        quote = {"available": ticks["live"], "bid": ticks["samples"][-1]["bid"],
                 "time": clock.to_utc(server_now) if clock.known and server_now else None}
        derived.extend(alerts.zone_approach_events(snap, quote))
    return {
        "mode": "ANALYSIS_ONLY", "tool": "live_probe", "generated_at": _iso(now(), "Z"),
        "symbol": {"broker_symbol": symbol, "internal_key": symbol, "category": meta.get("category"),
                   "category_basis": meta.get("category_basis"), "path": meta.get("path"),
                   "description": meta.get("description"), "digits": meta.get("digits"), "point": meta.get("point"),
                   "trade_tick_size": meta.get("trade_tick_size")},
        "terminal": terminal,
        "terminal_gate": {k: gate.get(k) for k in ("mode", "class", "pid", "other_terminals")}, "ticks": ticks, "broker_clock": dict(offset, clock=clock.describe()),
        "timeframes": frames, "analysis": analysis,
        "alerts": {"delivery": "NONE: derived in memory as a first-pass baseline; not emitted, stored or delivered.",
                   "count": len(derived),
                   "items": [{k: e.get(k) for k in ("category", "severity", "title", "condition", "profile",
                                                    "timeframe", "preview")} for e in derived]},
        "safety": {"port_calls": sorted(set(port.calls) | set(data.calls)), "symbol_select_allowed": False,
                   "store_written": False, "account_details_read": False,
                   "trade_recommendations": False},
    }


def main(argv: Optional[List[str]] = None, port: Optional[ReadOnlyMT5Port] = None,
         gate: Optional[Dict[str, Any]] = None) -> int:
    p = argparse.ArgumentParser(description="Bounded read-only live-data probe for one symbol (analysis only).")
    p.add_argument("--symbol", required=True, help="Exact broker symbol, e.g. BITCOIN (never renamed).")
    p.add_argument("--timeframes", default="H1,H4,D1")
    p.add_argument("--bars", type=int, default=600)
    p.add_argument("--tick-samples", type=int, default=6)
    p.add_argument("--tick-interval", type=float, default=2.0)
    p.add_argument("--out", default="live_probe_report.json")
    p.add_argument("--i-confirm-read-only-probe", dest="confirmed", action="store_true")
    a = p.parse_args(argv)
    symbol = a.symbol.strip()
    tfs = [t.strip().upper() for t in a.timeframes.split(",") if t.strip()]
    gateway = None
    try:
        if not a.confirmed:
            raise Refused("Operator confirmation --i-confirm-read-only-probe is required.")
        check_bounds(symbol, tfs, a.bars, a.tick_samples, a.tick_interval)
        gate = terminal_gate(configured_path()) if gate is None else gate
        if not gate.get("ok"):   # checked before the worker exists, so nothing can launch a terminal
            raise Refused(f"[{gate.get('mode')}/{gate.get('class')}] {gate.get('reason')}")
        if port is None:
            from .mt5_isolation import IsolatedMT5Gateway, real_backend_spec
            # real_backend_spec() carries TRADEPILOT_ELLIOTT_MT5_PATH into the worker (EXACT_PATH mode).
            gateway = IsolatedMT5Gateway(real_backend_spec(), call_timeout=10.0, min_interval=0.25)
            port = ReadOnlyMT5Port(gateway, allow_symbol_select=False)
        report = run_probe(port, symbol, tfs, a.bars, a.tick_samples, a.tick_interval, gate=gate)
    except Refused as why:
        print(f"REFUSED: {why}", file=sys.stderr)
        return 2
    finally:
        if gateway is not None:
            gateway.close()
    with open(a.out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, default=str)
    print(json.dumps({"ticks": report["ticks"]["verdict"], "broker_clock": report["broker_clock"]["status"],
                      "offset_hours": report["broker_clock"]["offset_hours"],
                      "timeframes": {k: v.get("latest_completed_open_server") for k, v in report["timeframes"].items()},
                      "alerts": report["alerts"]["count"], "out": a.out}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
