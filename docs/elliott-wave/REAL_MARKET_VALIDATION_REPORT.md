# Real-Market Validation Report (Gates 7, 8, 10)

**Date:** 2026-12-25. This is a market holiday: FX, metals and indices were closed, and the last completed bars are from 2026-12-24.
**Base commit:** `048fc60` plus the working-tree fixes listed in `REMEDIATION_CHANGELOG.md` (section "Validation phase").
**Rulebook in use:** `rulebook_1.1.0-proposed.json` (`ecf79c04…`, status `DESIGN_FOR_REVIEW`). Rulebook 1.0.0 is unchanged (`fd09f92d…`).
**Data:** GENUINE broker history from the user's MetaTrader 5 terminal (build 6416, demo account). It was read through Elliott's `ReadOnlyMT5Port`. No synthetic data appears in this report.

## 1. Safety preconditions (verified before any terminal access)

| Check | Result |
|---|---|
| The port refuses forbidden calls | Probe: `order_send`, `order_check`, `positions_get`, `orders_get`, `initialize`, `login`, `shutdown` → all 7 raised `ForbiddenCallError` |
| Host execution modules unreachable from the harness | Import blocker for `services.execution_service`, `services.mt5_gateway`, `api_platform`, `services.trading_pipeline`, `services.platform_runtime`, `services.account_service`, `main`. None was loaded. |
| MetaTrader5 order/position/account/history/`symbol_select`/market-book functions | Replaced with tripwires that raise. 0 tripwire exceptions in `rm_fetch.log`, `rm_validate.log`, `rm_replay.log`. |
| Credentials | `mt5.initialize()` was called with no login, password or server, attaching to the already-running terminal. Only build, connected, trade_allowed and maxbars were recorded. |
| Market Watch side effects | `symbol_select` disabled. Visibility before and after was identical for all 13 symbols fetched (6 were not visible and stayed not visible). |
| Production DB | Harness DBs in the scratchpad only. `tradepilot.db` SHA-256 `dc650af8…378f`, 1,613,824 bytes: unchanged. |

## 2. Operational incident: shared-terminal stalls (P1, open)

The user's TradePilot backend (port 8000) shares the same terminal. Twice during long harness sessions, `/health` on that backend stopped answering for 8–15 s. This happened during history requests for symbols outside Market Watch (US500 W1, EURNZD W1 and AAPL W1 territory) and while three of my MT5 clients were attached at once.

What I did about it:
- I stopped my own processes immediately.
- I added an in-process watchdog and an external watchdog that kills the harness if `/health` fails twice.
- I moved to one short fetch session followed by offline analysis.
- The external watchdog fired twice and released the terminal both times. The user's app recovered within about 5 s each time.

No order, position or account function was involved. This is an availability and operational defect of scanning on a shared terminal, not a data-integrity defect.

**Consequence:** a full-universe scan (13,040 symbols, mostly equities and ETFs outside Market Watch) on the terminal the trading app uses was **not** attempted. It must not be attempted until the scanner has per-call timeouts, throttling, or a dedicated terminal.

Not fetched because of this: US500 W1, EURNZD W1, DE40 (all timeframes), AAPL and NVDA (equities; the fetch was killed at AAPL W1).

## 3. Broker universe (discovery)

The broker reports 13,040 symbols, and discovery received all 13,040 (`complete=True`). The earlier figure of 13,087 is out of date; the universe has changed.

| Category | Symbols |
|---|---|
| EQUITIES | 7,138 |
| ETFS | 5,736 |
| FX | 126 |
| INDICES | 26 |
| METALS | 14 |

44 symbols are visible in Market Watch. JP225, BTCUSD, ETHUSD, USOIL and UKOIL do not exist at this broker.

## 4. Gate 7: historical analysis on real data

Two independent runs:

**Run A: live direct port.** `rm_validate.py` read 600 bars per stream through the port and analysed them immediately.
- 79 streams across 10 symbols (XAUUSD, XAGUSD, EURUSD, GBPUSD, USDJPY, AUDUSD, EURGBP, EURJPY, GBPJPY, EURNZD), M1 to W1.
- All 79 ANALYSED, all deterministic, 0 invariant violations.
- Analysis time: 80 / 343 / 788 ms (min / median / max).
- Stopped by the watchdog incident in section 2.

**Run B: single short fetch, then offline analysis.** `rm_fetch.py` followed by `rm_offline.py`.
- 104 streams requested, 13 symbols × 8 timeframes: METALS 2, FX majors 4, FX crosses 4, INDICES 3.
- Results:

| Metric | Result |
|---|---|
| Streams analysed | **102** (2 not fetched: US500 W1, EURNZD W1; see section 2) |
| Deterministic, two fresh engines produce the same `output_hash` | 102 / 102 |
| Invariant violations | **0** |
| Unknown rule ids | 0 |
| Raw integrity on 1,000 raw bars per stream: duplicates, non-monotonic times, misaligned open times, invalid OHLC, non-positive prices, negative volume or spread | all **0** |
| Contradictory or collapsed duplicates (new port check) | 0 / 0 |
| Forming bar excluded from analysis | 102 / 102 |
| Non-weekend gaps reported by the quality report | 292 across 102 streams, mostly holidays and index session breaks. The largest step is about 56 days on USTEC/US30 W1 and D1 (a broker history gap). Gaps are reported, never filled. |
| Terminal-limited stream (fewer bars than requested) | 1 |
| Freshness | `UNKNOWN_OFFSET` on all 102, because no broker UTC offset is configured (spec E3) |
| Profile status | Classic: VIABLE 100, DOMINANT 2. Modern: VIABLE 102. |
| Search-limited profiles | 4, none of them DOMINANT |
| Disputed interpretations | 3,458 recorded, all unranked (invariant-checked) |
| Analysis time per 600-bar stream | 103 / 375 / 464 / 493 ms (min / median / p95 / max); 70.9 s CPU for 102 streams |
| Terminal fetch time (port `rates` + raw 1,000 bars) | median 9 ms, p95 76 ms, max 0.40 s in the final session. Earlier sessions reached 2.1 s (AAPL D1) and 9.9 s (US500 D1) before stalling. |

Invariants checked on every snapshot:
- pivot `index ≤ known_at_index ≤ watermark`;
- candidate knowledge index at or below the watermark;
- no DISPUTED or unranked candidate in primary or alternates;
- no score on a disputed interpretation;
- no DOMINANT status under a search limit;
- no probability, confidence or win-rate field;
- every Fibonacci record carries pages and a reference;
- every rule id belongs to the rulebook gates (or is an `OBS_`/`CHILD_` observation).

**Gate 6 (identification and ranking on real data).**
- Classic primaries: C11 30, C15 26, C12 17, C16 11, C08 9, C05 4, C01 2, C17 2, C18 1.
- Modern primaries: M04 40, M02 33, M05 19, M07 5, M01 2, M03 2, M06 1.
- No primary carried a hard-gate FAIL. Disputed interpretations were never ranked.
- No accuracy or profitability claim is made: there is no ground truth for "correct" wave counts.

## 5. Gate 8: no-lookahead replay on real data

Eight genuine streams were replayed (EURUSD H1, XAUUSD M15, US30 H4, EURJPY M5, GBPUSD W1, USTEC D1, GBPJPY M1, XAGUSD M30). Each stream was cut every 15 bars from bar 300 to 599, giving 20 cuts per stream and 160 cuts in total.

| Leakage counter (all streams) | Total |
|---|---|
| State leak (fresh engine vs re-used engine) | 0 |
| `as_of` analysis ≠ truncated analysis | 0 |
| Output changed when 120 random future bars were appended (with `as_of`) | 0 |
| Pivot known after the cut | 0 |
| Pivot confirmed on its own bar | 0 |
| Pivot revised or vanished between cuts | 0 |
| Candidate knowledge after the cut | 0 |
| Fibonacci "realised" evidence after the cut | 0 |
| Channel available after the cut | 0 |

Research setups evaluated across the replays: 12–25 per stream.

## 6. Gate 10: multi-timeframe as-of join

- **As-of join:** 20 genuine EURUSD H4 snapshots were saved to an isolated store. EURUSD H1 knowledge times were then joined against them: 16 pairs, 0 joins to a higher-frame snapshot with knowledge after the lower-frame bar, 0 missing.
- **MTF matrix defect (P2, fixed):** see `REMEDIATION_CHANGELOG.md` DEF-V3. The matrix labelled frames "fresh" or "stale" from broker-clock bar times. Rows now report `UNKNOWN_OFFSET` unless the time basis is UTC. Browser re-check after the fix: all frames read "unknown".
- **Higher-frame links:** on real EURUSD the links were UNKNOWN (no confirmed parent-pivot containment), shown as such, and never used as directional evidence.

## 7. Not validated

- **Live arrival of a new candle:** markets were closed on 2026-12-25, so none was observed. Incremental re-scan and correction quarantine were tested with a fake terminal only.
- **Equities, ETFs, DE40, and W1 for US500/EURNZD:** see section 2.
- **Broker UTC offset:** unknown, so absolute freshness cannot be judged.

## Evidence files (scratchpad, not in the repo)

All are in `C:\Users\Athul T V\AppData\Local\Temp\claude\s\289179403691\scratchpad\`:
- harness scripts: `rm_safety.py`, `rm_fetch.py`, `rm_offline.py`, `rm_validate.py`, `ext_watchdog.py`;
- results: `rm_offline.json`, `rm_rows.jsonl`;
- logs: `rm_fetch.log`, `rm_offline.log`.

Commands, with exit codes:
- `python -u rm_fetch.py` with the external watchdog: exit 1 in two sessions (killed by the watchdog); the final session's cache was saved per symbol.
- `python -u rm_offline.py`: exit 0.
