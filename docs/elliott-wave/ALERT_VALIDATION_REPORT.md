# Alert Validation Report (Gate 11)

**Delivery:** in-app only. The path is outbox → `notification_service.publish` → WebSocket and the Alerts centre. **No Telegram, email or push provider exists or is configured, so external delivery is NOT claimed.**

**Tests:**
- `test_alert_catalogue.py` (4) and `test_remediation_features.py` (14): 18 passed.
- Alert-related integration tests in the full suite: passed.

**Real-data run:** the real `Scanner` over genuine cached MT5 bars, 13 symbols × D1/H4/H1/M15, isolated QA store. See the volume finding below.

## The 29 required categories

| # | Category | Status | Implementation / evidence |
|---|---|---|---|
| 1 | New eligible wave formation | IMPLEMENTED | PATTERN_FORMATION "new <template>" |
| 2 | Pattern formation | IMPLEMENTED | PATTERN_FORMATION |
| 3 | Wave confirmation | IMPLEMENTED | WAVE_CONFIRMATION on stage advance |
| 4 | Wave completion | IMPLEMENTED | WAVE_CONFIRMATION, final stage |
| 5 | Mandatory-rule invalidation | IMPLEMENTED | INVALIDATION |
| 6 | Disputed structural transition | IMPLEMENTED | certainty change to DISPUTED |
| 7 | Fibonacci zone approach | IMPLEMENTED | quote-based, FIBONACCI_ZONE |
| 8 | Fibonacci touch | IMPLEMENTED | FIBONACCI_ZONE |
| 9 | Fibonacci rejection | IMPLEMENTED | FIBONACCI_ZONE (seen on real XAUUSD M15) |
| 10 | Channel approach | **NOT IMPLEMENTED** | No source threshold for "approach"; it would need a user-defined distance parameter |
| 11 | Channel wick excursion | IMPLEMENTED (this phase) | latest bar only, deduplicated by (channel, type, index); `test_channel_wick_excursion_alert_once` |
| 12 | Sustained channel break | IMPLEMENTED | condition key unchanged from the earlier version |
| 13 | Channel re-entry | IMPLEMENTED (this phase) | distinct condition key from the break |
| 14 | Research-setup qualification | IMPLEMENTED | "simulation only" |
| 15 | Research-setup rejection / cancellation | IMPLEMENTED (this phase) | tracked setups only (WATCH or SIMULATED_QUALIFIED → REJECT or CANCELLED) |
| 16 | Research-setup expiry | IMPLEMENTED (this phase) | WATCH → EXPIRED |
| 17–21 | Scenario creation / revision / confirmation / invalidation / expiry | IMPLEMENTED | SCENARIO |
| 22 | MT5 connection failure | PARTIAL | raised at discovery only |
| 23 | Missing history | PARTIAL | stream states (WAITING_FOR_HISTORY, INSUFFICIENT_HISTORY) plus the aggregate COVERAGE alert. No per-symbol alert, to avoid flooding across 13k symbols. |
| 24 | Stale quote | PARTIAL | NO_LIVE_QUOTE state and reason; no per-symbol alert |
| 25 | Data gap | PARTIAL | gaps in the quality report and diagnostics; no per-symbol alert |
| 26 | Symbol-universe change | IMPLEMENTED | instrument events |
| 27 | Scan failure | IMPLEMENTED | DATA_HEALTH |
| 28 | Coverage degradation | IMPLEMENTED | COVERAGE |
| 29 | Scanner recovery | IMPLEMENTED | "coverage recovered" (seen in the browser) |
| — | History quarantine (spec C5) | IMPLEMENTED (this phase) | DATA_HEALTH "history quarantined" |

**Totals:** 24 implemented (including 4 added this phase: 11, 13, 15, 16), 4 partial (22–25), 1 not implemented (10). Total 29; rows 17–21 count as five categories.

## Deduplication and lifecycle

- Alerts are deduplicated by stable condition key and repeat count.
- The lifecycle (read, acknowledge, snooze, resolve) was exercised through the API by the existing integration tests.
- The browser showed the acknowledge, snooze and resolve controls.

## Finding: first-scan alert volume (P2, open; policy decision needed)

The first scan of 52 genuine streams produced **757 alerts**:
- PATTERN_FORMATION 312
- SCENARIO 312
- CHANNEL 97
- FIBONACCI_ZONE 34
- COVERAGE 1
- DATA_HEALTH 1

That is about 14.6 alerts per stream. Each alert is a distinct condition, so deduplication works as designed. At universe scale (13,040 symbols × 3 timeframes) the first scan would produce on the order of 500k alerts, which defeats the spec's anti-flood intent (master prompt: "so one condition cannot flood the user").

Recommendation: do not alert on the baseline. Suppress formation and scenario alerts on the first analysis of a stream, or summarise them. This changes alert semantics, so it was not changed without approval.

## Safety

Every alert message carries "Analysis only; no order is implied". Setup alerts say "simulation only". No alert triggers any action.
