# Alert Quality and Delivery Report (Phase 2)

**Base:** `e2dce1e` (Phase 1). **Status:** PASS (code-level, synthetic tests and genuine cached-data re-measurement).

## 1. Why the first scan produced 757 alerts

`derive_events(prev, new)` diffs consecutive snapshots of one stream. For a stream's **first** snapshot `prev` is `None`, so every candidate (primary and alternates, both profiles), every scenario, every channel event on the latest bar and every zone touch looked "new". On 52 genuine streams that gave:

| Category | Alerts |
|---|---|
| PATTERN_FORMATION | 312 |
| SCENARIO | 312 |
| CHANNEL | 97 |
| FIBONACCI_ZONE | 34 |
| Operational | 2 |

These were pre-existing conditions, not changes. Deduplication worked as designed, because each alert was a distinct condition.

## 2. Changes

| # | Requirement | Implementation |
|---|---|---|
| 1 | First-scan backlog suppression | Events from a stream's first snapshot get `baseline=True`. They are stored with state **`BASELINE`** and delivery state `BASELINE_NOT_SENT`: no outbox row, not unread, and still queryable (`state=BASELINE`). Preference `baseline_first_scan` (default true) can turn this off. |
| 2 | Stable identifiers | Unchanged and verified: `condition_key` (stable per condition) plus `alert_key` (condition, snapshot and preview), which is UNIQUE |
| 3 | Duplicate detection | Same condition and snapshot → rejected. Same condition within the cooldown → folded into `repeat_count`, escalating to warning after 3 repeats. |
| 4 | Lifecycle states | NEW, READ, ACKNOWLEDGED, SNOOZED, RESOLVED, plus **BASELINE, EXPIRED, SUPERSEDED**. The default feed shows active states only; others are available with `state=` or `active_only=false`. |
| 5 | Expiry | `expires_at` per alert. Informational alerts expire after a timeframe-scaled lifetime: formation, confirmation, scenario and setup 20 bars; channel 10; zone 5; preview 1 bar; data info 24 h. **Invalidation and warning or critical alerts never expire automatically.** |
| 6 | Scenario invalidation alerts | Kept. A scenario that becomes INVALIDATED or EXPIRED gives a warning (priority 1) and **supersedes** that scenario's earlier active alerts. |
| 7 | Setup cancellation alerts | Kept from the earlier phase (WATCH or SIMULATED_QUALIFIED → REJECT, CANCELLED or EXPIRED; "simulation only") |
| 8 | Channel events | Kept: wick excursion, sustained break and re-entry, on the latest bar only |
| 9 | Data-health alerts | New aggregated per-pass alerts: "N streams returned no history" (warning, priority 1) and "N new data gaps" (info). The list goes in the message and the key is a hash of the set, so repeated passes fold instead of re-alerting. The per-call "MT5 access paused" alert comes from Phase 1. Quarantine alerts are unchanged. |
| 10 | Priority / severity | `priority` 1 = warning or critical on invalidation, data, coverage or scenario. 2 = confirmation, completion, setup, sustained break or scenario status. 3 = informational. API filter: `priority_max`. |
| 11 | Cooldown | Per-category cooldown preference `category_cooldown_seconds`: formation and scenario 24 h, zone and channel 1 h, other categories 15 min (`cooldown_seconds`) |
| 12 | Configurable thresholds | Only `zone_approach_fraction` (an existing UI preference, labelled preview). **Channel approach stays unimplemented**: the sources give no threshold, and one was not invented. |
| 13 | Auditability | New table `ew_alert_audit`: every transition (creation, read, acknowledge, snooze, resolve, expire, supersede) with reason and time. `GET /api/v1/elliott-wave/alerts/{id}/audit`. Alerts are never deleted. |

**Schema:** `SCHEMA_VERSION` 2 adds `priority`, `expires_at` and `baseline` to `ew_alerts`, plus `ew_alert_audit`. The migration is **additive and idempotent** (`ALTER TABLE ADD COLUMN` only if missing) and applies only to the Elliott store, never to `tradepilot.db`.

**Delivery:** the in-app path is unchanged (outbox → `notification_service.publish` → WebSocket and Alerts centre). Only non-baseline alerts are queued. Telegram, email and push are **not implemented**. They remain future integrations with no credentials or accounts.

## 3. Validation

| Scenario | Evidence | Result |
|---|---|---|
| Initial scan | `test_first_snapshot_is_baseline_not_notified`, `test_high_volume_first_scan_produces_no_active_alerts` (60 streams → 300 baseline, 0 active) | PASS |
| Change after baseline notified and delivered | `test_change_after_baseline_is_notified_and_delivered` | PASS |
| Important alerts never suppressed | `test_invalidation_and_data_alerts_are_never_baselined` | PASS |
| Duplicate suppression and cooldown | `test_duplicate_and_category_cooldown` | PASS |
| Expiry | `test_informational_alerts_expire_important_ones_do_not` | PASS |
| Cancellation by invalidation / scenario change | `test_invalidation_supersedes_alerts_of_that_count`, `test_scenario_invalidation_supersedes_its_zone_alerts` | PASS |
| Repeated scans and restart recovery | `test_repeated_scans_and_restart_create_no_duplicate_alerts` (FakeMT5) | PASS |
| Missing market data | `test_missing_market_data_raises_one_aggregated_alert` | PASS |
| Priority, audit, preference | `test_priority_classes`, `test_operator_actions_are_audited`, `test_baseline_can_be_disabled_by_preference` | PASS |

`tests/elliott_wave/test_alert_quality.py`: **13 passed.**

One existing test changed its expectation on purpose: `test_integration.py::test_scan_generates_formation_alerts` asserted the old first-scan notifications. It now asserts that the formations are recorded as BASELINE, not delivered and not active. The assertion is stricter, not weaker.

**Genuine-data re-measurement** (same cached MT5 bars as 2026-12-25; 13 symbols × D1/H4/H1/M15; offline, no terminal; `qa_populate.py`):

| | Before | After |
|---|---|---|
| Alerts created | 757, all NEW and delivered | 757: **755 BASELINE + 2 NEW** |
| Delivered | 757 | **2** ("universe changed", "coverage recovered") |

**Full repository suite:** `python -m pytest -q -p no:cacheprovider` → **1515 passed, 0 failed, 0 skipped. Exit 0.**

## 4. Limitations

- Alert volume on genuine **advancing** data (non-baseline changes per new bar) was not measured, because markets were closed. That is part of Phase 8.
- No external delivery channel.
