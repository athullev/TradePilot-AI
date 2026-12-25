# Final Rule Verification: gates, templates, measurements, channels and exceptions

| Item | Value |
|---|---|
| Audit | Final source-accuracy audit, 2026-12-25 |
| Commit | `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` |
| Gate implementation | `backend/services/elliott_wave/patterns/predicates.py::ALL_PREDICATES` |
| Gate classes | Preserved from the rulebook. H = 29, P = 8, Q = 2. No E-class gate exists; E items are parameters, not gates. |
| Statuses | VERIFIED / PARTIALLY VERIFIED / NOT IMPLEMENTED / INCORRECT / UNRESOLVED |

Abbreviations:

| Abbreviation | Meaning |
|---|---|
| "Oracle 0 mm" | Independent scratch re-implementation, 4,000 random alternating paths with random wick envelopes, 0 mismatches (`audit_checks.py`) |
| `tc` / `tm` | `tests/elliott_wave/test_patterns_classic.py` / `test_patterns_modern.py` |
| `tme` | `tests/elliott_wave/test_measurements.py` |

---

## 1. All 39 gates

| Gate | Class | Source wording (page) | Spec note (B4–B6) | Predicate semantics | Used by | Positive / negative tests | Boundary | Exception handling | Status |
|---|---|---|---|---|---|---|---|---|---|
| ORIGIN2 | H | "Wave 2 cannot be longer in price than wave 1, and it must not go beyond the origin of wave 1" (p10, p12, p15, p36) | Equality allowed; check full path | L2≤L1 ∧ min_q(path2)≥0 | C01–C04, C07, M01 | `tc::test_c01_origin_equality_and_one_below` (100 pass, 99 fail); oracle 0 mm | Equality passes, as spec F-T02 requires | Watcher while k≤2 | VERIFIED |
| NS3 | H | "Wave 3 is never the shortest when compared to waves 1 and 5" (p10); diagonal/triangle "Wave 3 cannot be the shortest wave" (p13, p14, p19) | Tie policy E; diagonal set 1,3,5 (E) | L3≥min(L1,L5) | impulse, diagonal and triangle families | `tc::test_c01_uniquely_shortest_third`; oracle 0 mm | Tie passes (E) | — | VERIFIED |
| CLEAR4 | H | "Wave 4 cannot overlap wave 1, except in diagonal triangles and **sometimes in wave 1 or A waves, but never in a third wave**" (p10, p15); extensions: "**Wave 4 cannot overlap wave 1**" (p12); M01: "**without penetrating the region of wave 1**" (p24); "In wave 3 there is never an overlap" (p36) | "Closed path intervals. Touch is a boundary dispute … For an ordinary impulse or failure in role 1/A with penetration, record possible exception as disputed. **No exception within a third, in extensions or M01.**" | Closed-interval intersection empty → PASS; touch → DISPUTED; overlap → FAIL, with alternative `DISPUTED_ROLE_1A_EXCEPTION` whenever role ∈ {1, A}, **in every template** | C01–C04, C07, M01 | `tc::test_c01_clear4_touch_is_disputed_and_role_exception_recorded`; closed-interval oracle 0 mm; **no negative test for C02–C04 or M01** | Touch = DISPUTED: correct | **Wrong scope (DEF-03):** exception attached in C02–C04 and M01. **Permitted C01 branch unreachable (DEF-04).** | PARTIALLY VERIFIED |
| BEYOND5 | H | "Wave 5 must exceed the end of wave 3" (p10); "Wave 5 exceeds the end of wave 3" (p12) | End, not wick | q5>q3 | C01–C04, M01 | oracle 0 mm; spec test "At 5=125 fail BEYOND5" | Equality fails (strict): correct | — | VERIFIED |
| NOTBEYOND5 | H | "Wave 5 fails to go beyond the end of wave 3" (p15) | "No positive allowance for a slight excess" | q5≤q3 | C07 | `tc::test_c07_roles_and_bounds`; oracle 0 mm | Equality passes ("fails to go beyond") | Near miss not tracked (DEF-24). **No developing watcher (DEF-09).** | VERIFIED (gate) |
| EXPAND1 | P | "It is composed of 5, 9, 13 or 17 waves" (p11); "As a minimum … 9 waves, though 13 or 17 waves could occur" (p12) | Expansion evidence | expanded(1) ∧ leaves ∈ {9,13,17} | C02 | `tc::test_c02_requires_five_leg_child_in_one` | 9 resolvable; 13/17 → PENDING | — | PARTIALLY VERIFIED (DEF-12) |
| EXPAND3 | P | same | same | expanded(3) | C03 | `tc::test_c03_*` | same | — | PARTIALLY VERIFIED |
| EXPAND5 | P | same | same | expanded(5) | C04 | `tc::test_c04_*` | same | — | PARTIALLY VERIFIED |
| OVER14 | H | "Waves 4 and 1 do overlap" (p13, p14, p19) | "Point contact alone disputed" | width>0; width 0 → DISPUTED | C05, C06, C13–C15, M06/7 | oracle 0 mm | Touch DISPUTED | — | VERIFIED |
| HOLD2 | H | "Wave 4 can't go beyond the origin of wave 3" (p13, p14, p19) | Expanding conflict noted | min_q(path4)≥q2 | same | oracle 0 mm; C14 drawing dispute test | Equality passes | C14 drawing → `DISPUTED_DRAWING_MATCH` | VERIFIED |
| LONG1 | H | "Wave 1 is the longest wave" (p13, p14, p19) | All-five reading | L1≥max(L2..L5) | C05, C06, C13, M06/7 | oracle 0 mm | Ties pass | — | VERIFIED |
| SHORT5 | H | "wave 5 the shortest" | All five | L5≤min(L1..L4) | same | oracle 0 mm | Ties pass | — | VERIFIED |
| SHORT1 | H | "In an expanding Triangle, wave 1 is the shortest" (p19) | Expanding only | L1≤min | C14 | oracle 0 mm | Ties pass | — | VERIFIED |
| LONG5 | H | "and wave 5 the longest" (p19) | Expanding only | L5≥max | C14 | oracle 0 mm | Ties pass | — | VERIFIED |
| CONVERGE | H | "The channel lines of Diagonals must converge" (p13) | Normalized gap; E anchors | gap(t2)>gap(t5)>0 | C05 (not C06: correct, p14 has no such rule) | `tc::test_c05_parallel_lines_fail_convergence`; Fraction oracle 0 mm | Parallel fails | — | VERIFIED |
| ROLE12 | H | "Diagonal triangles type 2 occur in waves 1 and A" (p14); "Experience shows it can also occur in a wave 5 or C, though the Elliott Wave Principle does not allow this" (p13) | "**Observed terminal variant disputed.**" | role ∈ {1, A}; None → PENDING | C06, MB_DIAGONAL_2 | `tc::test_c06_parent_five_fails_placement` | — | **Role 5/C → plain FAIL, no alternative** (`audit_final.py`; DEF-22) | PARTIALLY VERIFIED |
| ROLE5C | H | "A failure can only occur in a fifth wave or a C wave, but normally not in the fifth wave of wave 3" (p15) | "Fifth inside 3 disfavoured only" | role ∈ {5, C} | C07 | `tc::test_c07_roles_and_bounds` | — | "Normally not …" correctly not gated | VERIFIED |
| TRI | H | "**Triangles occur only in waves B, X and 4. Never in wave 2 or A.**" (p20); figures say "B, X or E" (p19, p20); "A triangle in a Combination should normally occur at the end" (p21), with figure triangle = Y | "Never 2 or A. **Compound terminal placement conflicts with literal list.**" B3: "A terminal Y/Z triangle may be shown as the p21 interpretation while strict direct placement remains disputed." | role ∈ {B, X, X1, X2, 4} | C13–C15, M06/7, MB_CONTRACTING_TRIANGLE | `tc::test_c13_unknown_role_is_conditional` | — | **Role Y/Z → plain FAIL** (DEF-21). Figure "E": UNRESOLVED (SC-06). | PARTIALLY VERIFIED |
| NOT3 | H | "Impulse 2 patterns mostly occur in waves 1, A or C, **never in a wave 3!**" (p24) | Unknown role pending | role≠3 | M01 | `audit_witness.py` confirms M01 blocked in role 3 | — | — | VERIFIED |
| BMAX | H | "The B wave retraces no more then 61.8% of A" (p16) | Exact integer products | 1000·LB≤618·LA | C08, M03, MB_ZIGZAG | `tc::test_c08_exact_618_boundary_on_integers`; oracle 0 mm | 618/1000 passes; 619 fails | — | VERIFIED |
| CBEYOND | H | "The C wave must go beyond the end of A" (p16) | Strict | qC>qA | C08, M02 | oracle 0 mm | Equality fails | — | VERIFIED |
| LINK | H | "All types of corrective patterns can combine"; "X … always corrective" (p21, p23) | Distinct connector roles | component tree valid ∧ corrective connectors | C09, C10, C16–C19 | `tc::test_c09…`, `tc::test_c16_impulsive_x_fails`, `tc::test_c17…` | — | Component child proof affected by DEF-21 | VERIFIED (gate) |
| BMIN | H | "Wave B retraces more then 61.8% of A" (p17) | Strict | 1000·LB>618·LA | C11, M04, MB_FLAT | oracle 0 mm | 618 fails | — | VERIFIED |
| BORIGIN | H | "Wave B retraces beyond the end of the previous impulse, which is the start of wave A" (p18); running triangle "B wave exceeds the origin of wave A" (p20) | Correct start anchor | qB<0 | C12, C15 | oracle 0 mm | Equality fails | — | VERIFIED |
| ELEC | H | "It cannot be longer than wave C!" (p34) | Contracting only | LE≤LC | C13, M06/7 | oracle 0 mm | Equality passes | — | VERIFIED |
| ELON | P | Running flat figures show B beyond the origin (p22, p26); "elongated B wave" (p22) | "**Record alternative if B does not exceed origin.**" | qB<0 | C20, M05, MB_RUNNING_FLAT | oracle 0 mm | — | **No alternative recorded** (DEF-23) | PARTIALLY VERIFIED |
| CMAX | H | "Wave C must not retrace more than 100% of wave B" (p22) | p22 limit | LC≤LB | C20, M05 | oracle 0 mm | Equality passes | — | VERIFIED |
| C60A | H | "… but more than 60% of wave A" (p22) | Strict | 5·LC>3·LA | C20 | oracle 0 mm | 60% exactly fails | — | VERIFIED |
| SHORTC | Q | "Wave C must be very short and normally will not reach the price territory of A" (p22) | "Very short has no cutoff. Default unresolved." | Always DISPUTED, with observations | C20 | `tc::test_c20_running_flat_is_disputed` | — | Correctly unresolved | VERIFIED |
| BRIDGE | H | X wave "always corrective" (p23) | Slot X1/X2, flanks | slot ∈ {X1, X2} ∧ flanks | C21 | `tc::test_c21_connector_needs_x_slot` | — | — | VERIFIED |
| DEEP4 | P | "Wave 4 is allowed to retrace between 51.5% and 62%" (p24) | "Inclusive v1 … Division by leg 3 is interpretation" | 515·L3≤1000·L4≤620·L3 | M01 | `tm::test_m01_exact_edges_and_grid`; oracle 0 mm | Inclusive edges | — | VERIFIED |
| BDEEP | P | "B wave is allowed to retrace more than 61.8% of wave A" (p25) | "Permission alone does not force this split" | 1000·LB>618·LA | M02 | `tm::test_m02_and_c08_split_exactly_at_618` | 618 → C08 side | P split labelled | VERIFIED |
| CSHORTA | H | Running zigzag: C shorter than A (p25) | — | LC<LA | M03 | oracle 0 mm | — | — | VERIFIED |
| CNOTBEYOND | H | "Wave C fails to go beyond the end of wave A" (p25) | "Allow arrival, forbid passage" | qC≤qA | M03 | oracle 0 mm | Equality passes | — | VERIFIED |
| CBEFORE | H | "wave C does not reach the end of wave A" (p26) | Strict | qC<qA | M04, M05 | oracle 0 mm | Equality fails | — | VERIFIED |
| CSHORTB | H | "therefore is shorter than wave B" (p26) | — | LC<LB | M04 | oracle 0 mm | — | — | VERIFIED |
| MOD60 | Q | "it must retrace more than 60%" (p26), reference unstated | "report 5LC>3LA and 5LC>3LB separately. No automatic selection." Test: "17/20 passes A, 17/35 fails B. Disputed. At C=108 both ratios pass." | Both pass → PASS; both fail → FAIL; disagree → DISPUTED | M05 | `tm::test_m05_both_denominators_reported` | — | Matches the spec test vector | VERIFIED (DEF-05 rejected) |
| UP | P | "a triangle, which slopes upwards" (p20, p27) | "Raw price per bar"; D5 "Trial eps_slope=h/(t5-t1)" | mid-slope > eps | M06 | `tm::test_m06_m07_slopes` | Level midline fails | Mirror non-invariance is expected (direction-defined) | VERIFIED |
| DOWN | P | "slopes downwards" | same | mid-slope < −eps | M07 | same | same | — | VERIFIED |

**Gate totals:**

| Status | Count | Gates |
|---|---|---|
| VERIFIED | 32 | all others |
| PARTIALLY VERIFIED | 7 | CLEAR4, EXPAND1, EXPAND3, EXPAND5, ROLE12, TRI, ELON |
| INCORRECT | 0 | — |
| NOT IMPLEMENTED | 0 | — |

All 39 were checked against source wording, spec, rulebook, code, template usage, tests and boundaries. **No mandatory structural rule was found implemented as a soft preference**, and **no guideline was found implemented as a rejection gate**. Guidelines that correctly stay ungated:
- momentum
- alternation
- "C normally ≥ A"
- "C shouldn't go beyond A" in a flat
- "normally not in fifth of 3"
- wedge shape
- Fibonacci "at least" language

---

## 2. Twenty-eight templates (+ 7 Modern reference-only bases)

"Permitted roles" means where the **pattern itself** may sit as a child of a larger pattern, according to the source "In which wave" text. "Enforced" means what the code actually gates when the role is known. Fibonacci and channel rows come from `fibonacci.projections_for` and `channeling.build_channels`.

| ID | Sequence | Children | Permitted roles (source) | Enforced role gate | Structural gates | Fibonacci evidence | Channel evidence | Exceptions | Invalidation watchers | Alternatives | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| C01 | 1-2-3-4-5 | I R I R I | 1, 3, 5, A, C (p11) | none (role-free) | ORIGIN2 NS3 CLEAR4 BEYOND5 | F01–F05c | K1–K4 | 1/A overlap "sometimes" (p10): **unreachable** (DEF-04) | ORIGIN2 (k≤2), CLEAR4 | Disputed list (top level only) | PARTIALLY VERIFIED |
| C02 | 1-2-3-4-5 | I R I R I (1 expanded) | 1, 3, 5, A, C (p12) | none | + EXPAND1 | F01–F05c | K1–K4 | **None permitted** (p12). Code attaches one (DEF-03). | as C01 | — | PARTIALLY VERIFIED |
| C03 | same | (3 expanded) | same | none | + EXPAND3 | same | same | same (DEF-03) | same | — | PARTIALLY VERIFIED |
| C04 | same | (5 expanded) | same | none | + EXPAND5 | + F05d/F05e | same | same (DEF-03) | same | — | PARTIALLY VERIFIED |
| C05 | 1-2-3-4-5 | R R R R R | **5, C, sometimes 1** (p13) | **none** | OVER14 HOLD2 NS3 LONG1 SHORT5 CONVERGE | F01–F05c (DIAGONAL family) | K8 | — | length caps + HOLD2 | — | **INCORRECT** (DEF-01) |
| C06 | 1-2-3-4-5 | I R I R I | 1, A (p14); 5/C observed but "EWP does not allow" | ROLE12 | OVER14 HOLD2 NS3 LONG1 SHORT5 ROLE12 | as C05 | K8 | Terminal 5/C variant should be disputed (DEF-22) | caps + HOLD2 | — | PARTIALLY VERIFIED |
| C07 | 1-2-3-4-5 | I R I R I | **only 5, C** (p15) | ROLE5C | ORIGIN2 NS3 CLEAR4 NOTBEYOND5 ROLE5C | F01–F05c | K1–K4 | Near miss (DEF-24) | ORIGIN2, CLEAR4; **no NOTBEYOND5 watcher** (DEF-09) | — | PARTIALLY VERIFIED |
| C08 | A-B-C | I R I | A, X, 2, B, (triangle legs), sometimes 4 (p16) | none | BMAX CBEYOND | FB FC | K1 | — | BMAX cap, CNOTBEYOND | Running-flat territory info | VERIFIED |
| C09 | W-X-Y | ZZ X ZZ | as C08 | none | LINK | FX (WXY) | (K7 not wired) | — | — | Flat Y falls back to C16 | VERIFIED |
| C10 | W-X1-Y-X2-Z | ZZ X ZZ X ZZ | as C08 | none | LINK | none (FX missing for X1/X2, DEF-07) | — | — | — | — | VERIFIED (gate) |
| C11 | A-B-C | R R I | B, 4, 2 (p18) | none | BMIN | FB FBf FC | K1 | — | CBEFORE watcher per family | — | VERIFIED |
| C12 | A-B-C | R R I | 2, 4, B, X (p18) | none | BORIGIN | FB FBx FC | K1 | — | — | — | VERIFIED |
| C13 | A-B-C-D-E | R R R R R | **only B, X, 4** (p20); figure "B, X or E"; terminal in combination (p21) | TRI | TRI OVER14 HOLD2 NS3 LONG1 SHORT5 ELEC | FCt FD FE | K5 K6 K8 | Terminal Y/Z should be disputed (DEF-21) | caps + HOLD2 | Conditional when role unknown | PARTIALLY VERIFIED |
| C14 | A-B-C-D-E | R R R R R | as C13 | TRI | TRI OVER14 HOLD2 NS3 SHORT1 LONG5 | — | K5 K6 K8 | Drawing dispute | HOLD2 | `DISPUTED_DRAWING_MATCH` | VERIFIED |
| C15 | A-B-C-D-E | R R R R R | as C13 | TRI | TRI OVER14 HOLD2 NS3 BORIGIN | — | K5 K6 K8 | Base CONTRACTING/EXPANDING/UNPROVEN | HOLD2 | Base unproven → conditional | VERIFIED |
| C16 | W-X-Y | R X R | B, X, 4; less A; rare 2 (p21) | none | LINK | FX | — | **Terminal-triangle Y rejected** | — | — | **INCORRECT** (DEF-21) |
| C17 | W-X1-Y-X2-Z | R X R X R | same | none | LINK | none (DEF-07) | — | Terminal-triangle Z rejected | — | — | **INCORRECT** (DEF-21) |
| C18 | W-X-Y | FL X FL | as C16 | none | LINK | FX | — | — | — | — | VERIFIED |
| C19 | W-X1-Y-X2-Z | FL X FL X FL | as C16 | none | LINK | none | — | — | — | — | VERIFIED |
| C20 | A-B-C | R R3 I5 | "mostly 2 or B" (p23) | none | ELON CMAX C60A SHORTC | FB FC | K1 | SHORTC always disputed; ELON alternative missing (DEF-23) | CMAX, CBEFORE | Disputed | PARTIALLY VERIFIED |
| C21 | X | R | X slot only | BRIDGE | BRIDGE | FX | — | — | — | — | VERIFIED |
| M01 | 1-2-3-4-5 | I R I R I | "mostly 1, A or C, **never 3**" (p24) | NOT3 | ORIGIN2 NS3 CLEAR4 BEYOND5 DEEP4 NOT3 | F01–F05c | K1–K4 | **No overlap exception** (p24). Code attaches one (DEF-03). | ORIGIN2, CLEAR4, DEEP4 cap | — | PARTIALLY VERIFIED |
| M02 | A-B-C | I R I | as zigzag | none | BDEEP CBEYOND | FB FC | K1 | — | — | — | VERIFIED |
| M03 | A-B-C | I R I | "C of 2; C or E of 4; C of B or X" (p25) | none | BMAX CSHORTA CNOTBEYOND | FB FC | K1 | — | BMAX, CNOTBEYOND | — | VERIFIED |
| M04 | A-B-C | R R I | as flat | none | BMIN CBEFORE CSHORTB | FB FBf FC | K1 | — | CBEFORE | — | VERIFIED |
| M05 | A-B-C | R R3 I5 | as running flat | none | ELON CMAX CBEFORE MOD60 | FB FC | K1 | MOD60 disputed on disagreement; ELON alternative missing | CMAX, CBEFORE | Disputed | PARTIALLY VERIFIED |
| M06 | A-B-C-D-E | R R R R R | B, X, 4 | TRI | C13 set + UP | FCt FD FE | K5 K6 K8 | as C13 | as C13 | — | VERIFIED |
| M07 | same | same | same | TRI | C13 set + DOWN | same | same | as C13 | as C13 | — | VERIFIED |

**Template totals:**

| Status | Count | Templates |
|---|---|---|
| VERIFIED | 15 | all others |
| PARTIALLY VERIFIED | 10 | C01–C04, C06, C07, C13, C20, M01, M05 |
| INCORRECT | 3 | C05, C16, C17 |

### 2.1 Seven Modern reference-only witness bases

| Base | Copies | Gates | Enforced role | Source placement | Finding |
|---|---|---|---|---|---|
| MB_IMPULSE | C01 semantics | ORIGIN2 NS3 CLEAR4 BEYOND5 | none | 1, 3, 5, A, C | OK as witness. Not discoverable at top level: SC-05. |
| MB_ZIGZAG | C08 | BMAX CBEYOND | none | as C08 | OK |
| MB_FLAT | C11 | BMIN | none | as C11 | OK |
| MB_RUNNING_FLAT | p22 structure | ELON CMAX | none | 2, B | OK (no C60A, because the Modern 60% is MOD60 on M05 only, per spec B1) |
| MB_CONTRACTING_TRIANGLE | C13 | TRI … ELEC | TRI | B, X, 4 | Same Y/Z issue as C13 (DEF-21) |
| MB_DIAGONAL_1 | C05 | OVER14 HOLD2 NS3 LONG1 SHORT5 CONVERGE | **none** | 5, C, sometimes 1. Modern p23 adds wave 1 explicitly. | **In global `WITNESS["I"]` without a role mask → witnesses role 3 and triangles (DEF-01).** |
| MB_DIAGONAL_2 | C06 | … ROLE12 | ROLE12 | 1, A | OK. ROLE12 blocks 3/5/C. Duplicate listing in `witness_by_role["1"]` is cosmetic only. |

### 2.2 Child-witness registration mechanisms

| Mechanism | Location | Finding |
|---|---|---|
| `classic.WITNESS` | `pat/classic.py` | I = (C01, C05, C06, C07); R3 = (C08, C11, C12, C20); R5 = (C13, C14, C15); ZZ = C08; FL = C11. **C05 has no placement gate.** C06 → ROLE12, C07 → ROLE5C, C01 → CLEAR4 role-strict in 3. |
| `modern.WITNESS` | `pat/modern.py:88` | I = (MB_IMPULSE, M01, MB_DIAGONAL_1, MB_DIAGONAL_2); R3 = (MB_ZIGZAG, MB_FLAT, MB_RUNNING_FLAT, M02–M05); R5 = (MB_CONTRACTING_TRIANGLE, M06, M07). **MB_DIAGONAL_1 has no placement gate.** |
| `witness_by_role` | `ew/counting.py::profile_specs` (Modern {"1": diagonals}) | Redundant, because the diagonals are already global |
| `leaf._eligible` | `pat/leaf.py` | Rejected → ineligible, even when a disputed alternative exists. This is the mechanism behind DEF-04. |
| `leaf.child_evidence` | `pat/leaf.py` | I+R both fit → UNCERTAIN (matches spec B17). Known kind ≠ required → FAIL. A triangle child mis-witnessed as I-only (role Y/Z) → FAIL (DEF-21). |

---

## 3. Twenty-two measurements

Full rows are in `SOURCE_CONFORMANCE_MATRIX.md` §F. Summary:

| Check | Result |
|---|---|
| Source anchors and directions | All 22 rows match spec D9–D12 anchors. FA/FAz use the equivalent tokens `IMPULSE_END` / `−impulse`, which equal O = P0, d = s of the new structure. |
| Printed ratios | Kept verbatim (0.23 and 0.236; 1.61 and 1.618; 2.61 and 2.618 kept apart; family dedupe). |
| Tolerance | tau = max(2h, 0.02L, 0·ATR) (E). Verified at an extreme tick. |
| Conditions | F05d/F05e only under EXTENDED_5 (C04). F02 >0.76 flag only. FEX and F00 not reusable. |
| Runtime generation | 18 generated. **FA, FAz never generated** (DEF-06). FX missing for WXYXZ (DEF-07). FDZ local projections absent. |
| Classification | All evidence, never eligibility. "A strong Fibonacci cannot rescue a failure" (`tc::test_c08_strong_fibonacci_cannot_rescue_failure`). |

**Status counts:** VERIFIED 18, PARTIALLY VERIFIED 2 (FX, FDZ), NOT IMPLEMENTED 2 (FA, FAz).

## 4. Channels K0–K8

| ID | Drawing anchors (visually confirmed) | Code anchors | Trend direction | Overshoot / throw-over | Status |
|---|---|---|---|---|---|
| K0 | Nested ABC channels (p27) | none | — | — | NOT IMPLEMENTED |
| K1 | 0–2 base, ∥ through "1 or A", target "3 or C" (p28) | (0,2)∥1 → pivot 3 | Follows the leg sign | "base line should not be broken" → evidence; spec: "not a universal count veto" | VERIFIED |
| K2 | 1–3 line, ∥ through 2, "Minimum target for wave 4" (p29) | (1,3)∥2 → 4 | ✓ | "slightly broken" is evidence only | VERIFIED |
| K3 | 2–4, ∥ through 3 (p29) | (2,4)∥3 → 5 | ✓ | Throw-over with extension is evidence only | VERIFIED |
| K4 | 2–4, ∥ through 1, cuts through 3 (p30) | (2,4)∥1 → 5 | ✓ | — | VERIFIED |
| K5 | origin of A (0) – end of B (p30) | (0,2) → D | ✓ | — | VERIFIED |
| K6 | A – C (p30) | (1,3) → E | ✓ | "overshoots … fast and temporarily": break_events re-entry exists (library) | VERIFIED |
| K7 | Origin/B/X/B upper; A/C/A/C lower (p31) | E convention origin–B ∥ A; **never called** | — | — | NOT IMPLEMENTED |
| K8 | 1–3 and 2–4 converging (diag 1); wedge (diag 2, triangles) | lines 1-3 / 2-4; CONVERGE gate | — | — | VERIFIED |

A mathematically correct line with incorrect anchors was **not found**: all six implemented constructions use the drawn anchors.

**Status counts:** VERIFIED 7, NOT IMPLEMENTED 2.

---

## 5. Exceptions and their scope

| Exception | Source wording (page) | Allowed | Forbidden | Applies to | Expected representation | Current implementation | Verdict |
|---|---|---|---|---|---|---|---|
| E1: 4/1 overlap in ordinary impulse | "except in diagonal triangles and **sometimes in wave 1 or A waves**, but never in a third wave. In most cases there should not be an overlap between wave 1 and A." (p10); failure p15 same | An ordinary impulse (C01) **when the impulse itself is wave 1 or A of the parent**; failure (C07) is formally included in the spec, but ROLE5C excludes 1/A anyway | Any impulse in role 3 (p10, p36); extensions (p12 "cannot overlap"); M01 (p24 "without penetrating"); C05/C06 are not exceptions because overlap is their definition | The **child** pattern (the impulse occupying parent slot 1 or A) | Strict FAIL **plus** an unranked disputed alternative (spec B2: "preserve the strict failure and an unranked disputed interpretation"). At unknown role: conditional (spec B17). Never an automatic acceptance. | Alternative attached for role 1/A in **all** CLEAR4 templates (C02–C04 and M01 included: DEF-03). Child proof discards it (rejected → ineligible). Top level has role None → plain FAIL (DEF-04). | **Not conformant.** Can the distinction be represented without accepting a prohibited structure? Yes: the existing `disputed_alternatives` and `Certainty.DISPUTED` model suffices if the alternative is scoped to C01 (± C07) and child proof maps a sole-disputed child to DISPUTED/UNCERTAIN instead of PENDING. |
| E2: Diagonal type 1 in wave 1 | "occur in waves 5, C and **sometimes in wave 1**" (p13); Modern p23 "wave 1 **may also** contain a diagonal1" (implies Classic does not by default) | 5, C (definite); 1 ("sometimes"; Classic/Modern conflict) | 3 (p10, p36, spec B17); 2, 4, B, X, E (p36 "only waves 1,3,5,A and C can be impulsive"); A not listed | Child | Classic: 5/C allowed; 1 as disputed alternative (pending decision U-1). Modern: 1 allowed (p23). 3 forbidden. A: decision U-2. | No mask at all | **INCORRECT** (DEF-01) |
| E3: Diagonal type 2 in 5/C | "Experience shows it can also occur in a wave 5 or C, though the Elliott Wave Principle does not allow this" (p13) | 1, A | 5, C (by EWP) | Child | FAIL + disputed "observed terminal variant" (spec B5, B8) | Plain FAIL | PARTIALLY VERIFIED (DEF-22) |
| E4: Failure placement | "can only occur in a fifth wave or a C wave, but normally not in the fifth wave of wave 3" (p15); figure "1, 5, A? or C" | 5, C | others ("only") | Child | ROLE5C hard; figure conflict recorded | ROLE5C hard | VERIFIED (figure conflict UNRESOLVED SC-07) |
| E5: Failure near miss | "Fifth waves which travel only slightly beyond the top of wave 3 can also be classified as a kind of failure" (p14) | Observation | Not a pass of NOTBEYOND5 | Parent | Track separately (spec C07) | Not tracked | NOT IMPLEMENTED (DEF-24) |
| E6: Triangle placement in a combination | "only in waves B, X and 4" (p20) vs "A triangle in a Combination should normally occur at the end" (p21), with figure Y = triangle | B, X, 4; terminal Y/Z as disputed | 2, A | Child | Y/Z → FAIL + disputed alternative (spec B3) | Plain FAIL; also mis-witnessed as "I" | **INCORRECT** (DEF-21) |
| E7: Wave 2 >76% | "highly suspicious, although it doesn't break any rules yet" (p32) | — | — | Evidence | Flag only | `warning_over_76pct` | VERIFIED |
| E8: Wave 4 14% in strong trends | "In very strong markets wave 4 should only retrace 14%" (p33) | — | — | Evidence | Separate ratio | F04 0.14 | VERIFIED |
| E9: Zigzag "only the first part" | "the zigzag can only be the first part of a corrective structure" (p16) vs double/triple zigzag (p16) | — | — | — | Do not ban Y/Z (spec B9) | Not banned | VERIFIED (SC-12 recorded) |
| E10: Running flat C territory | "very short and normally will not reach the price territory of A" (p22) | — | — | — | Q, disputed | SHORTC DISPUTED | VERIFIED |
