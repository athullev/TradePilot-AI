# TradePilot Elliott Wave Engine: Comprehensive Audit Report

| Item | Value |
|---|---|
| Repository | `TradePilot-AI-worktrees/elliott-wave-intelligence` |
| Branch | `feature/elliott-wave-intelligence` |
| Commit audited | `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` |
| Audit date | 2026-12-25 |
| Mode | Read-only. No implementation file was changed. Fixes were not attempted. This report is the only file added to the repo, and it is not committed. |
| Scratch artifacts | `C:\Users\Athul T V\AppData\Local\Temp\claude\s\289179403691\scratchpad\` (`audit_checks.py`, `audit_m01.py`, `audit_witness.py`, `vite-dist\`). All are outside the repository. |

Status vocabulary:
- **Per area:** VERIFIED / PARTIALLY VERIFIED / NOT VERIFIED / FAILED.
- **Per matrix row:** PASS / FAIL / PARTIAL / NOT IMPLEMENTED.

---

## 1. Executive summary

The engine's numerical core is sound.

- **Gate predicates:** all 23 numerically checkable gates were compared against independent oracles on 4,000 random paths each, with randomised wick envelopes. The result was 0 mismatches. CLEAR4/OVER14 and CONVERGE were checked the same way, also with 0 mismatches.
- **Fibonacci, channel and ranking arithmetic:** reproduces independent calculations exactly.
- **Tests:**
  - Backend: 1113 tests passed.
  - Frontend: 42 tests passed.
  - Type-check (lint): exit 0.
  - Build: exit 0.

The audit found one **confirmed high-severity rule-compliance defect** in the child-verification grammar:

- **DEF-01 (High):** a diagonal can verify a wave-3 (or wave-5, A or C) child as "impulse" in both profiles. This was reproduced.
- **DEF-02 (High):** the Modern profile also treats diagonals as global motive witnesses, not as the wave-1-only additions the rulebook specifies.

Further findings:

- **DEF-03 (Medium):** the Wave 1/A exception for CLEAR4 is attached in templates where the rulebook forbids it: extensions C02–C04 and M01. The defect is real in the predicate but has no current runtime path.
- **DEF-04 (Medium):** the permitted Classic C01 exception branch is unreachable at runtime.
- **Not wired into the runtime:**
  - FA/FAz Fibonacci rows
  - K7 channel
  - K0 grouping
  - Channel break events
  - Fibonacci clusters
  - CHANNEL and RESEARCH_SETUP alerts
- **Live-data limitations:**
  - Broker clock without a UTC offset.
  - No end-to-end run against the real terminal.
  - Uncalibrated scores.

| Area | Status |
|---|---|
| Source verification | PARTIALLY VERIFIED (text only; diagrams not inspectable) |
| Traceability (75 concepts) | PARTIALLY VERIFIED |
| Rule compliance | FAILED (gate arithmetic is verified; child grammar violates the source: DEF-01, DEF-02) |
| Mathematical verification | VERIFIED |
| Template coverage (28) | PARTIALLY VERIFIED |
| MT5 data validation | PARTIALLY VERIFIED |
| Scanner and alert validation | PARTIALLY VERIFIED |
| Test execution | VERIFIED (all executed suites pass; coverage gaps are listed) |
| Security and data integrity | VERIFIED |
| **Final readiness** | **NOT READY** for decision use. Acceptable as an internal research preview after DEF-01 to DEF-04 are fixed. |

---

## 2. Source verification

All files are in `C:\Users\Athul T V\Downloads\TradePilot_Claude_Code_Final_Package`. SHA-256 hashes were computed during this audit.

| Source | SHA-256 | Accessible | How inspected |
|---|---|---|---|
| `Elliot Wave Theory.pdf` | `50d1af48425f02a64f007a870fb719d584b7ded4930d7d6aff6f966f55531b92`, matching the digest recorded in the specification | Yes | Text via `pdftotext`. Rule text on pp. 10–27 was quoted and checked. |
| `TradePilot_Elliott_Wave_Specification.pdf` | `8edfd83bee7edc147839a60fab897de34f66b13b48b7dde86dc953ecb7db8203` | Yes | Text via `pdftotext` |
| `TradePilot_Source_Matrix.csv` | `6a67df9b…d917d1` | Yes | All 75 rows parsed |
| `TradePilot_Rulebook.json` | `fd09f92d…236e23` | Yes | Byte-identical to `backend/services/elliott_wave/rulebook_1.0.0-proposed.json`. All 39 gates, 22 measurements, K0–K8, profiles and policy sections were read. |
| `TradePilot_Claude_Code_Master_Prompt_FINAL.md` | `edf588cb…e0841` | Yes | Read |
| `README_FIRST.txt` | n/a | Yes | Read |

**Limitation:** no PDF rasteriser was available, so **diagrams, chart figures and drawn channel examples could not be inspected**. Where a source claim depends only on a figure, such as the C14 drawing dispute, the A10–A15 worked charts or the FEX Dow chart labels, that dependency was not verified against the image.

---

## 3. Traceability matrix (all 75 source-matrix concepts)

**Path abbreviations.** `ew/` = `backend/services/elliott_wave/` and `pat/` = `ew/patterns/`.

**Test-file abbreviations** (all in `tests/elliott_wave/`):

| Abbreviation | File |
|---|---|
| `tc` | `test_patterns_classic.py` |
| `tm` | `test_patterns_modern.py` |
| `tme` | `test_measurements.py` |
| `te` | `test_engine.py` |
| `ti` | `test_integration.py` |
| `tms` | `test_market_structure.py` |
| `tsb` | `test_signals_backtesting.py` |

**"Scratch"** means an independent check run during this audit.

### 3.1 A: framework concepts

| ID | Concept (pages) | Expected behaviour | Implementation | Test | Status | Evidence |
|---|---|---|---|---|---|---|
| A01 | Cover and contents (1–3) | Provenance only | `ew/manifest.py` records source digests | `te::test_rulebook_consistency` | PASS | Theory PDF digest matches |
| A02 | Fractal premise (4–5) | Waves are built from waves of the next degree | `pat/leaf.py::child_evidence`, `ew/counting.py::Counter._children`, `_sub_legs` | `tc::test_c01_wrong_child_and_missing_child`, `tc::test_c02_requires_five_leg_child_in_one` | PARTIAL | Inspection depth is 1 (`validator.INSPECTION_DEPTH=1`). Deeper levels are `OUT_OF_SCOPE`. |
| A03 | Impulse and correction (5–6) | Motive 5 (internally 5-3-5-3-5), corrective 3 | `pat/classic.py`, `pat/modern.py` template children; `pat/leaf.py::witnessed_kinds` | `tc::*`, `tm::*` | PARTIAL | DEF-01: a diagonal witnesses an "impulse" child in role 3 |
| A04 | Trend versus overlap (7) | Impulse has no 4/1 overlap; diagonals and triangles overlap | `pat/predicates.py::CLEAR4`, `OVER14` | `tc::test_c01_clear4_touch_is_disputed_and_role_exception_recorded`, `tc::test_full_path_envelope_drives_territory` | PASS | Scratch closed-interval oracle: 4,000 cases, 0 mismatches |
| A05 | Nine degrees (8) | Degree nomenclature and hierarchy | Only detector scales S1/S2/S3 (`ew/market_structure.py::DEFAULT_SCALES`); MTF links in `ew/multi_timeframe.py` | none | NOT IMPLEMENTED | No degree labels (Grand Supercycle … Subminuette). Scale is not mapped to degree (DEF-13). |
| A06 | Rule profiles (9–10, 23–24) | Independent Classic and Modern; comparison only pairs results | `pat/classic.py`, `pat/modern.py`, `ew/counting.py::profile_specs`, `ew/engine.py` | `tm::test_modern_module_never_imports_classic`, `tm::test_classic_has_no_modern_templates_and_c20_cannot_leak`, `te::test_profile_order_independence` | PASS | Isolation confirmed. `promote_reference_only_bases=false` respected (`tm::test_reference_bases_are_not_discoveries`). |
| A07 | Internal classification (9, 36–37) | Classify child kind (I/R/R3/R5/ZZ/FL) | `pat/leaf.py`, `pat/geometry.py::_kind_satisfies` | `tc::test_c05_positive_and_child_swap_with_c06` | PARTIAL | DEF-01 and DEF-02 (witness grammar too permissive) |
| A08 | Scenario process (35–37) | Primary and alternative counts, invalidation, horizon | `ew/trajectory.py`, `pat/template.py::stage_invalidations`, `ew/counting.py::_record` | `te::test_scenarios_have_zones_horizon_and_invalidation`, `te::test_outcome_never_scored_before_horizon`, `te::test_watcher_invalidates_developing_prefix` | PASS | Watcher gap for C07: DEF-09 (Low) |
| A09 | Trading discipline (38) | Analysis only; no execution | `ew/signals.py` (research setups, sizing disabled by default); `ew/mt5_port.py` allowlist | `tsb::test_sizing_disabled_and_never_rounds_up`, `te::test_numerical_core_imports_no_terminal_db_web_or_execution`, `ti::test_port_blocks_forbidden_and_unknown_calls` | PASS | No order call is reachable |
| A10 | Impulse or correction case (38–39) | Hold both readings until resolved | Both families evaluated concurrently in `Counter.run_scale` | `te::test_exhaustive_oracle_agrees_with_budgeted_search_on_short_chain` | PARTIAL | No fixture reproduces the p38–39 chart (no price data or figure) |
| A11 | First recovery (40) | Worked example | none | none | NOT IMPLEMENTED | Illustrative chart only; no regression fixture |
| A12 | Competing rebound (41) | Worked example | none | none | NOT IMPLEMENTED | Same as A11 |
| A13 | Larger-degree rise (42–43) | Worked example | none | none | NOT IMPLEMENTED | Same as A11; FEX excluded correctly |
| A14 | Third-leg hypothesis (43–44) | Research setup for a wave-3 entry | `ew/signals.py::evaluate_third_leg`, `ew/backtesting.py` | `tsb::test_third_leg_qualifies_on_fresh_crossing_only`, `tsb::test_third_leg_cancel_expire_and_reject_paths` | PARTIAL | Library and tests only. Not called by the scanner; RESEARCH_SETUP alerts are never emitted (DEF-08). |
| A15 | 1987 decline (45) | Worked example | none | none | NOT IMPLEMENTED | Same as A11 |
| A16 | Index and back page (46–47) | none | n/a | n/a | PASS | No behaviour required |

### 3.2 C: Classic templates

The full gate list for each template is in §6.

| ID | Concept (pages) | Implementation | Test | Status | Evidence |
|---|---|---|---|---|---|
| C01 | Impulse (10–11, 36–37) | `pat/classic.py` C01; gates ORIGIN2, NS3, CLEAR4, BEYOND5 | `tc::test_c01_*` (6 tests), `tc::test_full_path_envelope_drives_territory` | PARTIAL | Gates verified. The p10 "sometimes in wave 1 or A" exception is never reachable at runtime (DEF-04). |
| C02 | Extension 1 (11–12) | C01 gates + EXPAND1 | `tc::test_c02_requires_five_leg_child_in_one` | PARTIAL | DEF-03: the 1/A exception is attached; the source says extensions have no exception (p11 "Wave 4 cannot overlap wave 1") |
| C03 | Extension 3 (11–12, 39) | + EXPAND3 | `tc::test_c03_expansion_in_third_and_known_unexpanded_third` | PARTIAL | DEF-03 |
| C04 | Extension 5 (11–12, 29, 33) | + EXPAND5; F05d/F05e hypothesis | `tc::test_c04_shortest_third_rejected` | PARTIAL | DEF-03. 13-leaf (k=2) children unresolvable at depth 1 (DEF-12). |
| C05 | Diagonal type 1 (12–13) | OVER14, HOLD2, NS3, LONG1, SHORT5, CONVERGE; children R×5 | `tc::test_c05_positive_and_child_swap_with_c06`, `tc::test_c05_parallel_lines_fail_convergence` | PARTIAL | Template is correct, but it is used as a witness for role-3 children (DEF-01) |
| C06 | Diagonal type 2 (13–14) | + ROLE12; children I,R,I,R,I | `tc::test_c06_parent_five_fails_placement` | PASS | ROLE12 pending at top level (role unknown), by design |
| C07 | Failure (14–15) | ORIGIN2, NS3, CLEAR4, NOTBEYOND5, ROLE5C | `tc::test_c07_roles_and_bounds` | PASS | No NOTBEYOND5 watcher while developing (DEF-09, Low) |
| C08 | Zigzag (15–16) | BMAX, CBEYOND | `tc::test_c08_zigzag_bounds`, `tc::test_c08_exact_618_boundary_on_integers`, `tc::test_c08_strong_fibonacci_cannot_rescue_failure` | PASS | p15 "B retraces no more than 61.8%". Treating BMAX as a hard gate is source-justified. |
| C09 | Double zigzag (9–10, 16–17, 31) | LINK; components ZZ-X-ZZ | `tc::test_c09_double_zigzag_and_flat_y_falls_back_to_c16` | PASS | |
| C10 | Triple zigzag (9–10, 16–17) | LINK | `tc::test_c10_missing_second_connector_pending_and_non_zigzag_z_rejected` | PASS | |
| C11 | Flat (17–18) | BMIN | `tc::test_c11_flat` | PASS | |
| C12 | Expanded flat (18–19, 37) | BORIGIN | `tc::test_c12_expanded_flat` | PASS | |
| C13 | Contracting triangle (19–20, 30, 33–34) | TRI, OVER14, HOLD2, NS3, LONG1, SHORT5, ELEC | `tc::test_c13_contracting`, `tc::test_c13_unknown_role_is_conditional` | PASS | p20 "only in B, X and 4" implemented as TRI |
| C14 | Expanding triangle (19–20) | TRI, OVER14, HOLD2, NS3, SHORT1, LONG5; drawing dispute | `tc::test_c14_drawing_case_disputed_and_text_compatible_case` | PASS | Figure basis not visually verified |
| C15 | Running triangle (19–20) | TRI, OVER14, HOLD2, NS3, BORIGIN; base CONTRACTING/EXPANDING/UNPROVEN | `tc::test_c15_running_modifier_without_base_stays_conditional` | PASS | |
| C16 | Combination WXY (20–21, 23) | LINK | `tc::test_c16_impulsive_x_fails` | PASS | |
| C17 | Combination WXYXZ (9, 17, 20–21, 23) | LINK | `tc::test_c17_requires_both_connectors` | PASS | |
| C18 | Double three (21, 23) | LINK | `tc::test_c18_and_c19_flat_components` | PASS | |
| C19 | Triple three (21, 23) | LINK | `tc::test_c18_and_c19_flat_components` | PASS | |
| C20 | Running flat, Classic (22–23) | ELON, CMAX, C60A, SHORTC; children R,R3,I5 | `tc::test_c20_running_flat_is_disputed` | PASS | SHORTC is always DISPUTED (Q class), so C20 can never be accepted. This matches B1 "C20 exposes evidence even when a source conflict prevents acceptance". |
| C21 | X connector (16–17, 21, 23, 34) | BRIDGE; `top_level=False` | `tc::test_c21_connector_needs_x_slot` | PASS | |

### 3.3 M: Modern templates

| ID | Concept (pages) | Implementation | Test | Status | Evidence |
|---|---|---|---|---|---|
| M01 | Impulse 2 (23–24) | `pat/modern.py` M01: ORIGIN2, NS3, CLEAR4, BEYOND5, DEEP4, NOT3 | `tm::test_m01_deep_fourth`, `tm::test_m01_exact_edges_and_grid`, `tm::test_c01_does_not_acquire_m01_limits` | PARTIAL | DEF-03: the 1/A exception is attached; the rulebook says "no exception … in M01". Scratch: path (100,111,100,126,110,135), role "1" → `REJECTED_DISPUTED_ALTERNATIVE`. |
| M02 | ZigzagFlat (24–25) | BDEEP, CBEYOND | `tm::test_m02_zigzagflat_split`, `tm::test_m02_and_c08_split_exactly_at_618` | PASS | |
| M03 | Running zigzag (25) | BMAX, CSHORTA, CNOTBEYOND | `tm::test_m03_running_zigzag` | PASS | |
| M04 | Failed flat (26) | BMIN, CBEFORE, CSHORTB | `tm::test_m04_failed_flat` | PASS | |
| M05 | Running flat, Modern (26–27, 22) | ELON, CMAX, CBEFORE, MOD60 | `tm::test_m05_both_denominators_reported` | PARTIAL | DEF-05: MOD60 (Q) auto-selects PASS/FAIL when both readings agree, contrary to "No automatic selection" |
| M06 | Ascending triangle (20, 27) | C13 gates + UP | `tm::test_m06_m07_slopes`, `tm::test_m06_level_midline_fails` | PASS | The eps_slope value is an engineering choice (DEF-10) |
| M07 | Descending triangle (20, 27) | C13 gates + DOWN | `tm::test_m06_m07_slopes` | PASS | Same as M06 |

### 3.4 F: Fibonacci register

All rows are in `ew/fibonacci.py::REGISTER` and `projections_for`. Formulas: target = O + d·r·L; tolerance tau = max(2h, 0.02L).

| ID | Concept (pages) | Test | Status | Evidence (scratch independent recomputation where noted) |
|---|---|---|---|---|
| F00 | General proportions (31–32) | `tme::test_rounded_ratios_kept_separate_but_not_double_scored` | PASS | `reusable=False`; never scored |
| F01 | Wave 1 (32) | `tme::test_strict_76pct_warning_and_missing_prior_leg` | PASS | Scratch 0.618 → 103.09 = independent value; no target if PREV is missing |
| F02 | Wave 2 (32) | `tme::test_strict_76pct_warning_and_missing_prior_leg` | PASS | 107.64 matches; flag >76% only (104.79 flagged, 104.80 not) |
| F03 | Wave 3 (32) | `tme::test_d3_worked_example_and_mirror` | PASS | 142.36 matches; D3 example r_obs 1.623, fit 0.75 |
| F04 | Wave 4 (32–33) | `tme::test_tolerance_components` | PASS | 0.382 → 134.72 matches; 0.23 and 0.236 kept apart, same family |
| F05 | Wave 5 vs 1 (32–33) | `tme::test_net_displacement_versus_sum_and_extension_gating` | PASS | 160 matches |
| F05b | Wave 5 vs 3 | same | PASS | 164.72 matches |
| F05c | Wave 5 vs net (Q) | same | PASS | 170.90 matches (net = displacement 0→3) |
| F05d | Extended 5 vs 3 | same | PASS | Only under the EXTENDED_5 hypothesis (C04) |
| F05e | Extended 5 vs net (Q) | same | PASS | Same as F05d |
| FA | A in triangle, B or 4 (33) | none | NOT IMPLEMENTED | The register row exists, but family `NEXT_AFTER_IMPULSE` matches no template and no context is supplied (DEF-06). Scratch: zigzag rows produced = {FB, FC} only. |
| FAz | A in zigzag (33) | none | NOT IMPLEMENTED | Same as FA (DEF-06) |
| FB | B general | `tme::*` | PASS | |
| FBf | B in flat | `tme::*` | PASS | Family FLAT (C11, M04) |
| FBx | B in expanded flat | `tme::*` | PASS | Family EXPANDED_FLAT (C12) |
| FC | C general | `tme::*` | PASS | |
| FCt | C contracting | `tme::test_e_length_cap_target_and_missing_x_base` | PASS | Scratch 116.36 matches |
| FD | D contracting | same | PASS | 106.112 matches |
| FE | E contracting | same | PASS | 114.416 matches; LE≤LC stays a separate gate (ELEC) |
| FX | Connector X (34) | `tme::test_e_length_cap_target_and_missing_x_base` | PARTIAL | Produced for WXY. Not produced for WXYXZ, because target label "X" ≠ "X1"/"X2" (DEF-07). |
| FDZ | Double zigzag (16–17, 31, 34) | none | PARTIAL | Correctly has no numeric Y/W target. Local W/Y zigzag projections and K7 are not applied (DEF-06, DEF-11). |
| FEX | Dow chart only (42–43) | `tme::test_dow_chart_examples_never_reusable` | PASS | Excluded from reusable targets |

### 3.5 K: channels

All rows are in `ew/channeling.py`.

| ID | Concept (pages) | Test | Status | Evidence |
|---|---|---|---|---|
| K0 | Grouping (27) | none | NOT IMPLEMENTED | No comparison of nested channel containment (DEF-11) |
| K1 | 3 or C (28) | `tme::test_d5_impulse_channel_arithmetic` | PASS | Scratch: line(0,2) ∥ through 1 at t3 = 117.857142… matches exactly (Fraction) |
| K2 | 4 (28–29) | same | PASS | 121.363636… matches |
| K3 | 5 method one (29) | same | PASS | 136.0 matches |
| K4 | 5 method two (29–30) | same | PASS | 132.0 matches |
| K5 | Triangle D (30) | `tme::test_d5_triangle_lines_and_no_future_anchor` | PASS | line(0,B) at D = 108.0 matches |
| K6 | Triangle E (30) | same | PASS | line(A,C) at E = 112.0 (recomputed: 120 + (−4/6)·12) |
| K7 | Double zigzag (31) | none | NOT IMPLEMENTED (runtime) | A branch exists in `build_channels`, but `counting._record` always passes `k7=None` (DEF-11) |
| K8 | Diagonal and triangle sides (12–14, 19–20) | `tc::test_c05_parallel_lines_fail_convergence` | PASS | The decision is made by the CONVERGE gate; K8 is evidence only. Scratch: triangle converging=True. |

**Totals over 75 concepts:**

| Status | Count | Concepts |
|---|---|---|
| PASS | 52 | All rows not listed below |
| PARTIAL | 14 | A02, A03, A07, A10, A14, C01, C02, C03, C04, C05, M01, M05, FX, FDZ |
| NOT IMPLEMENTED | 9 | A05, A11, A12, A13, A15, FA, FAz, K0, K7 (K7: runtime only) |
| FAIL | 0 | No concept is wholly failed. DEF-01/02 still make the child grammar non-compliant (§4). |

Total: 75 rows. These counts were taken mechanically from the tables above.

---

## 4. Rule compliance

### 4.1 Rulebook gates (39)

| Class | Count |
|---|---|
| H | 29 |
| P | 8 (EXPAND1/3/5, ELON, DEEP4, BDEEP, UP, DOWN) |
| Q | 2 (SHORTC, MOD60) |

All gates are in `pat/predicates.py::ALL_PREDICATES`. "Oracle" means a scratch independent re-implementation with 4,000 random alternating paths and random wick envelopes; "0 mm" means 0 mismatches.

| Gate | Class | Predicate (rulebook) | Templates | Verification | Status |
|---|---|---|---|---|---|
| ORIGIN2 | H | L2≤L1 and min_q(leg2)≥0 | C01–C04, C07, M01 | Oracle 0 mm; `tc::test_c01_origin_equality_and_one_below` | PASS |
| NS3 | H | L3≥min(L1,L5) | impulse, diagonal and triangle families | Oracle 0 mm; `tc::test_c01_uniquely_shortest_third` | PASS |
| CLEAR4 | H | closed ranges 1 and 4 disjoint; touch is DISPUTED | C01–C04, C07, M01 | Closed-interval oracle 0 mm. Exception scope is wrong (DEF-03). | PARTIAL |
| BEYOND5 | H | q5>q3 | C01–C04, M01 | Oracle 0 mm | PASS |
| NOTBEYOND5 | H | q5≤q3 | C07 | Oracle 0 mm | PASS |
| EXPAND1/3/5 | P | expanded(n), leaves ∈ {9,13,17} | C02/C03/C04 | `tc::test_c02…`, `tc::test_c03…`. 13/17 leaves are not resolvable at depth 1. | PARTIAL |
| OVER14 | H | overlap width>0 | C05, C06, C13–C15, M06/7 | Oracle 0 mm | PASS |
| HOLD2 | H | min_q(leg4)≥q2 ("4 can't go beyond origin of 3", p12) | same | Oracle 0 mm | PASS |
| LONG1 | H | L1≥all | C05, C06, C13, M06/7 | Oracle 0 mm | PASS |
| SHORT5 | H | L5≤all | same | Oracle 0 mm | PASS |
| SHORT1 | H | L1≤all | C14 | Oracle 0 mm | PASS |
| LONG5 | H | L5≥all | C14 | Oracle 0 mm | PASS |
| CONVERGE | H | width(t2)>width(t5)>0 | C05 | Exact Fraction oracle, 3,000 cases, 0 mm | PASS |
| ROLE12 | H | role ∈ {1,A} | C06 | `tc::test_c06_parent_five_fails_placement` | PASS |
| ROLE5C | H | role ∈ {5,C} | C07 | `tc::test_c07_roles_and_bounds` | PASS |
| TRI | H | role ∈ {B,X,4} | C13–C15, M06/7 | Code also allows X1/X2 (consistent with the connector naming). `tc::test_c13_unknown_role_is_conditional`. | PASS |
| NOT3 | H | role≠3 | M01 | Scratch: blocks M01 as a role-3 witness | PASS |
| BMAX | H | 1000·LB≤618·LA | C08, M03 | Oracle 0 mm; exact boundary `tc::test_c08_exact_618_boundary_on_integers` | PASS |
| BMIN | H | 1000·LB>618·LA | C11, M04 | Oracle 0 mm | PASS |
| BDEEP | P | 1000·LB>618·LA | M02 | Oracle 0 mm; `tm::test_m02_and_c08_split_exactly_at_618` | PASS |
| CBEYOND | H | qC>qA | C08, M02 | Oracle 0 mm | PASS |
| BORIGIN | H | qB<0 | C12, C15 | Oracle 0 mm | PASS |
| ELON | P | qB<0 | C20, M05 | Oracle 0 mm | PASS |
| ELEC | H | LE≤LC | C13, M06/7 | Oracle 0 mm | PASS |
| CMAX | H | LC≤LB | C20, M05 | Oracle 0 mm | PASS |
| C60A | H | 5·LC>3·LA | C20 | Oracle 0 mm | PASS |
| SHORTC | Q | record only | C20 | Always DISPUTED | PASS |
| MOD60 | Q | report 5LC>3LA and 5LC>3LB separately; no automatic selection | M05 | Returns PASS/FAIL when the two readings agree (DEF-05) | PARTIAL |
| LINK | H | component tree valid and corrective connectors | C09, C10, C16–C19 | `tc::test_c09…`, `tc::test_c16…`, `tc::test_c17…` | PASS |
| BRIDGE | H | slot ∈ {X1,X2} and parent has flanks | C21 | `tc::test_c21_connector_needs_x_slot` | PASS |
| DEEP4 | P | 515·L3≤1000·L4≤620·L3 | M01 | Oracle 0 mm; `tm::test_m01_exact_edges_and_grid` | PASS |
| CSHORTA | H | LC<LA | M03 | Oracle 0 mm | PASS |
| CNOTBEYOND | H | qC≤qA | M03 | Oracle 0 mm | PASS |
| CBEFORE | H | qC<qA | M04, M05 | Oracle 0 mm | PASS |
| CSHORTB | H | LC<LB | M04 | Oracle 0 mm | PASS |
| UP | P | mid-slope > +eps (raw price per bar) | M06 | `tm::test_m06_m07_slopes`; eps = 1 tick/(t5−t1) is E (DEF-10) | PASS |
| DOWN | P | mid-slope < −eps | M07 | same | PASS |

Other compliance checks:
- `verify_rulebook()` returns no discrepancies (`te::test_rulebook_consistency`).
- No gate evaluates description text (rulebook "Never eval their descriptions").

### 4.2 Theory audit: mandatory rules vs guidelines vs engineering assumptions

| Topic | Source wording | Engine treatment | Verdict |
|---|---|---|---|
| Wave 2 ≤ wave 1 and not beyond the origin (p10) | "cannot … must not" (mandatory) | H gate ORIGIN2 | Correct |
| Wave 3 never shortest (p10) | mandatory | H gate NS3 | Correct |
| 4/1 no overlap (p10) | mandatory, except diagonals and "sometimes in wave 1 or A … never in a third"; extensions p11: "cannot overlap" with no exception | H gate CLEAR4 with DISPUTED exception | Wrong exception scope (DEF-03); permitted branch unreachable (DEF-04) |
| Wave 5 beyond 3 (p10) | mandatory | BEYOND5 | Correct |
| Wave 3 momentum (p10) | "As a guideline" | Soft feature in `counting.rank_candidate` (`price_structure`) | Correct: not a gate |
| Alternation 2/4 (p10, 12, 13, 19) | "As a guideline" | Soft feature (kinds of child 2 ≠ child 4) | Correct: not a gate |
| Equality of 1 and 5 (p10 "approximately equal") | descriptive | Soft feature min(L1,L5)/max | Correct |
| Waves 1/3/5 impulsive (p10); diagonal type 1 in "5, C and sometimes 1" (p13); type 2 in "1 and A" (p14) | structural | Child witness set "I" admits C05 / MB_DIAGONAL_1 for any role, including 3 | **Violated (DEF-01)** |
| Diagonal: converge (p13), 4 not beyond origin of 3, 1 longest / 5 shortest | mandatory | CONVERGE, HOLD2, LONG1, SHORT5 | Correct |
| Zigzag B ≤ 61.8% (p15) | declarative | H gate BMAX | Source-justified |
| Flat B > 61.8% (p17) | declarative | H gate BMIN | Source-justified |
| Triangles only in B, X, 4 (p20) | "only … never" | H gate TRI | Correct |
| Failure in 5/C, "normally not in the fifth of 3" (p15) | role is mandatory; "normally" is a guideline | ROLE5C hard; "not fifth of 3" not enforced | Correct (guideline not promoted) |
| Fibonacci ratios (pp. 31–34) | "often", "common" | Evidence only; "a strong Fibonacci cannot rescue a failure" (`tc::test_c08_strong_fibonacci_cannot_rescue_failure`) | Correct |
| Channels (pp. 27–31) | guidance | Evidence only | Correct |
| Combinations and X (pp. 16–23) | structural | LINK/BRIDGE grammar | Correct |
| Classic vs Modern (pp. 9–10, 23) | user-selectable profiles | Isolated registries | Correct |
| Thresholds, ATR multipliers, search budget, D6 weights, dominance cuts, UP/DOWN eps, 1.20 prominence cut, two-close break rule | none in the source | Tagged E / `UNCALIBRATED_E_DEFAULT` | Correctly labelled as engineering assumptions |

No guideline was found promoted to a mandatory gate without source wording. The violations run the other way: the child grammar is **too permissive**.

---

## 5. Mathematical verification

All checks below were executed by `scratchpad\audit_checks.py` against the committed code.

| Check | Result |
|---|---|
| 23 numeric gates vs independent oracles (4,000 random paths each, random wick envelopes) | 92,000 comparisons, **0 mismatches** |
| CLEAR4/OVER14 closed-interval semantics (touch = DISPUTED) | 4,000 cases, 0 mismatches |
| CONVERGE exact-Fraction line widths | 3,000 cases, 0 mismatches |
| Tick-scale invariance (price ×0.01 with tick 0.01) over all 28 templates × 6 roles | 0 failures |
| Mirror invariance over all templates × 6 roles | Failures only for M06/M07. **Expected**: ascending/descending are direction-defined (UP becomes DOWN under mirroring). Not a defect. |
| Fibonacci targets: F01, F02, F03, F04, F05, F05b, F05c, FCt, FD, FE | All equal to independent Decimal computation |
| D3 worked example | target 142.36, r_obs 1.623, fit 0.75 |
| Zero span | Rejected (`ValueError`) |
| Tolerance at h = 0.00001, L = 0.001 | tau = 0.00002 (2h dominates); correct |
| Channels K1–K6 at target times | Exact equality with independent Fraction arithmetic |
| D6 ranking: all features 0.8, channel missing | coverage 0.90, score 72.0 = independent value; all-ones → 100; weights sum 100 |
| Watcher levels | C08 BMAX cap strict below 108 on integer ticks (L2 = 12 ≤ 12.36 passes, 13 fails): correct. M01 DEEP4 cap strict below 117: correct. |
| Exact boundaries in tests | 61.8% split (`tc::test_c08_exact_618_boundary_on_integers`, `tm::test_m02_and_c08_split_exactly_at_618`), DEEP4 grid edges, 76% flag edge |

**Calibration:** scores are documented and returned as "sortable diagnostics on 0–100, never probabilities" (`ew/ranking.py` docstring). No output key contains "probability" (scratch check). Dominance is labelled "Trial dominance rule met (display only)". There is **no calibration**, and none is claimed.

**Status: VERIFIED.**

---

## 6. Template coverage (28 top-level templates, plus 7 reference-only Modern bases)

`scratch audit_checks.py` evaluated each template's committed synthetic fixture with role unknown (`role=None`, as the engine does at top level). Every template's fixture is also exercised by `tc::test_every_classic_template_has_a_synthetic_fixture_that_evaluates` and the `tm` tests.

| Template | Gates evaluated on fixture (role=None) | Outcome | Max certainty at top level | Notes |
|---|---|---|---|---|
| C01 | ORIGIN2, NS3, CLEAR4, BEYOND5 = PASS | PARTIAL (children pending) | VERIFIED_TO_DEPTH | DEF-04 |
| C02 | + EXPAND1 PENDING | PARTIAL | VERIFIED_TO_DEPTH | DEF-03 |
| C03 | + EXPAND3 PENDING | PARTIAL | VERIFIED_TO_DEPTH | DEF-03 |
| C04 | + EXPAND5 PENDING | PARTIAL | VERIFIED_TO_DEPTH (k=1 only) | DEF-03, DEF-12 |
| C05 | OVER14, HOLD2, NS3, LONG1, SHORT5, CONVERGE = PASS | PARTIAL | VERIFIED_TO_DEPTH | Over-used as a witness (DEF-01) |
| C06 | … ROLE12 PENDING | PARTIAL | UNCERTAIN (role unknown) | By design |
| C07 | … ROLE5C PENDING | PARTIAL | UNCERTAIN | DEF-09 |
| C08 | BMAX, CBEYOND = PASS | PARTIAL | VERIFIED_TO_DEPTH | |
| C09, C10, C16–C19 | LINK PENDING | PARTIAL | depends on component proof | |
| C11 | BMIN = PASS | PARTIAL | VERIFIED_TO_DEPTH | |
| C12 | BORIGIN = PASS | PARTIAL | VERIFIED_TO_DEPTH | |
| C13 | TRI PENDING, rest PASS | PARTIAL | UNCERTAIN | |
| C14 | TRI PENDING, HOLD2 FAIL | REJECTED_DISPUTED_ALTERNATIVE | DISPUTED | Drawing dispute, as designed |
| C15 | TRI PENDING, rest PASS | PARTIAL | UNCERTAIN | |
| C20 | SHORTC DISPUTED | DISPUTED | DISPUTED | As designed |
| C21 | BRIDGE PENDING | not top-level | n/a | `top_level=False` |
| M01 | … NOT3 PENDING | PARTIAL | UNCERTAIN | DEF-03 |
| M02, M03, M04 | all PASS | PARTIAL | VERIFIED_TO_DEPTH | |
| M05 | MOD60 DISPUTED on fixture | DISPUTED | DISPUTED / auto when readings agree | DEF-05 |
| M06, M07 | TRI PENDING, UP/DOWN PASS | PARTIAL | UNCERTAIN | |
| MB_* (7) | not top-level; no full-path fixtures | n/a | n/a | Witness-only. MB_DIAGONAL_1/2 misplaced (DEF-02). |

**Observation (DEF-14, Low):** at top level the engine passes `role=None`. As a result, C06, C07, C13–C15, M01, M06 and M07 can never exceed UNCERTAIN, because no parent-role propagation exists. The source-sanctioned behaviour is "conditional" (`tc::test_c13_unknown_role_is_conditional`), so this is a usability limitation, not a rule breach.

**Status: PARTIALLY VERIFIED.**

---

## 7. MT5 data validation

**MT5 was not re-probed during this audit.** The live evidence below is **prior evidence** from the implementation session's read-only probe (`scratchpad\mt5_probe.py`, allowlisted calls only), cited as such.

| Requirement | Implementation | Evidence | Status |
|---|---|---|---|
| Candle retrieval and closed-only bars | `ew/mt5_port.py` (allowlisted wrapper over existing `MT5Gateway`); forming bar dropped | `ti::test_rates_drop_forming_bar_and_convert_server_time`, `te::test_forming_bar_is_preview_only`; prior probe: AUDUSD/EURUSD/GBPUSD D1/H1, 600 bars each | VERIFIED (tests); prior live |
| Symbol discovery and mapping | Full universe including outside Market Watch; aliases never merged | `ti::test_full_universe_discovery…`, `ti::test_ambiguous_aliases_are_reported_never_merged`, `ti::test_symbol_classification`; prior probe 13,087 symbols = `symbols_total` | VERIFIED (tests); prior live |
| Metadata and timeframes | W1/MN1 resolution, unverified frames flagged | `ti::test_timeframe_resolution_w1_mn1_and_unverified`; prior probe: all 9 constants | VERIFIED |
| Missing candles and gaps | `quality_report`; weekend heuristic | `ti::test_quality_separates_weekend_closures_from_gaps` | PARTIALLY VERIFIED: the weekend heuristic is UTC-based but runs on server-clock timestamps when the offset is unknown |
| Timezone / broker time | `_to_utc` uses `gateway.offset_hours`; otherwise `time_basis = BROKER_SERVER_CLOCK` | Prior probe returned BROKER_SERVER_CLOCK (offset unknown) | PARTIALLY VERIFIED (DEF-15) |
| Freshness | `quality_report`: stale = now − (last + period) > 3·period | Analytical: with an unknown +k h server offset, bar times look k h newer, which masks staleness up to k h; a negative offset gives false stale. The scratch attempt to demonstrate this was inconclusive (fixture construction error) and is **not** counted as evidence. | NOT VERIFIED live (DEF-15) |
| Integrity and contiguity | Non-contiguous bars rejected by detector | `tms::test_non_contiguous_bars_rejected` | VERIFIED |
| Reconnection | Port never initialises; disconnected state surfaces as DATA_HEALTH | `ti::test_disconnected_terminal_never_initialised_by_port`, `scanner.py:140` | VERIFIED (simulated only) |
| Coverage | Per-symbol states, coverage % and alerts | `ti::test_full_scan_states_fault_isolation_and_coverage` | VERIFIED (simulated) |
| MTF alignment | `ew/multi_timeframe.py` as-of joins | `te::test_c6_delayed_hourly_close_is_not_visible_early`, `te::test_link_falling_wave2…`, `te::test_matrix_marks_missing_frames_unavailable` | VERIFIED |
| No lookahead | Causal reducers; `known_at_index`; as-of cut | `tms::test_future_randomisation_never_changes_earlier_output`, `tms::test_prefix_equivalence…`, `te::test_as_of_cut_equals_truncated_input`, `tsb::test_replay_only_releases_known_bars` | VERIFIED |
| Error redaction | Numbers redacted | `ti::test_error_classification_redacts_numbers` | VERIFIED |

**Not verified:**
- The full application has not been run against the real terminal. The existing poller calls `initialize`/`symbol_select`, which is outside this audit's safety envelope.
- No live reconnection test.
- No measured broker UTC offset.

**Status: PARTIALLY VERIFIED.**

---

## 8. Scanner and alert validation

| Requirement | Implementation | Evidence | Status |
|---|---|---|---|
| Discovery and universe changes | `ew/scanner.py` | `ti::test_new_symbol_appears_and_removed_symbol_stays_visible` | VERIFIED |
| Fault isolation, batches, 14 states | `scanner.py:39` | `ti::test_full_scan_states_fault_isolation_and_coverage`. AMBIGUOUS/UNMAPPED are **reserved, never assigned** (`scanner.py:54–55`). | PARTIAL (DEF-16) |
| Scheduling and opt-in | Scanner off by default; started only if configured in the `main.py` lifespan | `ti::test_scanner_opt_in_default_off`, `ti::test_feature_off_switch` | VERIFIED. Not started in this audit. |
| Incremental rescan and recovery | Snapshot reuse when no new bar | `ti::test_incremental_rescan_reuses_snapshot_without_new_bar` | VERIFIED |
| Throughput | n/a | Prior synthetic benchmark: 0.41–0.67 s per symbol/timeframe, giving a projected 4.4–7.3 h for a full-universe pass | PARTIAL (DEF-17) |
| Alert categories (9) | `ew/alerts.py::CATEGORIES` | Emitted at runtime: PATTERN_FORMATION, WAVE_CONFIRMATION, INVALIDATION, FIBONACCI_ZONE, SCENARIO (`alerts.derive_events`); DATA_HEALTH, COVERAGE (scanner). **Never emitted: CHANNEL, RESEARCH_SETUP.** `channeling.break_events`, `fibonacci.clusters` and `signals.evaluate_third_leg` are called only from tests. | PARTIAL (DEF-08) |
| Scenario lifecycle | DEVELOPING → COMPLETED / INVALIDATED; immutable revisions | `ti::test_snapshots_and_scenario_revisions_are_immutable`, `te::test_watcher_invalidates_developing_prefix` | VERIFIED |
| Dedupe, cooldown, escalation | `alerts.emit` | `ti::test_alert_dedupe_cooldown_and_escalation` | VERIFIED |
| Preview alerts and scopes | | `ti::test_preview_alerts_independently_disabled_and_labelled`, `ti::test_symbol_scope_overrides_global_and_quiet_hours` | VERIFIED |
| Persistence and delivery | `ew/store.py` (separate `elliott_wave.db`, immutability triggers), outbox → `notification_service` kind `elliott_wave` | `ti::test_delivery_via_notification_service_idempotent_and_failure_retry`, `ti::test_ack_snooze_resolve`, `ti::test_store_refuses_market_and_trading_databases` | VERIFIED |
| API | `backend/api_elliott_wave.py` | `ti::test_api_end_to_end`, `ti::test_api_config_validation`, `ti::test_api_adhoc_synthetic`, `ti::test_api_write_protection` | VERIFIED |

**Status: PARTIALLY VERIFIED.**

---

## 9. Test execution results (executed during this audit, 2026-12-25)

| Suite | Command | Result |
|---|---|---|
| Backend, full | `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` (repo root; `pytest.ini`: `pythonpath=backend`, `testpaths=tests`) | **1113 passed in 55.94 s**, exit 0 |
| Backend, Elliott subset | `… pytest -q tests/elliott_wave --durations=5` | **193 passed in 29.08 s**. Slowest: `test_scan_generates_formation_alerts` 4.42 s. |
| Frontend tests | `npm test` (tsx --test, 4 files) | **42 passed**, 0 failed, exit 0 |
| Lint (type-check) | `npm run lint` (`tsc --noEmit`) | exit 0 |
| Build | `npx vite build --outDir <scratchpad>\vite-dist` (redirected so the repo's `dist/` was not regenerated) | exit 0. Warning: chunk 1,088.43 kB (gzip 310.80 kB) > 500 kB (DEF-19). |
| Independent scratch checks | `audit_checks.py`, `audit_m01.py`, `audit_witness.py` | Results as reported in §§4–6. DEF-01 and DEF-03 reproduced. |

Elliott test inventory: `test_engine.py` 16, `test_integration.py` 30, `test_market_structure.py` 19, `test_measurements.py` 18, `test_patterns_classic.py` 31, `test_patterns_modern.py` 13, `test_signals_backtesting.py` 15.

**Reproducibility:** `te::test_determinism_same_input_same_hash`, `te::test_profile_order_independence` and `tms::test_checkpoint_restore_reproduces_state` pass.

### Missing tests (gaps)

1. **False-positive child grammar (DEF-01/02):** no test asserts that a diagonal cannot witness a role-3 child.
2. **CLEAR4 exception scope:** no negative test that C02–C04 and M01 do *not* carry `DISPUTED_ROLE_1A_EXCEPTION`. The existing `tc::test_c01_clear4_touch_is_disputed_and_role_exception_recorded` covers C01 only.
3. No test for MOD60 "no automatic selection".
4. No runtime-wiring tests for CHANNEL and RESEARCH_SETUP alerts, K7, or FA/FAz.
5. No test for broker-offset freshness or weekend-gap behaviour under a non-zero unknown offset.
6. No property or fuzz tests in the committed suite. The oracle comparison in this audit was scratch-only and should be committed as regression tests.
7. No performance regression test. The benchmark script exists (`scripts/elliott_wave_benchmark.py`) but is not in CI.
8. No real-data golden fixtures. The A10–A15 worked examples, and recorded real MT5 bars for regression, are both absent.
9. No false-negative corpus, i.e. known-good real-chart counts that must be found.
10. No frontend component or UI tests for `ElliottWavePage.tsx`. Only the API-client tests exist.

**Status: VERIFIED** (every executed suite passed), with the gaps above.

---

## 10. Security and data integrity

| Check | Result |
|---|---|
| Production DB `C:\Users\Athul T V\TradePilot-AI\data\tradepilot.db` | SHA-256 before the audit = `dc650af8cc7ac796a4fdfd0173a72131ad5f82a194089fd465bfe8408923378f`; re-checked after the audit (see the final status in the chat report) |
| Elliott store isolation | Separate DB; refuses market/trading DB paths (`ti::test_store_refuses_market_and_trading_databases`); immutability triggers (`ti::test_snapshots_and_scenario_revisions_are_immutable`) |
| Order execution | Unreachable: allowlist blocks forbidden/unknown calls (`ti::test_port_blocks_forbidden_and_unknown_calls`); `symbol_select` gated (`ti::test_symbol_select_gated`); numeric core imports no terminal, DB, web or execution module (`te::test_numerical_core_imports_no_terminal_db_web_or_execution`) |
| API write protection | `ti::test_api_write_protection` |
| Credentials | None found in Elliott modules or this report; error messages are redacted |
| Existing strategies | Not modified. The Elliott commit only additively touches `main.py`, `notification_service.py` and frontend nav/route files. |
| Worktree dev DBs | `elliott-wave-intelligence/data/` (gitignored) holds `elliott_wave.db` (38.7 MB), `trading.db` and `tradepilot.db`, last modified 2026-12-25 02:15–02:22 IST. That is before this audit's test runs, which did not change them. These are worktree development files, not the production DB. |

**Status: VERIFIED.**

---

## 11. All defects

| ID | Severity | Area | Defect | Location | Evidence |
|---|---|---|---|---|---|
| **DEF-01** | **High** | Rule compliance | A diagonal (C05 / MB_DIAGONAL_1) is accepted as an impulse ("I") witness for **any** child role, including wave 3 (and 5, A, C). Source: waves 1/3/5 are impulsive (p10); diagonal type 1 occurs "in waves 5, C and sometimes in wave 1" (p13). A wave-3 child can therefore be falsely VERIFIED, which inflates completeness, certainty and ranking. | `pat/classic.py::WITNESS["I"]` (includes C05); `pat/leaf.py::witnessed_kinds` | `audit_witness.py`: path (100,120,106,123,110,121) gives role 3 → `['I']` via C05 (Classic) and via MB_DIAGONAL_1 (Modern) |
| **DEF-02** | **High** | Rule compliance (Modern) | MB_DIAGONAL_1/2 are in the Modern global `WITNESS["I"]`, although the rulebook lists diagonals only as `wave_1_additions` ("include diagonal 1 and 2 as wave-1 child options per p23"). The role-scoped `witness_by_role={"1": …}` mechanism exists but is duplicated globally. Hit lists are also duplicated (cosmetic). | `pat/modern.py:88–93`; `ew/counting.py::profile_specs` | `audit_witness.py` output |
| **DEF-03** | Medium | Rule compliance: **Wave 1/A exception** | CLEAR4 attaches `DISPUTED_ROLE_1A_EXCEPTION` whenever role ∈ {1, A}, in every template that uses CLEAR4. The rulebook says: "No exception within a third, in extensions or M01". C02, C03, C04 and M01 therefore return `REJECTED_DISPUTED_ALTERNATIVE` instead of `REJECTED`. **Runtime reach:** currently latent. Top-level evaluation uses `role=None`, and child proof treats any rejection as ineligible (`leaf._eligible`). Direct `evaluate()` callers and any future role propagation would surface it. | `pat/predicates.py::CLEAR4` | `audit_checks.py`: CLEAR4-SCOPE C02/C03/C04 → disputed_alts `['CLEAR4:DISPUTED_ROLE_1A_EXCEPTION']`; `audit_m01.py`: M01 role 1 → `REJECTED_DISPUTED_ALTERNATIVE` |
| **DEF-04** | Medium | Rule compliance | The permitted Classic p10 exception ("sometimes in wave 1 or A") can never appear at runtime: top-level role is `None`, and a child with a disputed alternative is ineligible. B1 asks to "preserve the p10 exceptions as separate unresolved branches". | `ew/counting.py::_geometry` (`role=None`); `pat/leaf.py::_eligible` | `audit_m01.py`: C01 role 1 → `eligible_as_child=False` |
| DEF-05 | Low | Rule compliance | MOD60 (Q) returns PASS or FAIL when both denominators agree. The rulebook says "No automatic selection", and the predicates module docstring says Q gates report DISPUTED. | `pat/predicates.py::MOD60` | Code review; `tm::test_m05_both_denominators_reported` asserts the current behaviour |
| DEF-06 | Medium | Measurements | FA and FAz are never produced (family `NEXT_AFTER_IMPULSE` matches no template; no impulse context is passed). FDZ local W/Y projections are not applied. | `ew/fibonacci.py::REGISTER`; `ew/counting.py::_record` (context only has PREV) | Scratch: zigzag rows = {FB, FC} |
| DEF-07 | Low | Measurements | FX is not produced for WXYXZ (labels X1/X2 vs target "X") | `ew/fibonacci.py::projections_for` | Scratch: WXYXZ rows = [] |
| DEF-08 | Medium | Alerts | CHANNEL and RESEARCH_SETUP categories are never emitted. `channeling.break_events`, `fibonacci.clusters` and `signals.evaluate_third_leg` are library-only (tests only). | `ew/alerts.py`, `ew/scanner.py`, `ew/engine.py` | grep: callers only in `tests/` |
| DEF-09 | Low | Lifecycle | No developing-stage NOTBEYOND5 watcher for C07 (a fifth exceeding 3 is only caught at completion) | `pat/template.py::stage_invalidations` | Scratch: C07 k=4 watchers = [CLEAR4] only |
| DEF-10 | Low | Documentation | UP/DOWN eps = 1 tick/(t5−t1) is an undocumented engineering choice | `pat/predicates.py::UP/DOWN` | Code review |
| DEF-11 | Medium | Channels | K7 never constructed (`k7=None`); K0 grouping not implemented | `ew/counting.py::_record`; `ew/channeling.py` | Code review |
| DEF-12 | Medium | Depth | Child proof is depth 1 only; 13/17-leaf extensions (k ≥ 2) cannot be verified; deeper internals `OUT_OF_SCOPE` | `pat/leaf.py::_compress_extension` (`k != 1` → None) | Code review |
| DEF-13 | Low | Theory coverage | Nine degrees (A05) not modelled; scales are not mapped to degree names | `ew/market_structure.py` | grep: no degree labels |
| DEF-14 | Low | Usability | Top-level role is unknown, so role-gated templates cap at UNCERTAIN; no parent-role propagation | `ew/counting.py::_geometry` | Scratch ROLE-NONE results |
| DEF-15 | Medium | MT5 data | Broker UTC offset unknown (`BROKER_SERVER_CLOCK`). Freshness and the UTC-based weekend heuristic are biased by the offset. | `ew/mt5_port.py::_to_utc`, `quality_report` | Prior probe (time basis = server clock); analytical |
| DEF-16 | Low | Scanner | AMBIGUOUS/UNMAPPED states are reserved, never assigned | `ew/scanner.py:54–55` | Code |
| DEF-17 | Medium | Performance | Projected full-universe pass of 4.4–7.3 h (13,087 symbols) | n/a | Prior synthetic benchmark |
| DEF-18 | Medium | Validation | Scores uncalibrated; no held-out / walk-forward evaluation on real data; no tick-mode replay; app not run end-to-end on the real terminal | n/a | `docs/elliott-wave/release-assessment.md`; this audit |
| DEF-19 | Low | Frontend | Main bundle 1.09 MB > 500 kB warning; no UI tests for `ElliottWavePage.tsx` | `frontend-vite` | Build output |
| DEF-20 | Low | Source verification | PDF figures not verifiable (no rasteriser): C14 drawing basis, A10–A15 charts, FEX labels | n/a | §2 |

No defect involves trading execution, credentials or production data.

---

## 12. Prioritised remediation roadmap

Proposed only. **No fix has been applied.** Each step should add a failing regression test first.

**P0: rule compliance (before any user-facing use)**

1. **DEF-01 / DEF-02:** make diagonal witnesses role-aware.
   - Restrict C05 / MB_DIAGONAL_1 to roles {5, C, 1} (with 1 as the "sometimes" branch, pending a decision on whether to mark it UNCERTAIN).
   - Restrict C06 / MB_DIAGONAL_2 to {1, A}.
   - Remove MB_DIAGONAL_1/2 from Modern global `WITNESS["I"]`, keeping only `witness_by_role["1"]`.
   - Add tests: a wave-3 child built from a diagonal must not be VERIFIED in either profile.
2. **DEF-03:** scope the CLEAR4 1/A alternative to C01 only, and never for a role-3 parent context. Add negative tests for C02, C03, C04 and M01.
3. **DEF-04:** decide, and get the user's approval on, how the permitted C01 1/A exception is surfaced. For example, a disputed child yields UNCERTAIN instead of ineligible, or a separate unresolved branch, per B1.

**P1: correctness and completeness**

4. **DEF-05:** MOD60 always reports both readings as DISPUTED/record-only. Update its test.
5. **DEF-15:** obtain or derive the broker UTC offset, for example by comparing tick time with UTC. Apply it to freshness and the weekend heuristic, and label results that are offset-unknown.
6. **DEF-08:** wire `break_events` into CHANNEL alerts and `evaluate_third_leg` into RESEARCH_SETUP alerts (research-only, no execution), or formally descope them in the docs.
7. **DEF-06 / DEF-07 / DEF-11:** pass previous-impulse context for FA/FAz; map FX to X1/X2; build K7 anchors from the W component; decide whether K0 is in scope.
8. **DEF-09:** add the C07 NOTBEYOND5 watcher.

**P2: validation and robustness**

9. Commit this audit's oracle, property, mirror and tick-scale checks as regression tests.
10. **DEF-18:** run the full app read-only against the real terminal, with the existing poller gated off. Build real-bar golden fixtures; create a false-negative corpus; run held-out / walk-forward evaluation; keep scores labelled as uncalibrated.
11. **DEF-17:** throughput work (prioritised universe, incremental per-timeframe scheduling, parallelism), plus a performance regression test.
12. **DEF-12 / DEF-14:** consider depth-2 child proof and parent-role propagation from the larger-degree context.

**P3: polish**

13. DEF-10 (document eps), DEF-13 (degree labels), DEF-16 (assign or remove the reserved states), DEF-19 (code-split, UI tests), DEF-20 (visual review of figures by a human).

---

## 13. Final readiness assessment

| Area | Status |
|---|---|
| Source verification | PARTIALLY VERIFIED |
| Traceability | PARTIALLY VERIFIED |
| Rule compliance | **FAILED** (DEF-01, DEF-02; DEF-03/04 Medium) |
| Mathematical verification | VERIFIED |
| Template coverage | PARTIALLY VERIFIED |
| MT5 data validation | PARTIALLY VERIFIED |
| Scanner and alert validation | PARTIALLY VERIFIED |
| Test execution | VERIFIED |
| Security and data integrity | VERIFIED |

**Overall: NOT READY.**

- **What is sound:** the arithmetic core, causality guarantees, profile isolation, store isolation and safety guarantees are solid and well tested.
- **What blocks readiness:** the child-verification grammar admits patterns the source forbids. This produces false-positive VERIFIED children, and therefore overstated certainty, on real data. The CLEAR4 exception scope also deviates from the rulebook.
- **Path to an internal research preview:** fix P0 (DEF-01 to DEF-04) with regression tests, then re-run this audit's checks.
- **Not appropriate for decision support** until P1 and P2 validation on real data are complete. Scores must remain labelled as uncalibrated diagnostics.

*End of report. No implementation changes were made. Awaiting approval before any remediation.*
