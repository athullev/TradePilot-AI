# Elliott Wave Remediation Changelog

**Branch:** `feature/elliott-wave-intelligence` (local only; not pushed, not merged)
**Base:** `fba6a10` (M0–M13 implementation)
**Design:** `APPROVED_REMEDIATION_DESIGN.md`, approved with decisions U-5 and U-9 and the rulebook-versioning instruction.
**Rulebook:** `rulebook_1.1.0-proposed.json` (SHA-256 `ecf79c04…8d34`). `rulebook_1.0.0-proposed.json` is preserved byte-identical (SHA-256 `fd09f92d…6e23`). `manifest.verify_rulebook` checks both files.

## Commits

| Commit | Scope |
|---|---|
| `4d1752a` | P0/P1: structural source-conformance fixes, disputed alternatives, rulebook 1.1.0-proposed |
| `891599d` | P2: source-mapped missing features (FA/FAz, FX X1/X2, K7, channel/setup alerts, 13/17 extensions, relative degree, freshness, symbol identity) |
| `cd886e5` | P3: performance memoisation, disputed-interpretation UI, frontend code split |
| *(final docs commit)* | Audit, design and remediation documents; the 17-wave regression test |

## Governing invariants (enforced by tests)

- A disputed alternative never becomes a verified count. DISPUTED records go to the unranked `disputed` list, and a child supported only by a disputed reading is `UNCERTAIN` with `disputed` tags. Its parent carries `CHILD_<label> DISPUTED`.
- A corrective triangle is never taken for an impulse because its geometry resembles a diagonal. Diagonal type 1 needs an explicit placement gate (DIAG1POS / MDIAG1POS); in roles B, X, 4, 2 or Y the triangle is the only reading.
- Wave role context is kept during recursive validation. Roles bind at every child, and the role-unknown case stays conditional.
- Each acceptance or rejection is traceable to a rulebook gate with source pages. New gates DIAG1POS and MDIAG1POS are class H, citing p12–13 and p36.
- No guideline was promoted to a hard gate, and no structural rule was demoted to a ranking preference. The near miss (DEF-24) is an `OBS_*` observation and does not change the outcome.
- No Fibonacci thresholds were invented. Tolerance τ = max(2 ticks, 0.02·L) is the existing class-E parameter, reused.
- Ranking scores stay separate from structural validity, and disputed items are unranked.
- Causality is preserved. FA/FAz anchors use only pivots before the correction. K7 records `available_at_index`. Channel breaks and research setups use only completed bars after the knowledge index. Memoisation caches reset on every `run_scale`.

## Changes by defect

| Defect | Severity | Change | Source | Files | Tests |
|---|---|---|---|---|---|
| DEF-01 / DEF-25 / SC-01 | High | Placement gate for diagonal type 1. Classic: 5/C pass; 1 is FAIL with alternative `DISPUTED_DIAG1_WAVE1` (U-1/U-2, SC-15); A is FAIL; others FAIL. Modern: 1 passes (Modern accepts diagonals in wave 1, p23). Role unknown stays PENDING. A correct triangle in 4/B/X is no longer downgraded by a spurious C05 witness. | p12–13, p23, p36 | `predicates.py` (DIAG1POS, MDIAG1POS), `classic.py`, `modern.py`, rulebook 1.1.0 | `test_source_remediation.py` T-1, T-2, T-3 |
| DEF-21 | High | A triangle as terminal Y or Z of a combination is now a DISPUTED witness (`DISPUTED_TERMINAL_COMBINATION_TRIANGLE`), not a plain FAIL. C16/C17 with a terminal triangle become disputed interpretations: unranked and never verified. | p20–21 (figure T21), spec B3 | `predicates.TRI`, `leaf.py`, `validator.py` | T-4 |
| DEF-03 | Medium | The CLEAR4 1/A overlap exception is limited to C01, MB_IMPULSE and C07 (`CLEAR4_EXCEPTION_SCOPE`). Extensions C02–C04, Impulse 2 (M01) and wave 3 never receive it (U-9). | p10, p12 | `predicates.py`, `validator.py` | T-5 |
| DEF-04 | Medium | The p10 exception is reachable. With role 1/A known, the result is DISPUTED (`DISPUTED_ROLE_1A_EXCEPTION`). With the role unknown, it is CONDITIONAL. A child that relies on it is never VERIFIED (U-9). | p10, spec B17 | `predicates.CLEAR4`, `leaf._witness_outcome` | T-5 |
| DEF-22 | Medium | ROLE12 in 5/C gives FAIL plus `DISPUTED_OBSERVED_TERMINAL_VARIANT`. The Classic rejection itself is unchanged. | p13–14, spec B5/B8 | `predicates.ROLE12` | T-6 |
| DEF-23 | Low | ELON FAIL records the alternative `DISPUTED_B_NOT_BEYOND_ORIGIN` (C20, M05). | spec B5 | `predicates.ELON` | T-7 |
| DEF-24 | Low | `OBS_FIFTH_EXCESS` observation (excess, L5, τ, `near_miss_candidate`) for impulse and failure families. Evidence only. | p14, spec B9 | `validator.py` | T-8 |
| DEF-09 | Low | Developing `NOTBEYOND5` watcher for C07 at the wave-3 extreme (strict, wick). | spec C5 | `template.py` | T-9 |
| DEF-06 | Medium | FA/FAz targets are generated only when the five preceding swings pass this profile's own impulse gates (not rejected, not disputed). Only earlier pivots are used. FAz applies to zigzags only. | p33, spec D11 | `fibonacci.py`, `counting._prior_impulse` | `test_remediation_features.py` |
| DEF-07 | Low | FX targets for X1 and X2 of triple structures (`FX[X1]`, `FX[X2]`). The ids used by doubles are unchanged. | p34, spec D12 | `fibonacci.py` | features |
| DEF-11 (K7) | Medium | The double/triple zigzag channel is built from the verified W child's first three confirmed finer pivots, and `available_at_index` is recorded. | p31, spec D5 | `counting._k7_anchors` | features |
| DEF-08 | Medium | Channel break events and the D7 third-leg research setup are computed for displayed counts. CHANNEL alerts fire only for a sustained break on the latest bar. RESEARCH_SETUP alerts fire only for a new SIMULATED_QUALIFIED setup. Analysis only, with no order path. | p43–45, spec D4/D7 | `engine.py`, `alerts.py` | features |
| DEF-12 | Medium | 13- and 17-wave extensions are resolved by recursive grouping of the extended slot within the same finer-scale swings. | p11 "5, 9, 13 or 17 waves", spec B3 | `leaf.py` | `test_def12_*` (13, 17, negative overlap) |
| DEF-13 | Low | Each candidate carries a relative degree record (scale ordinal). The p8 degree names are listed but an absolute degree is never inferred. | p8, spec A2/C6 | `records.relative_degree`, `engine.py` | features |
| DEF-15 | Low | With `BROKER_SERVER_CLOCK` (unknown UTC offset), `stale=None` and `freshness="UNKNOWN_OFFSET"`. Staleness is judged only on a UTC basis. | spec E3 | `mt5_port.quality_report` | features |
| DEF-16 | Low | `resolve_symbol`: an exact name maps. Otherwise the result is UNMAPPED (zero or one similar name, offered as a suggestion only) or AMBIGUOUS (several). A similar name is never substituted. | spec E2 | `scanner.py` | features |
| DEF-17 | Medium | Per-pass memoisation of witnessed kinds and prior-impulse anchors, plus an integer near-miss comparison. Proven result-neutral. | spec C9 | `counting.py`, `leaf.py`, `validator.py` | `test_def17_*` |
| DEF-19 | Low | Elliott page lazy-loaded; React and chart vendors split. Disputed interpretations are shown as unranked and labelled "not a valid confirmed count", with their conflict tags. | — | `App.tsx`, `ElliottWavePage.tsx`, `elliottWave.ts`, `vite.config.ts` | `elliottWave.test.ts` |
| Infra | — | `.gitattributes` stores `rulebook_*.json` as `-text`, so a CRLF checkout cannot break the rulebook digest. | — | `.gitattributes` | manifest test |

## User decisions applied

- **U-5 (Modern scope).** Modern stays limited to M01–M07 at top level, with MB_* bases reference-only (`top_level=False`). The theory (p9, p23) describes Modern as Classic plus extra patterns; TradePilot deliberately does not add Classic templates to Modern. This is recorded in the rulebook 1.1.0 `MODERN.scope_note` and remains source conflict SC-05.
- **U-9 (top-level exception).** Applied only with an explicitly known role and only for C01, MB_IMPULSE and C07. Never for extensions, Impulse 2 or wave 3. Unknown role → conditional or disputed, never verified.
- **Rulebook versioning.** `version_history` in 1.1.0 lists every changed rule with before/after values. `source_mapping_changed: false`: no source page reference was altered.

## Not changed (deliberately)

- Analysis-only mode, MT5 permissions, order paths: untouched.
- Production database `tradepilot.db`: hash unchanged (`dc650af8…378f`, 1,613,824 bytes).
- Master (`08b0754`) and the locked worktree: untouched.

## Validation phase (2026-12-25): defects found and fixed

All fixes stay inside Elliott scope. Each fix has a regression test that failed first or exercises the new path. Full suites after the fixes: Elliott 568/568, repository 1488/1488, frontend 43/43.

| ID | Severity | Defect | Fix | Source | Files | Regression tests |
|---|---|---|---|---|---|---|
| DEF-V1 | P2 | The scanner silently accepted revised historical bars: incremental reuse overwrote confirmed history. Contradictory duplicate timestamps were not rejected. | `ReadOnlyMT5Port.rates` rejects contradictory duplicates (`CONTRADICTORY_DUPLICATE`, no bars) and collapses identical repeats (`duplicates_collapsed`). The scanner compares the new window with the previous snapshot's bars. Any change sets the stream to `QUARANTINED` (skipped, DATA_HEALTH alert naming the earliest affected bar). Release requires an explicit reason of at least 10 characters (`release_quarantine`, `GET /scanner/quarantine`, `POST /scanner/quarantine/release` with WRITE protection) and is logged. Old snapshots stay readable. | spec C5 / F-T06 | `mt5_port.py`, `scanner.py`, `api_elliott_wave.py` | `test_data_revisions.py` (6) |
| DEF-V2 | P2 | Alert categories missing: channel wick excursion, channel re-entry, and research-setup rejection/cancellation/expiry. | CHANNEL alerts for all three channel events, on the latest bar only and deduplicated per (channel, type, index). The sustained-break condition key is unchanged. Tracked-setup end alerts (WATCH or SIMULATED_QUALIFIED → REJECT, CANCELLED or EXPIRED), labelled "simulation only". Untracked setups never alert. | master prompt alert list 11, 13, 15, 16; spec D4/D7 | `alerts.py` | `test_alert_catalogue.py` (4) |
| DEF-V3 | P2 | The MTF matrix judged staleness by comparing broker-server bar times with the host UTC clock, contradicting spec E3. It displayed "fresh"/"stale" with an unknown offset. Found in browser QA on real EURUSD. | The matrix row reports `stale=None`, `freshness="UNKNOWN_OFFSET"` unless the snapshot's `time_basis` is `UTC`. The UI then shows "unknown". | spec E3 | `multi_timeframe.py` | `test_engine.py::test_matrix_does_not_judge_staleness_on_broker_clock` |

Additional coverage, with no behaviour change: `test_structure_catalogue.py` (157: positive and negative tests per template, both orientations) and `test_measurement_oracle.py` (76: independent Fibonacci and channel oracles).

### Open findings (not fixed: need a decision or work outside Elliott scope)

| ID | Severity | Finding |
|---|---|---|
| OPEN-V1 | P1 (availability) | History requests for symbols outside Market Watch can stall a terminal shared with the trading app. The user's `/health` stopped answering for 8–15 s during harness runs. Needs port-level timeouts and throttling or a dedicated terminal before universe-scale scanning. |
| OPEN-V2 | P2 | First-scan alert volume: about 14.6 alerts per stream (757 on 52 streams). Baseline suppression needs a policy decision. |
| OPEN-V3 | P3 | Alert category 10 (channel approach) has no source threshold and is not implemented. Categories 23–25 are aggregate or state-only. |
