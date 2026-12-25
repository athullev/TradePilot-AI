# Remediation Design: source ambiguity decisions, fix plan and regression tests

| Item | Value |
|---|---|
| Status | **PROPOSED, awaiting explicit approval.** The filename is the one requested; no item below is approved until you confirm it. |
| Date | 2026-12-25 |
| Branch / HEAD | `feature/elliott-wave-intelligence` @ `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` |
| Inputs | `PDF_PAGE_ANALYSIS.md`, `SOURCE_CONFORMANCE_MATRIX.md`, `FINAL_RULE_VERIFICATION.md`, `FINAL_AUDIT_FINDINGS.md`; `Elliot Wave Theory.pdf`; `TradePilot_Elliott_Wave_Specification.pdf`; source matrix; `rulebook_1.0.0-proposed.json` |
| Current-behaviour evidence | Scratch probe `…\scratchpad\design_probe.py` run against the unmodified code. Every "current result" below comes from that run. |

Paths: `ew/` = `backend/services/elliott_wave/` and `pat/` = `ew/patterns/`. Page numbers are physical PDF pages.

---

## 0. Key technical finding behind the decisions

At the engine's inspection depth (depth 1, the spec B17 minimum), **diagonal type 1 and a contracting triangle are geometrically identical.**

- Both are converging, overlapping five-leg structures.
- Both have internal 3-3-3-3-3 (diagonal 1: p13; triangle: p20).
- The probe shows the C05 synthetic path (100,120,106,123,110,121) passes the triangle gates, and the C13 path (100,120,104,116,107,113) passes the diagonal gates.

The **only** source discriminator is **wave position**:
- p12: "Don't confuse them with corrective triangles."
- p13: diagonal type 1 occurs in "waves 5, C and sometimes in wave 1".
- p20: triangles occur "only in waves B, X and 4".
- Matrix C05: "compare … triangle by role".

Two consequences:
1. **Placement is the structural rule that separates the two patterns.** Without it, every triangle is also an "impulse" and every diagonal is also a "correction". This is the root cause of DEF-01, DEF-21 and DEF-25.
2. **Diagonal type 1 and type 2 also cannot be told apart at depth 1.** Their difference is whether waves 1, 3 and 5 are threes (type 1) or fives (type 2), which lies beyond depth 1. C06 gates are a subset of C05 gates (C05 adds CONVERGE, C06 adds ROLE12). So in roles 1 and A, any path that passes C05 also passes C06 and is witnessed as "I" regardless of the type-1 decision.

   Decisions A and B below therefore change **which template is credited and what is reported**, not whether a wave-1/A child is witnessed. This is stated so that no-one over-estimates their runtime effect.

---

## PHASE 1: Resolution of the 11 open questions

Each entry gives: (1) exact source wording, (2) page and figure, (3) technical meaning, (4) spec and rulebook, (5) current behaviour, (6) recommendation, (7) certainty.

### U-1 (Focus A): diagonal type 1 in wave 1

1. **Source:**
   - p13: "Diagonal triangles type 1 occur in waves 5, C **and sometimes in wave 1**."
   - p12: "Diagonals are sort of impulsive patterns, which **normally occur in terminal waves like a fifth or a C wave**."
   - p23 (Modern): "**wave 1 may also contain a diagonal1, diagonal2 and impulse 2 pattern, in addition to the other trend patterns that a classic interpretation accepts.**"
2. **Page and figure:** p12–13, FIG-T12, labelled "5 or C" (preceded by "4 or B"). There is no figure of a type-1 diagonal in wave 1. p23 text and FIG-T23 cover the Modern addition.
3. **Meaning:**
   - "Sometimes" is a **frequency word, not a condition**. The source gives no structural test that tells when wave 1 may be a type-1 diagonal: no extra ratio, no channel condition, no context.
   - p23 explicitly says Modern adds diagonal 1 in wave 1 "in addition to … a classic interpretation". That implies the **Classic** interpretation does **not** routinely accept it. The two sentences pull in different directions (SC-15).
4. **Spec and rulebook:**
   - Spec B8 and the rulebook C05 context: "Terminal 5 or C, **occasionally 1**."
   - Spec B1 Modern: "Explicitly include diagonal 1 and 2 as wave-1 child options per p23."
   - Spec B2: "If a known conflict is the sole obstacle, preserve the strict failure and an unranked disputed interpretation."
   - The rulebook has **no placement gate** for C05.
5. **Current behaviour:**
   - C05 / MB_DIAGONAL_1 are accepted as an "I" witness in **every** role, including 3, 2, 4, B, X, Y and Z (probe).
   - Wave 1 is also witnessed by C06 / MB_DIAGONAL_2 (ROLE12 PASS).
6. **Recommendation:**
   - **Classic:** treat a type-1 diagonal in wave 1 as a **conditional alternative that stays DISPUTED**: strict FAIL plus disputed alternative `DISPUTED_DIAG1_WAVE1`.
   - **Modern:** **permitted** (p23 "may also contain" plus spec B1).
   - Never an unconditional acceptance in Classic. No invented structural condition.
   - Practical effect: the wave-1 child remains witnessed by C06 at depth 1, so the change affects attribution and reporting. It does **not** cause a loss of valid wave-1 children.
7. **Certainty:**
   - Modern: **CERTAIN**.
   - Classic: **CONDITIONAL**. The source itself conflicts (p13 vs p23), so the disputed status is the faithful representation until you choose otherwise.

### U-2 (Focus B): diagonal type 1 in wave A

1. **Source:**
   - p13 placement: "waves 5, C and sometimes in wave 1." **Wave A is not mentioned.**
   - FIG-T12: "5 or C".
   - p36: "In wave 3 there is never an overlap between wave 4 and 1, **as occurs in fifth waves (and first or A waves)**".
   - p10: "Wave 4 cannot overlap wave 1, except in diagonal triangles and **sometimes in wave 1 or A waves**".
2. **Pages:** p12–13, p10, p36. No figure shows a type-1 diagonal in A.
3. **Meaning:**
   - p36 and p10 say **overlap** can occur in A waves. They do not say which pattern produces it. The candidates are a type-2 diagonal ("occur in waves 1 and A", p14) or the ordinary-impulse exception (p10).
   - The fact that wave A may be impulsive (p36 "only waves 1,3,5, A and C can be impulsive") is **not** permission for a type-1 diagonal specifically.
   - **The source does not establish this position.**
4. **Spec and rulebook:** no statement on type-1 diagonals in A. The rulebook C05 context is "Terminal 5 or C, occasionally 1".
5. **Current behaviour:** accepted (no placement gate).
6. **Recommendation:**
   - **Classic and Modern: not permitted for C05 / MB_DIAGONAL_1.** Strict FAIL, **no** disputed alternative: there is no source conflict to preserve, only silence.
   - Record the uncertainty as an **observation**: a non-scoring finding `OBS_DIAG1_ROLE_A_UNLISTED` (Decision NOT_APPLICABLE) saying "converging geometry fits; source lists no type-1 placement in A; type-2 reading evaluated separately".
   - At depth 1 the child is still witnessed as "I" through C06 / MB_DIAGONAL_2 (ROLE12 includes A). An A wave with this shape is therefore **not lost**; it is credited to the placement the source does state.
7. **Certainty:** **CERTAIN** that the source does not establish it. The representation (FAIL plus observation) is a design choice, labelled E.

### U-3 (Focus C): diagonal type 2 in wave 5 and C

1. **Source:**
   - p13: "This pattern normally occurs in the first or A wave … **Experience shows it can also occur in a wave 5 or C, though the Elliott Wave Principle does not allow this.**"
   - p14: "Diagonal triangles type 2 occur in waves 1 and A."
2. **Pages:** p13–14, FIG-T13, labelled "1 or A" (preceded by "5 or C").
3. **Meaning:** two distinct statements.
   - **(a) The Elliott Wave Principle rejects 5/C.** That is the rule.
   - **(b) The author reports empirical observations** of it. That is an observation, not a rule.
4. **Spec and rulebook:**
   - Spec B5 ROLE12: "**Observed terminal variant disputed.**"
   - Spec B8 C06: "Keep terminal observation disputed."
   - The rulebook mirrors this in its notes; ROLE12 itself is role ∈ {1, A}.
5. **Current behaviour:** ROLE12 returns a plain FAIL for 5/C with `alternative=None`, giving outcome `REJECTED` (probe).
6. **Recommendation:**
   - ROLE12 for role 5/C → **FAIL plus alternative `DISPUTED_OBSERVED_TERMINAL_VARIANT`**. The template outcome becomes `REJECTED_DISPUTED_ALTERNATIVE`: unranked, never PRIMARY, and never counted as a valid count.
   - Every other role (3, 2, 4, B, X …) → plain FAIL.
   - **A disputed alternative is not a valid confirmed count.** Its certainty is DISPUTED, and `counting.run_scale` already routes it to the `disputed` list with `unranked=True`.
7. **Certainty:** **CERTAIN** (source plus explicit spec instruction).

### U-4 (Focus D): triangle as the final Y (or Z) leg of a combination

1. **Source:**
   - p21: "All types of corrective patterns can combine … **A triangle in a Combination should normally occur at the end.**"
   - p21 internal example: "5-3-5(Zigzag)-5-3-5(X)-3-3-5(Flat)-3-3-3-3-3(Triangle)".
   - p20: "**Triangles occur only in waves B, X and 4. Never in wave 2 or A.**"
2. **Pages and figures:**
   - p21, FIG-T21: Zigzag (W) – Flat (X) – **Triangle (Y)**, verified visually.
   - p19–20: FIG-T19 and FIG-T20, labelled "B, X or E".
3. **Meaning:**
   - The literal placement list (p20) does not include Y or Z, yet the source's own combination example (p21) puts a triangle at Y.
   - This is a **source conflict**. It is not a permission that overrides p20.
4. **Spec and rulebook:**
   - Spec B3: "**A terminal Y/Z triangle may be shown as the p21 interpretation while strict direct placement remains disputed.**"
   - Spec B5 TRI: "Compound terminal placement conflicts with literal list."
   - Matrix C13: "Interior role at the end of a combination needs separate review."
   - Matrix C16: "Diagram needs the triangle-role policy."
5. **Current behaviour:**
   - TRI returns a plain FAIL for Y/Z.
   - The triangle path is also witnessed as "I" via C05.
   - As a result, `child_evidence("R", triangle, role="Y")` returns **FAIL** with the reason "Known ('I',) where R is required" (probe). The p21 example cannot be represented, and the stated reason is wrong.
6. **Recommendation:**
   - **(i)** Apply the diagonal placement mask (U-1, U-2, DEF-01). This removes the false "I" kind, so a triangle in Y is no longer treated as an impulse.
   - **(ii)** TRI for role **Y or Z only** → FAIL plus alternative `DISPUTED_TERMINAL_COMBINATION_TRIANGLE`. Roles W, 2 and A → plain FAIL.
   - **(iii)** Child proof treats a child whose required kind is supported **only** by a disputed witness as `UNCERTAIN`, carrying the disputed tags (see the DEF-04 design). The parent then gets a DISPUTED finding, and the combination is surfaced **unranked** as the p21 interpretation.
   - The required-kind filter keeps this correct for the other Y/Z parents. C09 and C10 need ZZ in Y/Z, and C18 and C19 need FL, so a triangle still fails there, as it should.
7. **Certainty:** **CERTAIN** (source figure plus explicit spec instruction).

### U-5: Modern profile scope (SC-05)

1. **Source:**
   - p9: Modern "defined more patterns".
   - p23: "in addition to the other trend patterns that a classic interpretation accepts."
2. **Pages:** p9, p23. No figure.
3. **Meaning:** the source treats Modern as a superset of Classic.
4. **Spec and rulebook:**
   - Spec B1: "Register M01-M07 as named discoveries … Reference-only bases cannot be promoted to additional top-level Modern discoveries by default."
   - Spec G6: "Confirm the strict profile scope."
   - The rulebook follows B1.
5. **Current behaviour:** follows spec B1. MB_* bases have `top_level=False`.
6. **Recommendation:** **keep the spec B1 behaviour** (no change). The spec is the governing engineering document, and it deliberately records this as an explicit, reviewable choice. Any promotion of bases would be a new profile version that you approve.
7. **Certainty:** **CONDITIONAL.** It needs your decision; the recommendation is the status quo.

### U-6: triangle figure "B, X or E" (SC-06)

1. **Source:**
   - Figures p19 and p20: "B, X or E".
   - Text p20: "only in waves B, X and 4".
2. **Pages:** p19–20.
3. **Meaning:** a figure-vs-text conflict. "E" would mean a triangle as the E leg of a triangle (a nested triangle), and the text does not support it.
4. **Spec:** A3 records the conflict, and the matrix ambiguity notes it.
5. **Current behaviour:** follows the text (role E → FAIL).
6. **Recommendation:** **keep the text.** Do not add an alternative for E: the spec instructs a disputed alternative only for terminal Y/Z (B3). Record the figure as a non-binding observation in the documentation only.
7. **Certainty:** **CERTAIN** (spec gives no E alternative, so none is invented).

### U-7: failure figure "1, 5, A? or C" (SC-07)

1. **Source:**
   - Figure p14: "1, 5, A? or C".
   - Text p15: "A failure can **only** occur in a fifth wave or a C wave, but normally not in the fifth wave of wave 3."
2. **Pages:** p14–15.
3. **Meaning:** "only" is mandatory wording. The question mark on "A?" shows the author's own uncertainty in the figure.
4. **Spec:** A3 notes "truncation figure 1 and A vs rule only 5/C". Spec B9 C07: "Only 5 or C."
5. **Current behaviour:** ROLE5C is hard.
6. **Recommendation:** **keep it** (no change). "Normally not in the fifth of wave 3" stays ungated, which is correct.
7. **Certainty:** **CERTAIN.**

### U-8: M05 60% reference leg

1. **Source:** p26: modern running flat "must retrace more than 60%". The reference leg is not stated. Classic p22 says "more than 60% of wave A".
2. **Page:** p26 (FIG-T26).
3. **Meaning:** the denominator is ambiguous (A or B).
4. **Spec:** B6 MOD60: "report 5LC>3LA and 5LC>3LB separately. No automatic selection." Spec B15 test: "17/20 passes A, 17/35 fails B. Disputed. At C=108 both ratios pass."
5. **Current behaviour:** both agree → PASS or FAIL; they disagree → DISPUTED. This matches the spec vector.
6. **Recommendation:** **keep it** (DEF-05 rejected).
7. **Certainty:** **CERTAIN.**

### U-9: representation of the Wave 1/A overlap exception

1. **Source:**
   - p10: "Wave 4 cannot overlap wave 1, except in diagonal triangles and **sometimes in wave 1 or A waves, but never in a third wave. In most cases there should not be an overlap between wave 1 and A.**"
   - p15: the failure section has the same wording.
   - p12, extension: "**Wave 4 cannot overlap wave 1.**"
   - p24, M01: "**without penetrating the region of wave 1**".
   - p36: "In wave 3 there is never an overlap".
2. **Pages:** p10, p12, p15, p24, p36. FIG-T10 shows no overlap.
3. **Meaning:**
   - The exception belongs to the **ordinary impulse** (and the failure) **when that impulse is itself wave 1 or A of its parent**.
   - "Sometimes" plus "in most cases there should not be" means the exception is rare and has no test.
   - It is explicitly absent from extensions and M01, and forbidden in a third.
4. **Spec and rulebook:**
   - CLEAR4: "For an ordinary impulse or failure in role 1/A with penetration, record possible exception as disputed. **No exception within a third, in extensions or M01.**"
   - B1: "Preserve the p10 exceptions as separate unresolved branches."
   - B17: "A standalone high-level count with an unknown compulsory role stays conditional."
5. **Current behaviour:**
   - The alternative is attached in C01, C02, C03, C04, C07, M01 and MB_IMPULSE whenever the role is 1 or A (probe).
   - At child level it is discarded: `leaf._eligible` treats a rejection as ineligible, so the overlapping child is PENDING.
   - At top level the role is None, giving a plain FAIL.
6. **Recommendation:**
   - **Scope:** C01, MB_IMPULSE (the Modern copy of the C01 semantics) and C07 only. Never C02–C04 or M01. Never in role 3, 5 or C.
   - **Child level:** strict FAIL plus the existing `DISPUTED_ROLE_1A_EXCEPTION`. A child witnessed only through this alternative becomes `UNCERTAIN` with disputed tags, and the parent becomes DISPUTED and unranked.
   - **Top level (role None):** attach `CONDITIONAL_ROLE_1A_EXCEPTION`. The candidate goes to the existing unranked `disputed` list as `REJECTED_DISPUTED_ALTERNATIVE`. It is never PRIMARY and never scored.
   - Never an automatic acceptance.
7. **Certainty:**
   - Scope: **CERTAIN** (rulebook text).
   - Child-level reachability: **CERTAIN** (spec B1, B2).
   - Top-level conditional branch: **CONDITIONAL**. It is spec-required (B17), but it adds noise: every overlapping top-level five gains an unranked disputed C01 record. You may choose to defer this sub-item.

### U-10: Fibonacci "at least" wording

1. **Source:**
   - p32: wave 2 "retraces **at least** 38.2% but mostly 61.8% or more … more than 76% is highly suspicious, **although it doesn't break any rules yet**"; wave 3 "**at least** equal to wave 1, except for a Triangle".
   - p33: wave 4 "retraces **at least** 23%"; C "**at least** 61.8% of wave A … If it is shorter, it normally is a failure".
   - p34: X "**minimally** retraces 38.2%".
2. **Pages:** p31–34, under the "Fibonacci … targets" chapter.
3. **Meaning:** these are projection tendencies. Section p32 explicitly says even an extreme value "doesn't break any rules". The structural minima live in the rule sections (p10, p16, p17), not here.
4. **Spec and rulebook:**
   - F00–FX are classed TR, G and Q.
   - Spec D9–D12 treat them as evidence.
   - D6: Fibonacci weight 20 is evidence only.
5. **Current behaviour:** evidence only. `tc::test_c08_strong_fibonacci_cannot_rescue_failure` and no gate.
6. **Recommendation:** **keep them as evidence** (no change). Turning them into gates would convert guidelines into rejection conditions, which the task forbids.
7. **Certainty:** **CERTAIN.**

### U-11: flat "Wave C shouldn't go beyond the end of A" (SC-11)

1. **Source:** p17: "Wave C shouldn't go beyond the end of A. Normally wave C is at least equal to A."
2. **Page:** p17, FIG-T17.
3. **Meaning:** "shouldn't" sits beside "normally", which makes it soft wording. If it were a hard rule, the expanded flat (p18, "C wave normally is much longer then A") would be self-contradictory.
4. **Spec and rulebook:** C11 tests contain BMIN only. "Shouldn't" is not encoded.
5. **Current behaviour:** ungated.
6. **Recommendation:** **keep it ungated** (no change). It may be reported as an observation in a future evidence item, but never as a rejection.
7. **Certainty:** **CERTAIN** that it must not be a gate. Exposing it as evidence is optional.

### Decision summary

| # | Decision | Certainty | Code change? |
|---|---|---|---|
| U-1 | Classic: diag-1 in wave 1 = strict FAIL + disputed. Modern: permitted. | Classic CONDITIONAL / Modern CERTAIN | Yes (DEF-01) |
| U-2 | Diag-1 in A: not permitted; observation only | CERTAIN | Yes (DEF-01) |
| U-3 | Diag-2 in 5/C: strict FAIL + disputed observed variant | CERTAIN | Yes (DEF-22) |
| U-4 | Triangle in Y/Z: strict FAIL + disputed; diagonal mask removes false "I" | CERTAIN | Yes (DEF-21, DEF-01) |
| U-5 | Modern scope: keep spec B1 | CONDITIONAL (yours) | No |
| U-6 | Triangle "E": keep text, no alternative | CERTAIN | No |
| U-7 | Failure "1, A?": keep "only 5 or C" | CERTAIN | No |
| U-8 | MOD60: keep dual report | CERTAIN | No |
| U-9 | 1/A exception: scope C01/MB_IMPULSE/C07; reachable as disputed child; conditional top-level branch | CERTAIN / top-level CONDITIONAL | Yes (DEF-03, DEF-04) |
| U-10 | Fibonacci "at least": evidence only | CERTAIN | No |
| U-11 | Flat C vs A: ungated | CERTAIN | No |

---

## PHASE 2: Remediation design

### 2.0 Shared mechanism: disputed witnesses in child proof

Used by DEF-04, DEF-21 and DEF-22. Designed once to avoid divergence.

| Item | Design |
|---|---|
| Module / functions | `pat/leaf.py::_eligible`, `witnessed_kinds`, `child_evidence`; `pat/geometry.py::ChildEvidence`; `pat/validator.py::evaluate` (child-proof block) |
| Witness outcome | Replace the boolean `_eligible` with `_witness_outcome(template, g, predicates) -> {ELIGIBLE, DISPUTED, INELIGIBLE}`. DISPUTED means `ev.rejected and ev.disputed_alternatives`, using the validator's existing rule that every hard failure must carry an alternative. The PENDING-exemption list keeps its current members and gains `DIAG1POS`. |
| Kinds | Add `witnessed_kinds_detailed(...) -> (kinds, disputed_kinds, disputed_tags, notes)`. Keep `witnessed_kinds` as a wrapper returning `(kinds, notes)` so callers and tests stay unchanged. |
| Child status | If the required kind is satisfied by `kinds` → current logic (VERIFIED or UNCERTAIN fork). Else if it is satisfied only by `disputed_kinds` → `ChildStatus.UNCERTAIN`, with `ChildEvidence.disputed = tags`. Else → current logic (FAIL or PENDING). **No new enum value**; the existing UNCERTAIN keeps the parent incomplete. |
| Record shape | `ChildEvidence` gains `disputed: Tuple[str, ...] = ()`, and `as_dict` adds `"disputed"`. This is additive, as spec C7 storage allows. |
| Parent | `validator.evaluate`: for each child with `disputed`, append `Finding(f"CHILD_{label}", "H", Decision.DISPUTED, {...}, "Child supported only by a disputed source interpretation: …")`. Certainty becomes DISPUTED, and `counting.run_scale` already sends DISPUTED records to the unranked `disputed` list (`counting.py:229`). |
| Invariant | A disputed witness can **never** produce VERIFIED, never raise a parent to VERIFIED_TO_DEPTH, and never enter `candidates`. |

### 2.1 Mandatory structural fixes

#### DEF-01 + DEF-25: placement mask for diagonal type 1 (SV-1)

| Field | Content |
|---|---|
| Source | p13 "occur in waves 5, C and sometimes in wave 1"; p12 "Don't confuse them with corrective triangles"; p10 "never in a third wave"; p36 "only waves 1,3,5, A and C can be impulsive" and "In wave 3 there is never an overlap"; p23 (Modern wave 1). Spec B17 role binding; matrix C05 "triangle by role". |
| Current | C05 and MB_DIAGONAL_1 witness "I" in every role. Probe: diagonal path in role 3 → VERIFIED "I" (both profiles). Triangle path in 4/B/X → {I, R, R5}, giving UNCERTAIN. In Y/Z → {I}, giving FAIL. In 2 → {I}. |
| Expected | Classic C05: 5/C PASS; 1 → FAIL + `DISPUTED_DIAG1_WAVE1`; A → FAIL + observation; every other known role → FAIL; None → PENDING (conditional). Modern MB_DIAGONAL_1: 1/5/C PASS; A and others FAIL; None → PENDING. |
| Modules | **Rulebook (new version, see below)**; `pat/predicates.py` (new `DIAG1POS`, `MDIAG1POS`; `GATE_CLASSES`); `pat/classic.py` C05 tests; `pat/modern.py` MB_DIAGONAL_1 tests; `pat/leaf.py` exemption list; `ew/counting.py::profile_specs` (remove the redundant `witness_by_role` diagonal duplication, optional) |
| Algorithm | `DIAG1POS(g)`: role None → PENDING. Role ∈ {5, C} → PASS. Role 1 → FAIL with alternative `DISPUTED_DIAG1_WAVE1`. Role A → FAIL, with reason "type-1 placement in A is not listed (p13)". Otherwise → FAIL, "diagonal type 1 cannot occupy a corrective or third-wave slot (p10, p13, p36)". `MDIAG1POS`: as DIAG1POS, but role 1 → PASS. Class H. |
| Rulebook | **This is a rule addition, so it requires a new immutable rulebook version** `rulebook_1.1.0-proposed.json` with regression fixtures (spec B1 "Changing a rule creates a new version"). 1.0.0 stays untouched. The manifest digest and version strings update in snapshots. *Fallback if you do not want a rulebook bump:* a code-level witness placement table in `leaf.py`, citing p13. Not recommended, because it hides a structural rule outside the rulebook. |
| Tests | T-1, T-3, T-7 and T-10 in Phase 3 |
| Risk | (a) Wave-1/A children: unchanged, because C06 / MB_DIAGONAL_2 still witness them. (b) Wave-3 children with an overlapping internal five become PENDING instead of VERIFIED. **That is the intended fix**; any downstream count that depended on it loses an invalid VERIFIED. (c) Top-level C05 discovery is unchanged (role None → PENDING, exempt). (d) The F-T01 C05/C06 child-swap fixture must still pass. (e) Ranking: fewer UNCERTAIN forks on triangles in 4/B/X raises their certainty to VERIFIED_TO_DEPTH. Golden snapshots will change and must be re-baselined deliberately. |
| Acceptance | Diagonal-shaped child in role 3 is never VERIFIED (both profiles). Triangle-shaped child in 4/B/X is VERIFIED with kinds ⊇ {R, R5} and no "I". C05 role 5/C is still PASS. All 193 existing Elliott tests pass, with any changed golden expectations listed and justified individually. |

#### DEF-21: terminal triangle in a combination (SV-2)

| Field | Content |
|---|---|
| Source | p21 text and FIG-T21 (triangle as Y); p20 list; spec B3, B5, B11, B12 |
| Current | `TRI` returns a plain FAIL for Y/Z. Combined with DEF-01, the child FAILs as "I". |
| Expected | TRI role Y/Z → FAIL + `DISPUTED_TERMINAL_COMBINATION_TRIANGLE`. Child (required R) → UNCERTAIN with disputed tags. C16/C17 parent → DISPUTED, unranked. W, 2, A and E remain plain FAIL. |
| Module | `pat/predicates.py::TRI` (currently `_role(("B","X","X1","X2","4"))`), replaced by a dedicated function; mechanism §2.0 |
| Algorithm | role None → PENDING. Role ∈ {B, X, X1, X2, 4} → PASS. Role ∈ {Y, Z} → FAIL + alternative. Otherwise → FAIL. |
| Rulebook | TRI semantics are unchanged (strict list). Only alternative metadata is added, which the spec already prescribes. This goes in the same 1.1.0 version as DEF-01, with a note. |
| Tests | T-4, T-10 |
| Risk | The M06, M07 and MB_CONTRACTING_TRIANGLE share TRI. No Modern template has Y/Z labels, so there is no runtime effect there. For C09/C10 (ZZ required) and C18/C19 (FL required), the required-kind filter still FAILs a triangle Y/Z, which is correct. |
| Acceptance | The p21 W(zigzag)–X–Y(triangle) fixture produces an unranked disputed C16 that is never in `candidates`. A triangle Y in C09 still FAILs. A triangle in W FAILs. |

#### DEF-03 + DEF-04: scope and reachability of the 1/A exception (SV-3), fixed together

| Field | Content |
|---|---|
| Source | p10, p12, p15, p24, p36; rulebook CLEAR4; spec B1, B2, B17 |
| Current | Probe: C02/C03/C04/M01 with role 1/A → `REJECTED_DISPUTED_ALTERNATIVE` (wrong). Overlapping child in role 1 → PENDING (exception lost). Top level → plain REJECTED. |
| Expected | C02/C03/C04/M01 → REJECTED with no alternative, in every role. C01 / MB_IMPULSE role 1/A → `REJECTED_DISPUTED_ALTERNATIVE`. As a child in role 1/A → UNCERTAIN with disputed tags, parent DISPUTED. Role 3/5/C → REJECTED. Top level (role None, C01 / MB_IMPULSE only) → unranked disputed `CONDITIONAL_ROLE_1A_EXCEPTION` (U-9 conditional item). |
| Modules | `pat/validator.py::evaluate` (template-scoped post-processing, beside `_c14_drawing`); `pat/predicates.py::CLEAR4` (role None alternative token); mechanism §2.0 |
| Algorithm | Constant `CLEAR4_EXCEPTION_SCOPE = {"C01", "MB_IMPULSE", "C07"}`. After the gate loop, if `template.id not in scope`, strip the `alternative` from the CLEAR4 finding. CLEAR4 emits `DISPUTED_ROLE_1A_EXCEPTION` for role 1/A, `CONDITIONAL_ROLE_1A_EXCEPTION` for role None, and None otherwise. (C07 in 1/A also fails ROLE5C without an alternative, so the all-failures rule drops it automatically.) |
| Rulebook | None: implements the existing CLEAR4 note. |
| Tests | T-5, T-6, T-7 |
| Risk | Top-level noise from conditional C01 records, which is why that part is conditional. The DEF-03 fix alone without DEF-04 has no runtime effect; DEF-04 alone without DEF-03 would expose the wrong exception in C02–C04 and M01. **They must ship in the same change.** |
| Acceptance | All probe rows reproduce the expected outcomes above. No overlapping child in role 3 is ever VERIFIED or disputed. |

### 2.2 Conditional / disputed alternatives (spec-required)

| Defect | Source | Current | Expected | Module / algorithm | Tests | Risk | Acceptance |
|---|---|---|---|---|---|---|---|
| **DEF-22** ROLE12 terminal variant | p13; spec B5, B8 | C06 role 5/C → REJECTED, alt None | 5/C → FAIL + `DISPUTED_OBSERVED_TERMINAL_VARIANT`, giving `REJECTED_DISPUTED_ALTERNATIVE`. Other roles plain FAIL. | `predicates.ROLE12` dedicated function. Applies to C06 and MB_DIAGONAL_2. | T-2 | At depth 1 a 5/C child is usually already witnessed by C05 (permitted), so the main effect is C06 reporting. A parallel-line terminal five (CONVERGE fails) becomes a disputed child (T-2 boundary). | C06 role 5/C disputed and unranked. Role 3/B → plain REJECTED. |
| **DEF-23** ELON alternative | Spec B5 "Record alternative if B does not exceed origin"; ELON is class P (p22 text does not state B beyond the origin; it comes from figure and "elongated") | C20/M05 with B inside the origin → REJECTED | ELON FAIL + `DISPUTED_B_NOT_BEYOND_ORIGIN`, so the record is disputed **only if ELON is the sole hard failure** (existing all-failures rule) | `predicates.ELON` | T-8 | Adds unranked disputed running-flat records alongside the ranked flat or failed flat. | (100,120,104,117) gives a disputed C20. (100,120,104,112) stays REJECTED (C60A fails without an alternative). |
| **DEF-24** C07 near miss | p14 "only slightly beyond … can also be classified as a kind of failure"; spec B9 "Track a near miss separately" | Not recorded | Observation `OBS_FIFTH_EXCESS` on C01–C04/M01/C07 when wave 5 exceeds wave 3: excess in ticks and as a fraction of L5. Tag `NEAR_MISS_CANDIDATE` only when the excess ≤ τ (the existing D1 tolerance, class E). Decision NOT_APPLICABLE; **never** changes eligibility, ranking or C07 status. | `validator.evaluate` observation block (like `OBS_B_BEYOND_ORIGIN`) | T-9 | None on eligibility. The source has no threshold, so the tag uses a labelled engineering tolerance; you may choose "measurement only, no tag". | The excess is always reported. Tag only within τ. C07 still REJECTED whenever q5 > q3. |

### 2.3 Missing features (not structural; after 2.1–2.2)

| Defect | Change | Module | Tests | Acceptance |
|---|---|---|---|---|
| DEF-09 | Developing NOTBEYOND5 watcher for C07 once P4 is known (level = q3; crossing invalidates C07) | `pat/template.py::stage_invalidations` | Watcher fires at q3 + 1 tick, not at q3 | Spec C5 satisfied |
| DEF-06 | FA/FAz anchored on the prior impulse (spec D11 `IMPULSE_END`, `−impulse`). FDZ local W/Y zigzag projections. | `fibonacci.projections_for`, `counting._record` (supply prior-impulse context) | Spec D11 arithmetic | Generated only when a prior five is in the record |
| DEF-07 | FX for X1 and X2 of C10/C17/C19 | `fibonacci.projections_for` | 3-slot fixture | Both connectors measured |
| DEF-11 | Wire K7 for C09/C10 using the spec D5 E convention. K0 is out of scope unless you approve it (no containment tolerance in the source). | `counting._record`, `channeling` | Spec D5 K7 numbers | K7 present in double-zigzag records |
| DEF-08 | Emit CHANNEL and RESEARCH_SETUP alerts from the existing library functions (`break_events`, `evaluate_third_leg`), analysis-only | `alerts.py`, `scanner.py` | Alert fixtures | No execution path; firewall tests stay green |
| DEF-12 | k = 2/3 extension frontiers (13/17 leaves) through a nested depth-1 proof of the extended slot | `leaf._compress_extension` | 13-leaf fixture | EXPAND* stays PENDING only when not resolvable |
| DEF-13 | Degree ordinal and display style on records | `market_structure`, records | Ordinal round-trip | Additive column |
| DEF-16 | Assign AMBIGUOUS_SYMBOL / UNMAPPED states | `scanner.py` | Mapping fixtures | Spec E2 |
| DEF-15 | Freshness check aware of an unknown offset (status "UNKNOWN_OFFSET" instead of a biased staleness) | `mt5_port.quality_report` (no execution change) | Clock fixtures | Never fabricates server time (E3) |

### 2.4 Performance improvements

| Defect | Change | Acceptance |
|---|---|---|
| DEF-17 | Profile one full-universe pass. Cache `child_evidence` across templates; vectorise gate evaluation per window; incremental re-evaluation from the last changed pivot. | Spec C9 targets measured on recorded data (500 ms per close update; 2 s per 36-stream batch), reported, not asserted |
| DEF-18 | Real-data golden fixtures; held-out walk-forward evaluation (spec F5) | Calibration report; no decision use before it |

### 2.5 UI improvements

| Defect | Change | Acceptance |
|---|---|---|
| DEF-19 | Code-split the 1,088 kB bundle; add UI tests for the disputed-alternative display (new tags from 2.1–2.2 must be visibly "disputed / unranked", never styled as a valid count) | Build without chunk warning; UI test shows disputed badge |

### 2.6 Recommended order

1. Rulebook 1.1.0-proposed and fixtures.
2. §2.0 mechanism.
3. DEF-01/25.
4. DEF-21.
5. DEF-03 + DEF-04.
6. DEF-22, DEF-23, DEF-24.
7. Missing features.
8. Performance and validation.
9. UI.

Write each step's failing tests first (Phase 3), then implement, then run the full suite.

---

## PHASE 3: Regression test design

**New test file:** `tests/elliott_wave/test_source_remediation.py`. Each test asserts **structural outcomes** (outcome, certainty, child status, kinds, disputed tags, ranked/unranked), never just "runs".

**Helpers:** `Geometry.from_prices(path, role=…)`, `evaluate`, and `leaf.child_evidence(required, path, times, envelope, role, registry, predicates, witness, …)`, as used in the probe.

**Fixture paths:**

| Name | Path | Description |
|---|---|---|
| D1 | (100,120,106,123,110,121) | Converging overlapping five; C05/C06 synthetic |
| TRI | (100,120,104,116,107,113) | C13 synthetic contracting triangle |
| PAR | (100,120,106,126,112,124) | Parallel 1-3/2-4 lines; CONVERGE fails |
| OV | (100,111,100,126,110,135) | Overlapping impulse, not a diagonal (LONG1 fails) |
| TOUCH | (100,111,100,126,111,135) | Wave 4 touches the top of wave 1 |
| CLR | (100,120,110,140,125,150) | Clean impulse |
| TRIE | (100,120,104,116,107,120) | E longer than C (ELEC and SHORT5 fail) |

The "current" column is the probe result on the unmodified code.

### T-1: diagonal type 1 in waves 1, 3, 5, A, C

| Case | Input | Expected (after fix) | Current | Source |
|---|---|---|---|---|
| T-1a positive | Classic C05 on D1, role 5 and role C | Outer PASS; DIAG1POS PASS | no DIAG1POS gate | p13 "waves 5, C"; FIG-T12 |
| T-1b positive | Child D1, required I, role 5 and C (Classic, Modern) | VERIFIED, kinds ∋ I, credited to C05 / MB_DIAGONAL_1 | VERIFIED | p13 |
| T-1c disputed | Classic C05 on D1, role 1 | `REJECTED_DISPUTED_ALTERNATIVE`, tag `DIAG1POS:DISPUTED_DIAG1_WAVE1`, unranked | PARTIAL (accepted) | p13 "sometimes"; p23 |
| T-1d permitted | Modern MB_DIAGONAL_1 on D1, role 1 | Outer PASS | PASS | p23 "may also contain a diagonal1" |
| T-1e child, wave 1 | Child D1, role 1, Classic | VERIFIED via C06 (depth-1 limit documented); C05 listed as disputed, not as the credited witness | VERIFIED via C05 | p14; §0 |
| T-1f negative, role 3 | Child D1, required I, role 3 (Classic and Modern) | **Not VERIFIED**: PENDING, kinds ∌ I | **VERIFIED** | p10 "never in a third wave"; p36; spec B17 |
| T-1g negative, role A | Classic C05 on D1, role A | REJECTED, no alternative, observation `OBS_DIAG1_ROLE_A_UNLISTED`; child still VERIFIED via C06 | PARTIAL | p13 (A not listed); p14 |
| T-1h boundary | C05 on PAR, role 5 | REJECTED (CONVERGE FAIL) | REJECTED | p13 "must converge" |
| T-1i boundary | C05 on D1, role None | DIAG1POS PENDING; outcome conditional (not rejected) | no gate | spec B17 |

### T-2: diagonal type 2 permitted vs disputed

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-2a positive | C06 on D1, role 1 and role A | PARTIAL (outer pass), ranked eligible | PARTIAL | p14 "waves 1 and A" |
| T-2b disputed | C06 on D1, role 5 and role C | `REJECTED_DISPUTED_ALTERNATIVE`, tag `ROLE12:DISPUTED_OBSERVED_TERMINAL_VARIANT`, certainty DISPUTED, **not in candidates** | REJECTED, no alternative | p13 "though the EWP does not allow this"; spec B5 |
| T-2c negative | C06 on D1, role 3 and role B | REJECTED, `disputed_alternatives == []` | REJECTED | p14 |
| T-2d boundary | Child PAR, required I, role 5 (C05 fails CONVERGE; C01/C07 fail) | UNCERTAIN with disputed tag ROLE12 (observed terminal type 2); parent DISPUTED | PENDING | p13; spec B8 |
| T-2e regression | F-T01 C05/C06 child-swap fixture | Unchanged | passes | spec F1 |

### T-3: contracting triangles vs diagonals

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-3a | Child TRI, required R, role 4 / B / X | VERIFIED; kinds = {R, R5}; **no "I"** | UNCERTAIN {I, R, R5} | p20; p12 "Don't confuse" |
| T-3b | Child TRI, required I, role 5 | VERIFIED via C05 (depth-1 identical geometry; position decides) | VERIFIED | p13; §0 |
| T-3c negative | Child TRI, role 2 | Not VERIFIED (PENDING); kinds ∌ I | VERIFIED-capable "I" | p20 "Never in wave 2"; p36 |
| T-3d negative | C13 on TRI, role A | REJECTED (TRI FAIL, no alternative) | REJECTED | p20 "Never in … A" |
| T-3e boundary | C13 on TRIE | REJECTED (ELEC FAIL) | REJECTED | p34 "cannot be longer than wave C!" |
| T-3f boundary | OVER14 touch variant of TRI (4 ends exactly at the top of 1) | DISPUTED (point contact) | DISPUTED | spec B4 |

### T-4: triangle as the final Y leg

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-4a positive (disputed) | Child TRI, required R, role Y | UNCERTAIN, disputed tag `TRI:DISPUTED_TERMINAL_COMBINATION_TRIANGLE`, kinds ∌ I | **FAIL** "Known ('I',)" | p21 FIG-T21; spec B3 |
| T-4b parent | C16 with W = 3-leg zigzag, X = 3-leg corrective, Y = TRI (finer-scale pivots) | C16 certainty DISPUTED, routed to `disputed`, unranked | C16 rejected | p21 |
| T-4c also Z | C17 with Z = TRI | DISPUTED, unranked | rejected | spec B3 "Y/Z" |
| T-4d negative | Child TRI in role W | FAIL or PENDING; never disputed-accepted | FAIL | p21 "at the end" |
| T-4e negative | C09 with Y = TRI (ZZ required) | Child FAIL (triangle is not a zigzag) | FAIL | p16 |
| T-4f negative | Child TRI in role E | Plain FAIL, no alternative | FAIL | U-6 |

### T-5: Wave 1/A overlap exceptions

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-5a disputed | C01 on OV, role 1 and role A | `REJECTED_DISPUTED_ALTERNATIVE` (`DISPUTED_ROLE_1A_EXCEPTION`) | same | p10 |
| T-5b child | Child OV, required I, role 1 | UNCERTAIN + disputed tag; parent DISPUTED, unranked | **PENDING** | p10; spec B1, B2 |
| T-5c negative | C01 on OV, role 3 / 5 / C; child OV in role 3 | REJECTED, no alternative; child PENDING, never disputed | REJECTED | p10 "never in a third"; p36 |
| T-5d boundary | C01 on TOUCH, role 1 | DISPUTED (touch), not REJECTED | DISPUTED | spec B4 |
| T-5e positive | C01 on CLR | PARTIAL / pass | PARTIAL | p10 |
| T-5f top level (conditional, U-9) | C01 on OV, role None | Unranked disputed `CONDITIONAL_ROLE_1A_EXCEPTION`; never in candidates | REJECTED | spec B17 |

### T-6: extended impulses C02–C04

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-6a negative | C02, C03, C04 on OV, role 1 and role A | REJECTED, `disputed_alternatives == []` | **REJECTED_DISPUTED_ALTERNATIVE** | p12 "Wave 4 cannot overlap wave 1"; rulebook CLEAR4 |
| T-6b positive | Existing `tc::test_c02/c03/c04_*` | Unchanged | pass | p11–12 |
| T-6c boundary | C03 on a TOUCH-style path | DISPUTED (touch), with no exception alternative | — | spec B4 |

### T-7: M01 and the seven Modern witness bases

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-7a negative | M01 on OV, role 1 / A / None | REJECTED, no alternative | **REJECTED_DISPUTED_ALTERNATIVE** (1/A) | p24 "without penetrating" |
| T-7b | M01 role 3 | NOT3 FAIL | same | p24 "never in a wave 3!" |
| T-7c | M01 DEEP4 edges 51.5% / 62% | Inclusive PASS; just outside FAIL (existing grid test kept) | pass | p24 |
| T-7d MB_IMPULSE | OV, role 1 | `REJECTED_DISPUTED_ALTERNATIVE` (C01 semantics) | same | p10, spec B1 |
| T-7e MB_ZIGZAG / MB_FLAT | Existing boundaries (618/1000) | Unchanged | pass | p16–17 |
| T-7f MB_RUNNING_FLAT | B inside the origin | ELON FAIL + alternative (T-8) | REJECTED | spec B5 |
| T-7g MB_CONTRACTING_TRIANGLE | TRI role 4 → PASS; role Y → disputed | as stated | Y plain FAIL | p20–21 |
| T-7h MB_DIAGONAL_1 | D1 role 1/5/C PASS; role 3/A/B FAIL | as stated | all PASS | p13, p23 |
| T-7i MB_DIAGONAL_2 | D1 role 1/A PASS; 5/C disputed; 3 FAIL | as stated | 5/C plain FAIL | p13–14 |
| T-7j scope | No MB_* template appears as a top-level record | Unchanged | pass | spec B1 |

### T-8: running-flat alternatives

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-8a disputed | C20 on (100,120,104,117) (only ELON fails) | `REJECTED_DISPUTED_ALTERNATIVE`, tag `ELON:DISPUTED_B_NOT_BEYOND_ORIGIN`, unranked | REJECTED | spec B5 |
| T-8b positive | C20 on (100,120,99,112) | DISPUTED (SHORTC), as today | DISPUTED | p22 |
| T-8c negative | C20 on (100,120,104,112) (C60A also fails) | REJECTED, `disputed_alternatives == []` | REJECTED | p22 "more than 60% of wave A" |
| T-8d boundary | C20 with qB = 0 (B exactly at the origin) | ELON FAIL (strict) + alternative | REJECTED | spec B5 |
| T-8e M05 | (100,120,99,112) PASS; (100,120,104,112) REJECTED (MOD60 FAIL, no alternative); C = 108 vector | as stated | as stated | p26; spec B15 |

### T-9: fifth-wave near-miss failures

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-9a positive failure | C07 on (100,120,110,140,125,139), role 5 | PARTIAL / pass | PARTIAL | p15 |
| T-9b boundary | (…,125,140): q5 = q3 | C07 pass (NOTBEYOND5 equality); C01 BEYOND5 FAIL | same | p15 "fails to go beyond"; p10 "must exceed" |
| T-9c near miss | (…,125,141), role 5 | C07 REJECTED; C01 pass with `OBS_FIFTH_EXCESS` = 1 tick and `NEAR_MISS_CANDIDATE` (1 ≤ τ = 2 ticks); ranking unchanged | no observation | p14 "only slightly beyond" |
| T-9d negative | (…,125,150) | Excess reported, **no** near-miss tag | no observation | p14 |
| T-9e role | C07 role 1, 3, A | ROLE5C FAIL | same | p15 "can only occur in a fifth wave or a C wave" |
| T-9f watcher (DEF-09) | Developing C07 at P4 | Invalidation level = q3; fires above q3 | missing | spec C5 |

### T-10: correct triangles in waves 4, B, X

| Case | Input | Expected | Current | Source |
|---|---|---|---|---|
| T-10a | C01 parent whose wave-4 sub-legs form TRI (finer pivots) | Child 4 VERIFIED (R5); parent certainty not reduced by a spurious fork | Child UNCERTAIN | p20 "B, X and 4" |
| T-10b | C08 (zigzag) whose B sub-legs form TRI | Child B VERIFIED | UNCERTAIN | p20 |
| T-10c | C09 whose X sub-legs form TRI | Child X VERIFIED | UNCERTAIN | p20, p23 "X … triangle" |
| T-10d expanding | C14 synthetic as child in role 4 | VERIFIED R5 (no diagonal fork; C05 needs LONG1, which fails) | per probe | p19–20 |
| T-10e negative | TRI as wave-2 child of C01 | Not VERIFIED | VERIFIED-capable | p20 "Never in wave 2" |

### Test-suite acceptance

- All new tests fail on the current code wherever the "current" column differs from the expected result, which proves they detect the defect. They pass after the fix.
- The existing 1113 backend tests, 193 Elliott tests, 42 frontend tests, lint and build stay green.
- Every changed golden expectation is listed in the change description with its source page.
- The independent gate oracles from the audit (4,000 cases × 23 gates) are added as a permanent property test.

---

## Defects that must remain disputed or unresolved (not "fixed" into acceptance)

| Item | Stays as |
|---|---|
| Diagonal type 1 in wave 1 (Classic) | Disputed alternative |
| Diagonal type 2 in 5/C | Disputed observed variant |
| Triangle in Y/Z | Disputed p21 interpretation |
| 1/A ordinary-impulse overlap | Disputed child or conditional top-level branch |
| Running flat with B inside the origin | Disputed (ELON is a P-class interpretation) |
| SHORTC | Always disputed (no cutoff in the source) |
| MOD60 disagreement | Disputed |
| Modern scope (U-5), triangle "E" (U-6), failure figure (U-7) | Documented source conflicts, current behaviour kept |
| K0 grouping | Out of scope until approved (no source tolerance) |

## Integrity of this design step

Only this file was created. No implementation, rulebook, PDF, frontend or database file was modified. Nothing was committed, pushed or merged. MT5 was not contacted.
