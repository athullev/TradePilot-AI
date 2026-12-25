# Broker Time and Market Data Freshness Report (Phase 3)

**Base:** `15957d9` (Phase 2). **Status:** code and synthetic tests PASS. **Live advancing-candle validation:** NOT PERFORMED; it is BLOCKED in Phase 8.

## 1. Previous behaviour

- Only a fixed `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS` existed. There was no daylight-saving support, so a broker on EET/EEST time would be one hour wrong for half the year.
- A bar's close was computed as `utc_open + seconds`. That is wrong for a D1 bar spanning a DST change.
- The last returned bar was **always** treated as forming. On a closed market this discarded a complete bar. It was conservative, but it hid the latest completed candle.
- Freshness was either `UNKNOWN_OFFSET` or a host-clock comparison. It could not tell a market that had stopped from a feed that was lagging.
- Out-of-order rows were silently sorted, and misaligned bar opens were not detected.

## 2. Time model (`broker_time.py`, new)

| Mode | Configuration | Behaviour |
|---|---|---|
| `IANA` | `TRADEPILOT_MT5_SERVER_TZ=Europe/Athens` (any IANA zone; `tzdata` is installed) | DST-aware conversion per bar. Wall times that are nonexistent (spring forward) or ambiguous (fall back) are flagged and counted in `dst_flags`. |
| `FIXED_OFFSET` | `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS=2` (−14…14) | constant offset |
| `UTC` | `TRADEPILOT_MT5_SERVER_TZ=UTC` or offset `0` | identity, explicitly stated |
| `UNKNOWN` | nothing configured, or an **invalid** value | Times stay `BROKER_SERVER_CLOCK`. An invalid setting is **not** replaced by UTC. |

Precedence: TZ, then fixed offset, then the host gateway's offset, then UNKNOWN. The configured mode is shown in `GET /status` (`broker_clock`) and in every stream's quality report.

**Broker time and UTC are kept separate.** `RatesResult.last_server_open` and `server_now` stay on the server clock. Bar `time` and `available_at` are UTC when the clock is known. **`available_at` is converted from the server close time**, so the 23-hour and 25-hour DST days are correct.

## 3. Candle completion and freshness

- **Completion** is judged against the **latest tick time on the server clock**. The scanner fetches one quote per symbol before history. A bar is complete when `server_now ≥ open + timeframe`. With no tick, the last bar stays forming. **This needs no UTC offset and uses no host clock, so it cannot introduce look-ahead.**
- **Freshness states** (`classify_freshness`):

| State | Condition |
|---|---|
| LIVE | quote current (UTC-verified), history lag ≤ 1 bar, and the stream **advanced** since the previous pass |
| FRESH | as LIVE, but not observed advancing |
| DELAYED | history lags the latest quote by 2–3 bars |
| STALE | lag > 3 bars. Offset-free, so detectable even with an unknown offset. |
| MARKET_CLOSED | history consistent with the last quote, but the quote is old (UTC-verified) |
| UNKNOWN_OFFSET | history consistent with the quote; whether the quote is current is unknown. **Never shown as fresh.** |
| NO_QUOTE | no tick available |

- **Integrity counters** in the quality report: `out_of_order` (rows sorted and counted), `misaligned` (opens not aligned to the timeframe on the server clock), `duplicates_collapsed`, `dst_flags`, gaps, `last_gap` and weekend closures.
- Contradictory duplicates and historical revisions still **quarantine** the stream (DEF-V1, unchanged).

## 4. Tests

`tests/elliott_wave/test_broker_time.py`: **10 passed.**

| Requirement | Test |
|---|---|
| UTC, positive and negative offsets | `test_utc_positive_and_negative_fixed_offsets` |
| DST transitions (Athens spring/fall, New York), nonexistent and ambiguous wall times | `test_iana_daylight_saving_offsets_and_transitions` |
| Never assume UTC; invalid config → UNKNOWN | `test_clock_configuration_never_assumes_utc` |
| DST day bar close | `test_bar_spanning_dst_change_gets_true_utc_close` (23-hour day) |
| Incomplete candle, close boundary, unknown tick | `test_candle_completion_uses_server_clock` |
| Out-of-order, misaligned | `test_out_of_order_and_misaligned_rows_are_reported` |
| Delayed, stale, closed, live, unknown freshness | `test_freshness_states`, `test_quality_report_uses_server_clock_and_keeps_unknown_unknown` |
| Weekend gaps, holidays, missing bars | `test_weekend_closure_and_holiday_gap` |
| MTF as-of / no look-ahead (knowledge time = converted close, never after the tick) | `test_snapshot_knowledge_time_is_converted_close_no_lookahead` |
| Duplicates, historical revisions, quarantine | `test_data_revisions.py` (6) |
| As-of joins | existing `test_integration.py::test_snapshot_published_and_mtf_join` |

**Fixture correction:** `test_data_revisions.py` built bars labelled with UTC hours while its fake terminal ticks on UTC+2. Its "newly arrived" bar therefore opened **after** the latest tick. The new completion rule correctly refused to treat that future bar as complete. The fixture now builds bars on the fake's server clock, ending 4 hours before the tick. The assertions are unchanged.

**Full repository suite:** **1525 passed, 0 failed, 0 skipped. Exit 0.**

## 5. Not validated

- **A genuinely advancing live candle on a real terminal.** On 2026-12-25 markets were closed. A closed market is not reported as a live-candle pass.
- **The broker's actual time zone is not known to me.** The operator must configure it, for example `TRADEPILOT_MT5_SERVER_TZ=Europe/Athens` if the broker runs EET/EEST. Until then every stream reports `UNKNOWN_OFFSET`, which is correct, and staleness detection works only from the lag against the latest tick.
