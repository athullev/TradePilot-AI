# Source Conformance Matrix: all 75 source concepts

| Item | Value |
|---|---|
| Audit | Final source-accuracy audit, 2026-12-25 |
| Commit | `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` |
| Evidence base | Visual and text inspection of both PDFs (see `PDF_PAGE_ANALYSIS.md`), the source matrix CSV, the rulebook JSON, the code, existing tests, and scratch runtime checks (scratchpad `audit_checks.py`, `audit_m01.py`, `audit_witness.py`, `audit_final.py`) |

Every row was **re-checked** in this audit. Statuses were not copied from `COMPREHENSIVE_AUDIT_REPORT.md`; where they differ, the "Change" column says so.

## Status definitions

| Status | Meaning |
|---|---|
| VERIFIED | Code and tests match the source condition, and runtime behaviour was confirmed |
| PARTIALLY VERIFIED | The core condition is correct, but part of the required behaviour is missing, latent-wrong or untested |
| NOT IMPLEMENTED | Required behaviour is absent at runtime |
| INCORRECT | Runtime-reachable behaviour contradicts a mandatory source condition or a spec policy |
| NOT APPLICABLE | No implementation obligation (provenance or illustration) |
| UNRESOLVED | The sources conflict, and a decision is needed before conformance can be judged |

## Classification codes

| Code | Meaning |
|---|---|
| MSR | Mandatory structural rule |
| PSR | Pattern-specific rule |
| GL | Guideline |
| TR | Typical relationship |
| EXC | Exception |
| UNR | Unresolved or disputed |
| HIST | Historical illustration |
| ENG | Engineering assumption |

## Abbreviations

**Paths:** `ew/` = `backend/services/elliott_wave/` and `pat/` = `ew/patterns/`.

**Test files** (all in `tests/elliott_wave/`):

| Abbreviation | File |
|---|---|
| `tc` | `test_patterns_classic.py` |
| `tm` | `test_patterns_modern.py` |
| `tme` | `test_measurements.py` |
| `te` | `test_engine.py` |
| `ti` | `test_integration.py` |
| `tms` | `test_market_structure.py` |
| `tsb` | `test_signals_backtesting.py` |

---

## A: framework (A01–A16)

| ID | Page | Exact source condition | Class | Figure | Rulebook | Implementation | Test | Runtime evidence | Status | Defect / missing | Change vs prior |
|---|---|---|---|---|---|---|---|---|---|---|---|
| A01 | 1–3 | Cover and contents | HIST | Cover | — | `ew/manifest.py` source digest | `te::test_rulebook_consistency` | Digest `50d1af48…` matches | NOT APPLICABLE | — | PASS → N/A |
| A02 | 4–5 | "On a smaller scale, within each of the impulsive waves … again five waves will be found" (p4) | MSR (structure) | FIG-T06 | leaf contract (spec B17) | `pat/leaf.py::child_evidence`, `ew/counting.py::Counter._children` | `tc::test_c01_wrong_child_and_missing_child` | Depth-1 child proof runs per leg | PARTIALLY VERIFIED | Depth 1 is the spec minimum (B17). k≥2 extension frontiers are unsupported (DEF-12). | same |
| A03 | 5–6, 10, 36 | "the three waves in the direction of the trend are impulses … The waves against the trend are corrections" (p5); "**only waves 1,3,5, A and C can be impulsive waves**" (p36) | MSR | FIG-T05, T06 | template children | `pat/classic.py`, `pat/modern.py` WITNESS; `pat/leaf.py::witnessed_kinds` | `tc::*` | `audit_witness.py`: a diagonal path witnesses "I" in role 3. `audit_final.py`: a contracting-triangle path witnesses "I" in roles 4, B, X, Y, Z, E, 2. | **INCORRECT** | C05 / MB_DIAGONAL_1 have no placement mask (DEF-01) | PARTIAL → INCORRECT |
| A04 | 7, 10 | Trends show no overlap; corrections overlap | MSR | FIG-T07 | CLEAR4, OVER14 | `pat/predicates.py::CLEAR4`, `OVER14` | `tc::test_full_path_envelope_drives_territory` | Closed-interval oracle: 4,000 cases, 0 mismatches | VERIFIED | — | same |
| A05 | 8 | Nine degrees with glyph table; "In theory the number of wave degrees is infinite" | PSR (labelling) | Degree table | — | none (scales S1–S3 only) | — | No degree ordinal on records | NOT IMPLEMENTED | DEF-13 | same |
| A06 | 9–10, 23 | Classic "very strict interpretation"; Modern "defined more patterns … in addition to the other trend patterns that a classic interpretation accepts" (p9, p23) | MSR (profiles) | — | profiles section | `ew/counting.py::profile_specs` | `tm::test_modern_module_never_imports_classic`, `te::test_profile_order_independence` | Isolation verified | **UNRESOLVED** | SC-05: the source implies Modern ⊇ Classic; the spec/rulebook restrict Modern top level to M01–M07 with reference-only bases. Code follows the spec. | PASS → UNRESOLVED |
| A07 | 9, 36–37 | "the pattern must have an internal structure as described" (p9); "Check if the required internal structure … comply" (p37) | MSR | — | child kinds | `pat/leaf.py`, `pat/geometry.py::_kind_satisfies` | `tc::test_c05_positive_and_child_swap_with_c06` | A triangle is also classed as "I" via C05 | **INCORRECT** | DEF-01 / DEF-21 | PARTIAL → INCORRECT |
| A08 | 35–37 | "Design as many scenarios as the Wave Principle allows"; invalidation exits | GL / process | — | — | `ew/trajectory.py`, `pat/template.py::stage_invalidations` | `te::test_scenarios_have_zones_horizon_and_invalidation`, `te::test_watcher_invalidates_developing_prefix` | Watchers fire on synthetic data | PARTIALLY VERIFIED | C07 NOTBEYOND5 watcher missing (DEF-09; spec C5 "every condition enforceable") | PASS → PARTIAL |
| A09 | 38 | Discipline, stops, "a 100% score is impossible" | GL | — | — | `ew/signals.py` (analysis-only); `ew/mt5_port.py` allowlist | `te::test_numerical_core_imports_no_terminal_db_web_or_execution`, `ti::test_port_blocks_forbidden_and_unknown_calls` | No execution path | VERIFIED | — | same |
| A10 | 38–39 | "The pattern can be an impulse only if the 4th wave does not overlap the first … first signal … confirmation" | MSR + process | FIG-T39 (label typo "1 or B") | CLEAR4 watcher | `stage_invalidations` (CLEAR4 inclusive at pivot 1) | `te::test_watcher_invalidates_developing_prefix` | Watcher level = top of 1 | PARTIALLY VERIFIED | No historical fixture (no data in source). Mirror tests exist. | same |
| A11 | 40 | Matrix: "First crossing differs from confirmation … keep both hypotheses" | HIST + process | Dow chart p40 | — | `ew/signals.py` fresh crossing; alternatives in `Counter.run_scale` | `tsb::test_third_leg_qualifies_on_fresh_crossing_only` | Library behaviour | PARTIALLY VERIFIED | Setup logic is not wired into the scanner (DEF-08) | NOT IMPL → PARTIAL |
| A12 | 41 | Matrix: "Distinguish three versus five on the rise … No future completion assumed" | HIST + process | Dow chart p41 | — | leaf 3 vs 5 kinds; causal engine | `tms::test_future_randomisation_never_changes_earlier_output` | Causality verified; 3/5 kind logic affected by DEF-01 | PARTIALLY VERIFIED | DEF-01 | NOT IMPL → PARTIAL |
| A13 | 42–43 | Matrix: "Retrospective example only … Never infer exact projection origin" | HIST | Charts p42–43 | FEX | `fibonacci.REGISTER` FEX `reusable=False` | `tme::test_dow_chart_examples_never_reusable` | FEX never produced | VERIFIED | — | NOT IMPL → VERIFIED |
| A14 | 43–44 | "if you concentrate on the 3rd wave … strong probability" | HIST / ENG (D7) | Chart p44 | D7 | `ew/signals.py::evaluate_third_leg` | `tsb::test_third_leg_*` | Tests pass; not called by scanner | PARTIALLY VERIFIED | DEF-08 | same |
| A15 | 45 | Matrix: "Mirror rising setup … Gap stress test" | HIST | 1987 chart | D7 | `signals`, `backtesting.simulate_intent` | `tsb::test_f_t14_gap_through_stop_fills_at_open` | Library only | PARTIALLY VERIFIED | DEF-08 | NOT IMPL → PARTIAL |
| A16 | 46–47 | Index and back page | HIST | — | — | — | — | — | NOT APPLICABLE | — | PASS → N/A |

## C: Classic templates (C01–C21)

| ID | Page | Exact source condition (abridged quote) | Class | Figure | Rulebook | Implementation | Test | Runtime evidence | Status | Defect / missing | Change |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C01 | 10–11 | "Wave 2 cannot be longer in price than wave 1 … must not go beyond the origin"; "Wave 3 is never the shortest"; "Wave 4 cannot overlap wave 1, except in diagonal triangles and **sometimes in wave 1 or A waves, but never in a third wave**"; "Wave 5 must exceed the end of wave 3" | MSR + EXC | FIG-T10 | ORIGIN2, NS3, CLEAR4, BEYOND5; [I R I R I] | `pat/classic.py` C01; `pat/predicates.py` | `tc::test_c01_*` (6) | 23 gate oracles, 0 mismatches. `audit_m01.py`: C01 role 1 with overlap → `REJECTED_DISPUTED_ALTERNATIVE` but `eligible_as_child=False`. | PARTIALLY VERIFIED | The p10 exception is unreachable at child level and top level (DEF-04) | same |
| C02 | 11–12 | Extension rules: "**Wave 4 cannot overlap wave 1.**" (no exception); "composed of 5, 9, 13 or 17 waves" | MSR | FIG-T11 | + EXPAND1 | C02 | `tc::test_c02_requires_five_leg_child_in_one` | `audit_checks.py`: C02 role 1 overlap → disputed alternative attached | PARTIALLY VERIFIED | DEF-03 (latent wrong exception); DEF-12 (13/17) | same |
| C03 | 11–12, 39 | as C02 | MSR | FIG-T11 | + EXPAND3 | C03 | `tc::test_c03_expansion_in_third_and_known_unexpanded_third` | as C02 | PARTIALLY VERIFIED | DEF-03, DEF-12 | same |
| C04 | 11–12, 29, 33 | as C02 | MSR | — | + EXPAND5 | C04 | `tc::test_c04_shortest_third_rejected` | as C02 | PARTIALLY VERIFIED | DEF-03, DEF-12 | same |
| C05 | 12–13 | "Waves 4 and 1 do overlap. Wave 4 can't go beyond the origin of wave 3 … Wave 1 is the longest wave and wave 5 the shortest. The channel lines … must converge." **"occur in waves 5, C and sometimes in wave 1."** **"Don't confuse them with corrective triangles."** | MSR + PSR (placement) | FIG-T12 ("5 or C") | OVER14, HOLD2, NS3, LONG1, SHORT5, CONVERGE. **No role gate.** | C05; `classic.WITNESS["I"]` | `tc::test_c05_*` | `audit_witness.py`: role 3 → I via C05. `audit_final.py`: C13 triangle path → I via C05 in every role. | **INCORRECT** | DEF-01 (no placement mask); SC-01 (rulebook omission vs source p13 and matrix "compare … triangle by role") | PARTIAL → INCORRECT |
| C06 | 13–14 | "Internally waves 1, 3 and 5 have an impulsive wave structure"; "occur in waves 1 and A"; "Experience shows it can also occur in a wave 5 or C, **though the Elliott Wave Principle does not allow this**" | MSR + PSR + UNR | FIG-T13 | + ROLE12; [I R I R I] | C06; `_role(("1","A"))` | `tc::test_c06_parent_five_fails_placement` | `audit_final.py`: role 5/C → FAIL, alt=None | PARTIALLY VERIFIED | DEF-22: spec B5/B8 requires a disputed terminal variant | PASS → PARTIAL |
| C07 | 14–15 | "the fifth wave does not exceed the third … **only slightly beyond** … can also be classified as a kind of failure"; "**A failure can only occur in a fifth wave or a C wave**, but normally not in the fifth wave of wave 3" | MSR + GL + UNR | FIG-T14 ("1, 5, A? or C") | ORIGIN2, NS3, CLEAR4, NOTBEYOND5, ROLE5C | C07 | `tc::test_c07_roles_and_bounds` | Oracles OK | PARTIALLY VERIFIED | DEF-09 (watcher); DEF-24 (near miss); SC-07 (figure vs text) | PASS → PARTIAL |
| C08 | 15–16 | "Waves A and C are impulses … **The B wave retraces no more then 61.8% of A. The C wave must go beyond the end of A.** The C wave normally is at least equal to A." | MSR + GL | FIG-T15 | BMAX, CBEYOND; [I R I] | C08 | `tc::test_c08_*` (3) | Exact 618/1000 boundary verified | VERIFIED | Guideline "≥ A" correctly ungated | same |
| C09 | 9–10, 16–17, 31 | "a double of 7 waves separated by an X wave"; WXY labelling | PSR | FIG-T16 | LINK; [ZZ X ZZ] | C09 | `tc::test_c09_double_zigzag_and_flat_y_falls_back_to_c16` | LINK tests pass | VERIFIED | K7 not wired (separate row) | same |
| C10 | 9–10, 16–17 | "a triple of 11 waves separated by two X waves" | PSR | — | LINK | C10 | `tc::test_c10_*` | pass | VERIFIED | — | same |
| C11 | 17–18 | "Wave C is an impulse, wave A and B are corrective. **Wave B retraces more then 61.8% of A.** … Wave C shouldn't go beyond the end of A." | MSR + GL | FIG-T17 | BMIN; [R R I] | C11 | `tc::test_c11_flat` | pass | VERIFIED | "Shouldn't" treated as a guideline (SC-11) | same |
| C12 | 18–19, 37 | "**Wave B retraces beyond the end of the previous impulse, which is the start of wave A.**" | MSR | FIG-T18 | BORIGIN | C12 | `tc::test_c12_expanded_flat` | pass | VERIFIED | p19 "five waves" typo (SC-13) | same |
| C13 | 19–20, 30, 33–34 | "Wave 4 and 1 do overlap … contracting … wave 1 is the longest wave and wave 5 the shortest"; "**Triangles occur only in waves B, X and 4. Never in wave 2 or A.**"; E "cannot be longer than wave C!" (p34) | MSR | FIG-T19 ("B, X or E") | TRI, OVER14, HOLD2, NS3, LONG1, SHORT5, ELEC | C13 | `tc::test_c13_contracting`, `tc::test_c13_unknown_role_is_conditional` | `audit_final.py`: as a role-4/B/X child it yields {I, R, R5}, so UNCERTAIN instead of VERIFIED | PARTIALLY VERIFIED | DEF-01 impact (spurious diagonal fork); SC-06 | PASS → PARTIAL |
| C14 | 19–20 | "In an expanding Triangle, wave 1 is the shortest and wave 5 the longest" | MSR | FIG-T20 | TRI, OVER14, HOLD2, NS3, SHORT1, LONG5 | C14 + `validator._c14_drawing` | `tc::test_c14_drawing_case_disputed_and_text_compatible_case` | Drawing dispute surfaced | VERIFIED | — | same |
| C15 | 20 | "Running Triangle: … B wave exceeds the origin of wave A." | PSR | — | TRI, OVER14, HOLD2, NS3, BORIGIN | C15 | `tc::test_c15_running_modifier_without_base_stays_conditional` | pass | VERIFIED | — | same |
| C16 | 20–21, 23 | "All types of corrective patterns can combine … **A triangle in a Combination should normally occur at the end.**" | PSR + GL | **FIG-T21 (triangle as Y)** | LINK; [R X R] | C16; leaf child proof | `tc::test_c16_impulsive_x_fails` | `audit_final.py`: triangle Y child → **FAIL** ("Known ('I',) where R is required") | **INCORRECT** | DEF-21: the source's own p21 example cannot be accepted; spec B3 requires disputed | PASS → INCORRECT |
| C17 | 9, 17, 20–21, 23 | WXYXZ as C16 | PSR | FIG-T21 | LINK; [R X R X R] | C17 | `tc::test_c17_requires_both_connectors` | Same mechanism for a terminal Z triangle (role "Z" → FAIL) | **INCORRECT** | DEF-21 | PASS → INCORRECT |
| C18 | 21, 23 | "double or triple three … combines Flats separated by X waves" | PSR | — | LINK; [FL X FL] | C18 | `tc::test_c18_and_c19_flat_components` | pass | VERIFIED | — | same |
| C19 | 21, 23 | as C18 | PSR | — | LINK | C19 | same | pass | VERIFIED | — | same |
| C20 | 22–23 | "The B wave must be composed of three waves. The C wave must be composed of five waves. Wave C must be very short … **must not retrace more than 100% of wave B but more than 60% of wave A**" | MSR + UNR | FIG-T22 | ELON(P), CMAX, C60A, SHORTC(Q); [R R3 I5] | C20 | `tc::test_c20_running_flat_is_disputed` | `audit_final.py`: B inside origin → ELON FAIL, no alternative | PARTIALLY VERIFIED | DEF-23 (spec: "Record alternative if B does not exceed origin") | PASS → PARTIAL |
| C21 | 16–17, 21, 23, 34 | "An X wave … is always corrective and can take many forms like a Zigzag, Double Zigzag, Flat, Expanded Flat, combination and a triangle" | MSR | — | BRIDGE; `top_level=False` | C21 | `tc::test_c21_connector_needs_x_slot` | pass | VERIFIED | — | same |

## M: Modern templates (M01–M07)

| ID | Page | Exact source condition | Class | Figure | Rulebook | Implementation | Test | Runtime evidence | Status | Defect | Change |
|---|---|---|---|---|---|---|---|---|---|---|---|
| M01 | 23–24 | "**Wave 4 is allowed to retrace between 51.5% and 62%, without penetrating the region of wave 1.**"; "**never in a wave 3!**" | PSR + MSR | FIG-T23 | ORIGIN2, NS3, CLEAR4, BEYOND5, DEEP4(P), NOT3 | `pat/modern.py` M01 | `tm::test_m01_*` | `audit_m01.py`: role 1 overlap → `REJECTED_DISPUTED_ALTERNATIVE` (exception attached) | PARTIALLY VERIFIED | DEF-03 | same |
| M02 | 24–25 | "exactly the same as a Zigzag, except … **B wave is allowed to retrace more than 61.8%** of wave A" | PSR + ENG split | FIG-T24 | BDEEP(P), CBEYOND | M02 | `tm::test_m02_*` | pass | VERIFIED | The P split is labelled | same |
| M03 | 25 | "**Wave C fails to go beyond the end of wave A**"; C "shorter than wave A" | PSR | FIG-T25 | BMAX, CSHORTA, CNOTBEYOND | M03 | `tm::test_m03_running_zigzag` | pass | VERIFIED | — | same |
| M04 | 26 | "exactly the same as a Flat, except … **wave C does not reach the end of wave A and therefore is shorter than wave B**" | PSR | FIG-T26 | BMIN, CBEFORE, CSHORTB | M04 | `tm::test_m04_failed_flat` | pass | VERIFIED | — | same |
| M05 | 26–27, 22 | "exactly the same as a Running Flat, except … it **must retrace more than 60%**" (reference leg unstated) | PSR + UNR | FIG-T26 | ELON(P), CMAX, CBEFORE, MOD60(Q) | M05 | `tm::test_m05_both_denominators_reported` | Agrees with spec vector "17/20 passes A, 17/35 fails B. Disputed. At C=108 both ratios pass." ELON has no alternative. | PARTIALLY VERIFIED | DEF-23 (DEF-05 rejected) | same |
| M06 | 20, 27 | "a triangle, which slopes upwards" | PSR + ENG (slope) | — | C13 gates + UP(P) | M06 | `tm::test_m06_m07_slopes`, `tm::test_m06_level_midline_fails` | eps = h/(t5−t1), per spec D5 | VERIFIED | — | same |
| M07 | 20, 27 | "a triangle, which slopes downwards" | PSR + ENG | — | + DOWN(P) | M07 | `tm::test_m06_m07_slopes` | as M06 | VERIFIED | — | same |

## F: Fibonacci register (22 rows)

All rows are implemented in `ew/fibonacci.py::REGISTER` and `projections_for`. Every Fibonacci row is evidence only: TR, GL or Q classes in the source's "Targets" section. **None is a gate**, which matches the source: p32 says ">76% … doesn't break any rules".

| ID | Page | Exact source wording | Class | Anchors (spec D9–D12) | Test | Runtime evidence | Status | Defect | Change |
|---|---|---|---|---|---|---|---|---|---|
| F00 | 31–32 | "waves are often related … by the ratios of 2.618, 1.618, 1, 0.618, 0.382 and 0.236" | TR | context; not reusable | `tme::test_rounded_ratios_kept_separate_but_not_double_scored` | Never scored | VERIFIED | — | same |
| F01 | 32 | "tends to stop at the base of the previous correction … often coincides with a 38.2% or 61.8% retracement of the previous correction" | TR | PREV→P0, O=P0, d=s | `tme::test_strict_76pct_warning_and_missing_prior_leg` | 103.09 independent match | VERIFIED | — | same |
| F02 | 32 | "retraces at least 38.2% but mostly 61.8% or more … more than 76% is highly suspicious, although it doesn't break any rules yet" | TR (UNR "at least") | P0→P1, O=P1, d=−s | same | 107.64 match; flag >0.76 | VERIFIED | — | same |
| F03 | 32 | "at least equal to wave 1, except for a Triangle … 161% … or even 261%" | Q | P0→P1, O=P2, d=s | `tme::test_d3_worked_example_and_mirror` | 142.36; fit 0.75 | VERIFIED | — | same |
| F04 | 33 | "retraces at least 23% … more often reaches a 38.2% … 14%" | TR | P2→P3, O=P3, d=−s | `tme::test_tolerance_components` | 134.72 match | VERIFIED | — | same |
| F05 | 33 | "normally is equal to wave 1, or … 61.8%" | TR | P0→P1, O=P4, d=s | `tme::test_net_displacement_versus_sum_and_extension_gating` | 160 match | VERIFIED | — | same |
| F05b | 33 | "same relationships to wave 3" | TR | P2→P3, O=P4 | same | 164.72 | VERIFIED | — | same |
| F05c | 33 | "61.8% of the net length of wave 1 and 3 together" | Q | P0→P3, O=P4 | same | 170.90 | VERIFIED | — | same |
| F05d | 33 | "If wave 5 is the extended wave it mostly will be 161.8% of wave 3" | TR (hypothesis) | P2→P3, O=P4 | same | C04 only | VERIFIED | — | same |
| F05e | 33 | "or 161.8% of the net length" | Q | P0→P3, O=P4 | same | C04 only | VERIFIED | — | same |
| FA | 33 | "When wave A is part of a Triangle, B or 4 it often retraces 38.2% of the complete previous 5 wave" | TR | prior impulse 0→5, O=P0 | none | Never generated (family `NEXT_AFTER_IMPULSE` matches no template) | NOT IMPLEMENTED | DEF-06 | same |
| FAz | 33 | "In a Zigzag it often retraces 61.8% of the fifth wave" | TR | prior fifth, O=P0 | none | Never generated | NOT IMPLEMENTED | DEF-06 | same |
| FB | 33 | "In a Zigzag, wave B mostly retraces 38.2% or 61.8% of wave A" | TR | P0→PA, O=PA, d=−s | `tme::*` | generated | VERIFIED | — | same |
| FBf | 33 | "In a Flat, it is approximately equal to wave A" | TR | same | `tme::*` | FLAT family | VERIFIED | — | same |
| FBx | 33 | "In an Expanded Flat, it usually will travel a distance of 138.2%" | TR | same | `tme::*` | EXPANDED_FLAT | VERIFIED | — | same |
| FC | 33 | "at least 61.8% of wave A … shorter … normally is a failure … equal to wave A or … 161.8%" | TR | P0→PA, O=PB, d=s | `tme::*` | generated | VERIFIED | — | same |
| FCt | 33 | "In a contracting Triangle wave C often is 61.8% of wave A" | TR | same | `tme::test_e_length_cap_target_and_missing_x_base` | 116.36 | VERIFIED | — | same |
| FD | 33 | "wave D often travels 61.8% of wave B" | TR | PA→PB, O=PC, d=−s | same | 106.112 | VERIFIED | — | same |
| FE | 34 | "wave E often travels 61.8% of wave C. It cannot be longer than wave C!" | TR (+ MSR via ELEC) | PB→PC, O=PD | same | 114.416; ELEC separate | VERIFIED | — | same |
| FX | 34 | "Wave X minimally retraces 38.2% of the previous A-B-C; a retracement of 61.8% is also common" | Q | preceding ABC, O=its end, d=opposite | same | WXY yes; WXYXZ none | PARTIALLY VERIFIED | DEF-07 | same |
| FDZ | 16–17, 31, 34 | no numeric W/Y multiple | — | local legs + FX + K7 | none | Local W/Y projections and K7 absent | PARTIALLY VERIFIED | DEF-06, DEF-11 | same |
| FEX | 42–43 | "minimal price increase of 25%"; drawn 1.62 / 2.62 | HIST | excluded | `tme::test_dow_chart_examples_never_reusable` | excluded | VERIFIED | — | same |

## K: channels (K0–K8)

Anchors were checked against the drawings on pp. 27–31 (see `PDF_PAGE_ANALYSIS.md` §1.1).

| ID | Page | Exact source wording | Class | Drawing anchors | Implementation | Test | Runtime evidence | Status | Defect | Change |
|---|---|---|---|---|---|---|---|---|---|---|
| K0 | 27 | "channels indicate which waves should be grouped together"; "If these waves do not equate properly, you have a strong indication to search for an alternative count" | GL | Nested ABC channels | none | none | none | NOT IMPLEMENTED | DEF-11 | same |
| K1 | 28 | "Connect the origin of wave 1 … zero, and the end of wave 2. Then draw a parallel line from the top of wave 1" | GL/TR | 0–2 base; parallel through 1 | `build_channels` K1 (0,2)∥1 | `tme::test_d5_impulse_channel_arithmetic` | 117.857… matches | VERIFIED | — | same |
| K2 | 28–29 | "connecting the end of wave 1 and wave 3 … parallel line from the end of wave 2" | GL | 1–3; ∥ through 2 | K2 (1,3)∥2 | same | 121.36… | VERIFIED | — | same |
| K3 | 29 | "connecting the end of wave 2 and wave 4 … parallel line from the end of wave 3" | GL | 2–4; ∥ 3 | K3 | same | 136.0 | VERIFIED | Throw-over is evidence only | same |
| K4 | 30 | "trend line connecting wave 2 and 4 and draw a parallel line from wave 1(!)" | GL | 2–4; ∥ 1 | K4 | same | 132.0 | VERIFIED | — | same |
| K5 | 30 | "connecting the origin of wave A and the end of wave B to get a target for wave D" | GL | 0–B | K5 (0,2) | `tme::test_d5_triangle_lines_and_no_future_anchor` | 108.0 | VERIFIED | — | same |
| K6 | 30 | "connecting wave A and the end of wave C to get a target for wave E" | GL | A–C | K6 (1,3) | same | 112.0 | VERIFIED | — | same |
| K7 | 31 | "Double Zigzags tend to fit a channel almost perfectly" | GL + ENG anchors | Upper line origin/B/X/B; lower A/C/A/C. Consistent with spec D5 "origin and B … parallel through A". | K7 branch exists; `counting._record` passes `k7=None` | none | never built | NOT IMPLEMENTED | DEF-11 | same |
| K8 | 12–14, 19–20 | "The channel lines of Diagonals must converge"; triangles "normally have a wedged shape" | MSR (diag 1 converge) + GL | 1–3 and 2–4 | K8 evidence; CONVERGE gate | `tc::test_c05_parallel_lines_fail_convergence` | Exact Fraction oracle, 0 mismatches | VERIFIED | — | same |

---

## Updated conformance counts (75 concepts)

| Group | VERIFIED | PARTIALLY VERIFIED | NOT IMPLEMENTED | INCORRECT | NOT APPLICABLE | UNRESOLVED | Total |
|---|---|---|---|---|---|---|---|
| A (16) | 3 | 7 | 1 | 2 | 2 | 1 | 16 |
| C (21) | 10 | 8 | 0 | 3 | 0 | 0 | 21 |
| M (7) | 5 | 2 | 0 | 0 | 0 | 0 | 7 |
| F (22) | 18 | 2 | 2 | 0 | 0 | 0 | 22 |
| K (9) | 7 | 0 | 2 | 0 | 0 | 0 | 9 |
| **Total** | **43** | **19** | **5** | **5** | **2** | **1** | **75** |

The five INCORRECT concepts are A03, A07, C05, C16 and C17. All five trace to two root causes:
- DEF-01: diagonal type 1 has no placement mask.
- DEF-21: TRI has no policy for a triangle as the terminal Y/Z of a combination.

**The engine is not source-conformant.**
