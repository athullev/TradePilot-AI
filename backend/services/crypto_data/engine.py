"""
Multi-crypto market-data engine (Crypto Expansion, Slice 2).

Data flow, one cycle (``CryptoDataEngine.run_cycle``):

1. Read the crypto registry (Slice 1), the authoritative source of instruments and their metadata.
   No symbol list exists here; every registered instrument is considered.
2. Decide per instrument whether it is collected:
   * NOT_COLLECTED (with the reason) for removed, CONFLICT, UNSUPPORTED or analysis-disabled
     instruments: listed, never silently dropped;
   * SELECTION_REQUIRED for hidden symbols (``DISCOVERED_NOT_SELECTED``): no data call is made,
     because candles of a hidden symbol would need ``symbol_select``, which is not permitted.
3. For each collected instrument, independently and inside its own error boundary:
   a. each timeframe stream (the session-profile timeframe first): fetch completed candles of the
      EXACT broker symbol, reject a result labelled with another symbol, validate, merge into the
      instrument's own store rows, classify gaps against the instrument's own session profile, judge
      freshness, score, and detect interruption and recovery (backfilling the gap);
   b. one quote: spread in points, validity, staleness and anomaly against the instrument's own
      spread baseline;
   c. roll the streams and spread up into one instrument health record.
4. Write the data status back to the registry (verified timeframes, availability, quality, observed
   sessions). Classification and flags are never touched.

The engine only calls ``MarketDataSource.fetch_bars`` and ``.quote``. It never selects a symbol and
never reads account data; it has no order, position or execution code.
"""

from __future__ import annotations

import logging
import statistics
import time as _time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from services.crypto_registry import registry as crypto_registry
from services.elliott_wave.session_gaps import SessionSchedule, observed_profile

from . import sessions, store
from .sources import FetchResult, MarketDataSource, QuoteResult
from .validation import validate_bars

logger = logging.getLogger(__name__)

TIMEFRAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")
TIMEFRAME_SECONDS = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}

# Stream statuses, by severity (higher is worse). RECOVERED is HEALTHY on the first good cycle after
# an interruption.
HEALTHY, RECOVERED, MARKET_CLOSED, DEGRADED = "HEALTHY", "RECOVERED", "MARKET_CLOSED", "DEGRADED"
INSUFFICIENT_HISTORY, STALE_UNCONFIRMED, STALE = "INSUFFICIENT_HISTORY", "STALE_UNCONFIRMED", "STALE"
NO_DATA, ERROR = "NO_DATA", "ERROR"
NOT_COLLECTED, SELECTION_REQUIRED = "NOT_COLLECTED", "SELECTION_REQUIRED"
SEVERITY = {HEALTHY: 0, RECOVERED: 0, MARKET_CLOSED: 1, DEGRADED: 2, INSUFFICIENT_HISTORY: 3, STALE_UNCONFIRMED: 3,
            STALE: 4, NO_DATA: 5, ERROR: 5}
INTERRUPTED = frozenset({STALE, STALE_UNCONFIRMED, NO_DATA, ERROR})
GOOD = frozenset({HEALTHY, RECOVERED, MARKET_CLOSED, DEGRADED, INSUFFICIENT_HISTORY})

# Spread statuses.
SPREAD_OK, SPREAD_ANOMALY, SPREAD_UNVERIFIED = "OK", "ANOMALY", "UNVERIFIED"
QUOTE_INVALID, QUOTE_UNAVAILABLE = "INVALID_QUOTE", "NO_QUOTE"


@dataclass
class DataEngineConfig:
    timeframes: Tuple[str, ...] = TIMEFRAMES
    # Initial history per stream; H1 covers six weeks so each instrument's weekly sessions can be profiled.
    history_bars: Dict[str, int] = field(default_factory=lambda: {
        "M1": 1440, "M5": 1152, "M15": 960, "M30": 960, "H1": 1008, "H4": 540, "D1": 365})
    min_history_bars: Dict[str, int] = field(default_factory=lambda: {
        "M1": 200, "M5": 200, "M15": 200, "M30": 200, "H1": 200, "H4": 120, "D1": 60})
    incremental_bars: int = 50              # bars requested on a normal follow-up cycle
    backfill_margin_bars: int = 10
    max_backfill_bars: int = 5000           # cap on one recovery request
    retention_bars: int = 10000             # stored bars kept per stream
    stale_after_bars: float = 2.0           # stale if the last close is older than this many bar periods
    profile_timeframe: str = "H1"
    spread_window: int = 500                # bars / samples in the spread baseline
    spread_min_samples: int = 20
    spread_k: float = 6.0                   # anomaly: > median + k * robust spread deviation
    quote_stale_seconds: float = 300.0
    collect_probable: bool = True           # PROBABLE instruments are collected only if analysis is enabled

    def seconds(self, tf: str) -> int:
        return TIMEFRAME_SECONDS[tf]


def _reason(code: str, message: str, **extra: Any) -> Dict[str, Any]:
    return {"code": code, "message": message, **extra}


def stream_score(status: str, m: Dict[str, Any]) -> Optional[float]:
    """
    Quality score 0-100 of one stream (documented in docs/crypto/CRYPTO_DATA_ENGINE.md):
    100 - 40 * missing_ratio - min(20, 2 * invalid rows) - min(10, 2 * conflicting duplicates
    + 0.5 * identical duplicates) - min(10, 2 * timestamp issues) - min(10, 2 * revisions)
    - 5 if any unverified gap - 25 if STALE (10 if STALE_UNCONFIRMED) - 15 if INSUFFICIENT_HISTORY
    - 10 if the time basis is not UTC. NO_DATA and ERROR score 0.
    """
    if status in (NOT_COLLECTED, SELECTION_REQUIRED):
        return None
    if status in (NO_DATA, ERROR):
        return 0.0
    i = m.get("issues", {})
    score = 100.0
    score -= 40.0 * m.get("missing_ratio", 0.0)
    score -= min(20.0, 2.0 * i.get("invalid_ohlc", 0) + 2.0 * i.get("timestamp_invalid", 0))
    score -= min(10.0, 2.0 * i.get("conflicting_duplicates", 0) + 0.5 * i.get("duplicates", 0))
    score -= min(10.0, 2.0 * (i.get("timestamp_misaligned", 0) + i.get("timestamp_future", 0)
                              + i.get("out_of_order", 0)))
    score -= min(10.0, 2.0 * m.get("revised", 0))
    score -= 5.0 if m.get("gaps", {}).get("counts", {}).get("UNVERIFIED") else 0.0
    score -= {STALE: 25.0, STALE_UNCONFIRMED: 10.0}.get(status, 0.0)
    score -= 15.0 if status == INSUFFICIENT_HISTORY else 0.0
    score -= 10.0 if m.get("time_basis") not in (None, "UTC") else 0.0
    return round(max(0.0, min(100.0, score)), 1)


class CryptoDataEngine:
    def __init__(self, source: MarketDataSource, config: Optional[DataEngineConfig] = None,
                 clock: Callable[[], float] = _time.time,
                 schedules: Optional[Dict[str, SessionSchedule]] = None,
                 write_registry: bool = True):
        self.source = source
        self.config = config or DataEngineConfig()
        self.clock = clock
        self.schedules = schedules or {}        # instrument_id -> verified broker schedule (none known yet)
        self.write_registry = write_registry
        unknown = [tf for tf in self.config.timeframes if tf not in TIMEFRAME_SECONDS]
        if unknown:
            raise ValueError(f"Unsupported timeframes: {unknown}")

    # ---------------- cycle ----------------

    def run_cycle(self) -> Dict[str, Any]:
        now = float(self.clock())
        items = crypto_registry.list_instruments(limit=2000)["items"]
        total = crypto_registry.list_instruments(limit=1)["total"]
        if total > len(items):          # page through very large registries
            for offset in range(2000, total, 2000):
                items += crypto_registry.list_instruments(limit=2000, offset=offset)["items"]
        results: Dict[str, Dict[str, Any]] = {}
        for inst in items:
            try:
                results[inst["instrument_id"]] = self.process_instrument(inst, now)
            except Exception as error:          # isolation: one instrument never stops the others
                logger.exception("Crypto data: %s failed", inst.get("symbol"))
                health = self._health_record(inst, ERROR, None,
                                             [_reason("ENGINE_ERROR", f"{type(error).__name__}: {str(error)[:200]}")],
                                             {}, now)
                store.save_health(health)
                results[inst["instrument_id"]] = health
        by_status: Dict[str, int] = {}
        for h in results.values():
            by_status[h["status"]] = by_status.get(h["status"], 0) + 1
        return {"at": now, "instruments": len(results), "by_status": by_status,
                "collected": sum(1 for h in results.values() if h["status"] not in (NOT_COLLECTED, SELECTION_REQUIRED)),
                "results": results}

    # ---------------- instrument ----------------

    def collection_decision(self, inst: Dict[str, Any]) -> Tuple[str, Optional[Dict[str, Any]]]:
        if not inst["active"]:
            return NOT_COLLECTED, _reason("INACTIVE", inst.get("status_reason") or "Instrument is inactive.")
        cls = inst["classification"]
        if cls not in ("CONFIRMED", "PROBABLE") or (cls == "PROBABLE" and not self.config.collect_probable):
            detail = inst.get("classification_reason") or ""
            return NOT_COLLECTED, _reason(f"CLASSIFICATION_{cls}", f"Classification {cls}: {detail}".strip())
        if not inst["analysis_enabled"]:
            return NOT_COLLECTED, _reason("ANALYSIS_DISABLED", "Analysis is disabled for this instrument.")
        if inst["selection_status"] == crypto_registry.DISCOVERED_NOT_SELECTED:
            return SELECTION_REQUIRED, _reason(
                "NOT_IN_MARKET_WATCH", "Hidden symbol: candles need symbol_select, which is not permitted. "
                                       "Metadata only until selection is separately approved.")
        point = inst["contract"].get("point") or inst["contract"].get("trade_tick_size")
        if not point:
            return NOT_COLLECTED, _reason("CONTRACT_INCOMPLETE", "No point or tick size to measure spreads.")
        return "COLLECT", None

    def process_instrument(self, inst: Dict[str, Any], now: float) -> Dict[str, Any]:
        iid, symbol = inst["instrument_id"], inst["symbol"]
        decision, why = self.collection_decision(inst)
        previous = store.get_health(iid)
        if decision != "COLLECT":
            for prev_stream in store.streams(iid):            # stopped streams say so (history is kept)
                if prev_stream["status"] != decision:
                    self._save_stream(inst, prev_stream["timeframe"], decision, [why],
                                      {"last_bar_time": prev_stream.get("last_bar_time")}, now, prev_stream)
            health = self._health_record(inst, decision, None, [why], {"streams": {}}, now)
            if previous is None or previous["status"] != decision:
                store.add_event(iid, symbol, None, "COLLECTION_STOPPED" if previous else "NOT_COLLECTED",
                                {"status": decision, "reason": why}, now)
            store.save_health(health)
            self._write_registry(inst, health, {}, None)
            return health

        order = sorted(self.config.timeframes,
                       key=lambda tf: (tf != self.config.profile_timeframe, TIMEFRAME_SECONDS[tf]))
        profile = None
        streams: Dict[str, Dict[str, Any]] = {}
        for tf in order:
            try:
                streams[tf] = self.process_stream(inst, tf, now, profile)
            except Exception as error:
                logger.exception("Crypto data: %s %s failed", symbol, tf)
                streams[tf] = self._save_stream(inst, tf, ERROR, [_reason("STREAM_ERROR", f"{type(error).__name__}: "
                                                                                       f"{str(error)[:200]}")],
                                                {}, now, store.get_stream(iid, tf))
            if tf == self.config.profile_timeframe:
                times = store.candle_times(iid, tf, self.config.retention_bars)
                profile = observed_profile(times, TIMEFRAME_SECONDS[tf]) if len(times) > 1 else None
        spread = self.process_spread(inst, now, profile)
        return self._rollup(inst, streams, spread, profile, now, previous)

    # ---------------- stream ----------------

    def _request_count(self, iid: str, tf: str, now: float) -> Tuple[int, Optional[int]]:
        last = store.last_bar_time(iid, tf)
        seconds = TIMEFRAME_SECONDS[tf]
        if last is None:
            return self.config.history_bars[tf], None
        since = int((now - last) // seconds) + self.config.backfill_margin_bars
        return min(self.config.max_backfill_bars, max(self.config.incremental_bars, since)), last

    def process_stream(self, inst: Dict[str, Any], tf: str, now: float, instrument_profile) -> Dict[str, Any]:
        iid, symbol = inst["instrument_id"], inst["symbol"]
        seconds = TIMEFRAME_SECONDS[tf]
        prev = store.get_stream(iid, tf)
        count, last_before = self._request_count(iid, tf, now)
        fetched: FetchResult = self.source.fetch_bars(symbol, tf, count)

        if fetched.symbol != symbol or fetched.timeframe != tf:
            return self._save_stream(inst, tf, ERROR, [_reason(
                "CONTAMINATION_REJECTED", f"Source returned {fetched.symbol!r} {fetched.timeframe} for {symbol!r} {tf}; "
                                          "result discarded.")], {"requested": count}, now, prev)
        if fetched.error is not None or not fetched.rows:
            err = fetched.error or {"class": "EMPTY", "message": "No candles returned."}
            metrics = {"requested": count, "received": 0, "error": err}
            reasons = [_reason("NO_DATA", f"{err.get('class')}: {err.get('message')}")]
            return self._save_stream(inst, tf, NO_DATA, reasons, metrics, now, prev,
                                     stored_last=store.last_bar_time(iid, tf))

        bars, issues = validate_bars(fetched.rows, seconds, now)
        discontinuity = dict((prev or {}).get("metrics", {}).get("discontinuity") or {}) or None
        if (last_before is not None and bars and count >= self.config.max_backfill_bars
                and bars[0]["time"] > last_before + seconds):
            # The outage is longer than one capped backfill request: the bars between the last stored
            # bar and the first returned one cannot be recovered. Label the break and judge continuity
            # only from the returned history onwards (the older history is kept, not counted as missing).
            discontinuity = {"last_bar_before": last_before, "continuity_from": bars[0]["time"],
                             "unrecovered_bars": (bars[0]["time"] - last_before) // seconds - 1, "at": now}
            store.add_event(iid, symbol, tf, "HISTORY_DISCONTINUITY", discontinuity, now)
        for k, v in (fetched.pre_issues or {}).items():
            key = {"misaligned": "timestamp_misaligned"}.get(k, k)
            issues[key] = issues.get(key, 0) + int(v or 0)
        stamp = datetime.fromtimestamp(now, timezone.utc).isoformat(timespec="seconds")
        inserted, revised = store.upsert_candles(iid, symbol, tf, bars, stamp)
        store.prune(iid, tf, self.config.retention_bars)

        times = store.candle_times(iid, tf, self.config.retention_bars)
        profile = sessions.choose_profile(instrument_profile, times, seconds)
        schedule = self.schedules.get(iid)
        judged = times if discontinuity is None else [t for t in times if t >= discontinuity["continuity_from"]]
        gaps = sessions.classify_stream_gaps(judged, seconds, profile, schedule)
        expected = len(judged) + gaps["missing_bars"]
        metrics: Dict[str, Any] = {
            "requested": count, "received": len(fetched.rows), "accepted": len(bars), "inserted": inserted,
            "revised": revised, "stored": len(times), "issues": issues, "gaps": gaps,
            "missing_ratio": round(gaps["missing_bars"] / expected, 4) if expected else 0.0,
            "time_basis": fetched.time_basis, "profile_weeks": sessions.weeks_observed(profile),
            "first_bar_time": times[0] if times else None, "last_bar_time": times[-1] if times else None,
        }
        if discontinuity is not None:
            metrics["discontinuity"] = discontinuity
        reasons: List[Dict[str, Any]] = []
        status = HEALTHY
        if prev and prev["status"] in (NOT_COLLECTED, SELECTION_REQUIRED):
            reasons.append(_reason("COLLECTION_RESUMED", f"Collection resumed after {prev['status']}."))
            store.add_event(iid, symbol, tf, "COLLECTION_RESUMED", {"after": prev["status"], "backfilled_bars": inserted},
                            now)
        if discontinuity is not None:
            reasons.append(_reason("HISTORY_DISCONTINUITY", f"{discontinuity['unrecovered_bars']} bar(s) before "
                                                            f"{discontinuity['continuity_from']} could not be "
                                                            "backfilled; continuity is judged from there."))

        if not times:
            rejected = sum(v for k, v in issues.items() if k != "forming")
            if not rejected:            # only a still-forming bar so far: a new listing, not a failure
                return self._save_stream(inst, tf, INSUFFICIENT_HISTORY, [_reason(
                    "NO_COMPLETED_BAR", "No completed bar yet (only the forming bar exists).")], metrics, now, prev)
            return self._save_stream(inst, tf, NO_DATA, [_reason("NO_VALID_BARS", "Every returned candle was rejected.",
                                                                 issues=issues)], metrics, now, prev)
        last_close = times[-1] + seconds
        age = now - last_close
        metrics["last_close_age_seconds"] = round(age, 1)
        if fetched.time_basis != "UTC":
            metrics["freshness"] = "UNVERIFIED"
            reasons.append(_reason("TIME_BASIS_UNKNOWN", "Broker clock offset unknown: freshness cannot be judged."))
            status = DEGRADED
        elif age > self.config.stale_after_bars * seconds:
            state = sessions.market_state(profile, last_close, now, seconds, schedule)
            metrics["freshness"] = state
            if state == "CLOSED":
                status = MARKET_CLOSED
                reasons.append(_reason("SESSION_BREAK", "No new bars, and every elapsed slot is a session break "
                                                        "for this instrument."))
            elif state == "OPEN_MISSING":
                status = STALE
                reasons.append(_reason("STALE", f"Last close {int(age)}s ago while the instrument normally trades."))
            else:
                status = STALE_UNCONFIRMED
                reasons.append(_reason("STALE_UNCONFIRMED", f"Last close {int(age)}s ago; session evidence is "
                                                            "insufficient to call it a closure."))
        else:
            metrics["freshness"] = "FRESH"

        if status in (HEALTHY, DEGRADED) and len(times) < self.config.min_history_bars[tf]:
            status = INSUFFICIENT_HISTORY
            reasons.append(_reason("INSUFFICIENT_HISTORY", f"{len(times)} bars stored, "
                                                           f"{self.config.min_history_bars[tf]} required."))
        problems = []
        if gaps["missing_bars"]:
            problems.append(_reason("MISSING_BARS", f"{gaps['missing_bars']} bar(s) missing in normally traded slots.",
                                    gaps=gaps["counts"][sessions.MISSING_BARS]))
        if gaps["unverified_bars"]:
            problems.append(_reason("UNVERIFIED_GAPS", f"{gaps['unverified_bars']} missing bar(s) without session "
                                                       "evidence (not counted as failures)."))
        if issues["invalid_ohlc"] or issues["timestamp_invalid"]:
            problems.append(_reason("INVALID_ROWS", f"{issues['invalid_ohlc'] + issues['timestamp_invalid']} "
                                                    "invalid candle(s) rejected."))
        if issues["duplicates"] or issues["conflicting_duplicates"]:
            problems.append(_reason("DUPLICATES", f"{issues['duplicates']} identical duplicate(s) collapsed, "
                                                  f"{issues['conflicting_duplicates']} conflicting row(s) rejected."))
        ts = issues["timestamp_misaligned"] + issues["timestamp_future"] + issues["out_of_order"]
        if ts:
            problems.append(_reason("TIMESTAMP_ISSUES", f"{ts} timestamp issue(s): misaligned "
                                                        f"{issues['timestamp_misaligned']}, future "
                                                        f"{issues['timestamp_future']}, out of order "
                                                        f"{issues['out_of_order']}."))
        if revised:
            problems.append(_reason("HISTORY_REVISED", f"{revised} stored candle(s) changed by the source."))
        reasons.extend(problems)
        if status == HEALTHY and any(p["code"] != "UNVERIFIED_GAPS" for p in problems):
            status = DEGRADED

        if prev and prev["status"] in INTERRUPTED and status in GOOD:
            metrics["recovery"] = {"after": prev["status"], "interrupted_since": prev.get("interrupted_since"),
                                   "backfilled_bars": inserted, "last_bar_before": last_before,
                                   "remaining_missing_bars": gaps["missing_bars"]}
            store.add_event(iid, symbol, tf, "RECOVERED", metrics["recovery"], now)
            reasons.append(_reason("RECOVERED", f"Data resumed after {prev['status']}; {inserted} bar(s) backfilled."))
            if status == HEALTHY:
                status = RECOVERED
        return self._save_stream(inst, tf, status, reasons, metrics, now, prev, stored_last=times[-1])

    def _save_stream(self, inst: Dict[str, Any], tf: str, status: str, reasons: List[Dict[str, Any]],
                     metrics: Dict[str, Any], now: float, prev: Optional[Dict[str, Any]],
                     stored_last: Optional[int] = None) -> Dict[str, Any]:
        carried = ((prev or {}).get("metrics") or {}).get("discontinuity")
        if carried and "discontinuity" not in metrics:
            metrics = {**metrics, "discontinuity": carried}    # a history break stays labelled across saves
        interrupted_since = None
        if status in INTERRUPTED:
            interrupted_since = (prev or {}).get("interrupted_since") or now
        last_good = now if status in GOOD else (prev or {}).get("last_good_at")
        s = {"instrument_id": inst["instrument_id"], "timeframe": tf, "symbol": inst["symbol"], "status": status,
             "score": stream_score(status, metrics), "reasons": reasons, "metrics": metrics,
             "last_bar_time": stored_last if stored_last is not None else (prev or {}).get("last_bar_time"),
             "last_good_at": last_good, "interrupted_since": interrupted_since, "updated_at": now}
        if prev is None or prev["status"] != status:
            store.add_event(inst["instrument_id"], inst["symbol"], tf, "STREAM_STATUS",
                            {"from": None if prev is None else prev["status"], "to": status,
                             "codes": [r["code"] for r in reasons]}, now)
        store.save_stream(s)
        return s

    # ---------------- spread ----------------

    def process_spread(self, inst: Dict[str, Any], now: float, profile) -> Dict[str, Any]:
        iid, symbol = inst["instrument_id"], inst["symbol"]
        contract = inst["contract"]
        point = contract.get("point") or contract.get("trade_tick_size")
        try:
            q: QuoteResult = self.source.quote(symbol)
        except Exception as error:
            q = QuoteResult(symbol=symbol, available=False, error={"class": type(error).__name__,
                                                                   "message": str(error)[:200]})
        if q.symbol != symbol:
            out = {"status": QUOTE_INVALID, "reason": f"Quote for {q.symbol!r} returned for {symbol!r}; discarded."}
            store.add_spread(iid, symbol, now, None, None, None, QUOTE_INVALID)
            return out
        if not q.available:
            store.add_spread(iid, symbol, now, None, None, None, QUOTE_UNAVAILABLE)
            return {"status": QUOTE_UNAVAILABLE, "reason": f"No quote: {(q.error or {}).get('class', 'unknown')}."}
        bid, ask = q.bid, q.ask
        if not all(isinstance(v, (int, float)) and v == v and v > 0 for v in (bid, ask)) or ask < bid:
            store.add_spread(iid, symbol, now, bid, ask, None, QUOTE_INVALID)
            return {"status": QUOTE_INVALID, "reason": f"Invalid quote bid={bid} ask={ask}.", "bid": bid, "ask": ask}
        points = round((ask - bid) / point, 2)

        # Baseline: the instrument's own recent valid quote spreads (the quantity being judged); bar spreads
        # only bootstrap it, because MT5 may record bar spreads differently from live quotes.
        baseline = [r["spread_points"] for r in store.spreads(iid, self.config.spread_window)
                    if r["spread_points"] is not None]
        source = "recent quote samples"
        if len(baseline) < self.config.spread_min_samples:
            smallest = min(self.config.timeframes, key=lambda tf: TIMEFRAME_SECONDS[tf])
            bar_spreads = [float(v) for v in store.recent_bar_spreads(iid, smallest, self.config.spread_window)]
            if len(bar_spreads) >= self.config.spread_min_samples:
                baseline, source = bar_spreads, f"{smallest} bar spreads (bootstrap)"
        out: Dict[str, Any] = {"bid": bid, "ask": ask, "spread_points": points, "baseline_source": source,
                               "baseline_samples": len(baseline)}
        if len(baseline) < self.config.spread_min_samples:
            status = SPREAD_UNVERIFIED
            out["reason"] = f"Spread baseline has {len(baseline)} sample(s); {self.config.spread_min_samples} needed."
            sample_status = SPREAD_OK          # still builds the baseline
        else:
            median = statistics.median(baseline)
            mad = statistics.median(abs(v - median) for v in baseline)
            threshold = median + self.config.spread_k * max(1.4826 * mad, 0.1 * median, 1.0)
            out.update(median=round(median, 2), threshold=round(threshold, 2))
            status = SPREAD_ANOMALY if points > threshold else SPREAD_OK
            sample_status = status
            if status == SPREAD_ANOMALY:
                out["reason"] = f"Spread {points} points above threshold {round(threshold, 2)} (median {median})."
                store.add_event(iid, symbol, None, "SPREAD_ANOMALY", {"spread_points": points,
                                                                      "threshold": round(threshold, 2)}, now)
        if q.time is not None and q.time_basis == "UTC":
            age = now - q.time
            out["quote_age_seconds"] = round(age, 1)
            if age > self.config.quote_stale_seconds:
                closed = sessions.market_state(profile, int(q.time), now, 3600) == "CLOSED" if profile else False
                out["quote_stale"] = not closed
        store.add_spread(iid, symbol, now, bid, ask, points, sample_status)
        out["status"] = status
        return out

    # ---------------- roll-up ----------------

    def _rollup(self, inst: Dict[str, Any], streams: Dict[str, Dict[str, Any]], spread: Dict[str, Any], profile,
                now: float, previous: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        worst = max(streams.values(), key=lambda s: SEVERITY.get(s["status"], 5))["status"]
        status = HEALTHY if worst == RECOVERED else worst
        if all(s["status"] == MARKET_CLOSED for s in streams.values()):
            status = MARKET_CLOSED
        reasons: List[Dict[str, Any]] = []
        for tf, s in streams.items():
            for r in s["reasons"]:
                reasons.append({**r, "timeframe": tf})
        if spread["status"] in (SPREAD_ANOMALY, QUOTE_INVALID):
            reasons.append(_reason(f"SPREAD_{spread['status']}", spread.get("reason", "")))
            if SEVERITY.get(status, 0) < SEVERITY[DEGRADED]:
                status = DEGRADED
        elif spread["status"] in (QUOTE_UNAVAILABLE, SPREAD_UNVERIFIED) or spread.get("quote_stale"):
            reasons.append(_reason(f"SPREAD_{spread['status']}" if not spread.get("quote_stale") else "QUOTE_STALE",
                                   spread.get("reason", "Quote is older than the staleness limit.")))
        scores = [s["score"] for s in streams.values() if s["score"] is not None]
        score = round(statistics.mean(scores), 1) if scores else None
        if score is not None:
            score -= {SPREAD_ANOMALY: 10.0, QUOTE_INVALID: 5.0}.get(spread["status"], 0.0)
            score = round(max(0.0, score), 1)
        recovered = [tf for tf, s in streams.items() if s["status"] == RECOVERED]
        detail = {"streams": {tf: {"status": s["status"], "score": s["score"],
                                   "last_bar_time": s.get("last_bar_time"),
                                   "codes": [r["code"] for r in s["reasons"]]} for tf, s in streams.items()},
                  "spread": spread, "recovered_timeframes": recovered,
                  "sessions": sessions.session_summary(profile, self.config.profile_timeframe),
                  "minimum_stream_score": min(scores) if scores else None}
        health = self._health_record(inst, status, score, reasons, detail, now)
        if previous is None or previous["status"] != status:
            store.add_event(inst["instrument_id"], inst["symbol"], None, "HEALTH_STATUS",
                            {"from": None if previous is None else previous["status"], "to": status}, now)
        store.save_health(health)
        self._write_registry(inst, health, streams, profile)
        return health

    def _health_record(self, inst: Dict[str, Any], status: str, score: Optional[float],
                       reasons: List[Dict[str, Any]], detail: Dict[str, Any], now: float) -> Dict[str, Any]:
        return {"instrument_id": inst["instrument_id"], "symbol": inst["symbol"], "status": status, "score": score,
                "reasons": reasons, "updated_at": now,
                "detail": {**detail, "classification": inst.get("classification"),
                           "selection_status": inst.get("selection_status"),
                           "contract": {k: inst.get("contract", {}).get(k) for k in
                                        ("digits", "point", "trade_tick_size", "trade_contract_size",
                                         "volume_min", "volume_max", "volume_step")},
                           "assets": inst.get("assets")}}

    def _write_registry(self, inst: Dict[str, Any], health: Dict[str, Any], streams: Dict[str, Dict[str, Any]],
                        profile) -> None:
        if not self.write_registry:
            return
        if streams:
            availability = {tf: ("AVAILABLE" if s["status"] in (HEALTHY, RECOVERED, DEGRADED, MARKET_CLOSED)
                                 else s["status"]) for tf, s in streams.items()}
            verified = [tf for tf in self.config.timeframes if availability.get(tf) == "AVAILABLE"]
            sess = sessions.session_summary(profile, self.config.profile_timeframe)
        else:
            availability = {tf: health["status"] for tf in self.config.timeframes}
            verified, sess = [], None
        crypto_registry.record_data_status(
            inst["instrument_id"], verified_timeframes=verified, data_availability=availability,
            data_quality={"status": health["status"], "score": health["score"],
                          "assessed_at": datetime.fromtimestamp(health["updated_at"], timezone.utc)
                          .isoformat(timespec="seconds"), "source": "crypto_data engine"},
            sessions=sess)
