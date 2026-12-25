# Final Audit Findings: source-accuracy audit before remediation

| Item | Value |
|---|---|
| Audit date | 2026-12-25 |
| Branch | `feature/elliott-wave-intelligence` |
| Commit | `fba6a104eeb4f17f8955c3a216fa81f7443c3bf2` |
| Previous audit | `docs/elliott-wave/COMPREHENSIVE_AUDIT_REPORT.md` (retained, unmodified) |
| Companion documents | `PDF_PAGE_ANALYSIS.md`, `SOURCE_CONFORMANCE_MATRIX.md`, `FINAL_RULE_VERIFICATION.md` |
| Mode | Read-only. No implementation, frontend, rulebook, PDF or database file was modified. Nothing was committed. |

## 1. Verdict

**The engine is NOT source-conformant.**

**Acceptance pre-conditions** (checklist from the task, §14):

| Pre-condition | Met? |
|---|---|
| Both PDFs visually inspected (47 + 66 pages) | ✅ |
| All relevant diagrams reviewed | ✅ (24 rule-bearing theory figures and the spec cover chart; historical-chart axis text is partly illegible and carries no rules) |
| All 75 concepts checked | ✅ |
| All 39 gates checked | ✅ |
| All 28 templates checked, plus the 7 reference bases | ✅ |
| All 22 measurements checked | ✅ |
| K0–K8 checked | ✅ |
| All exceptions checked | ✅ (E1–E10 in `FINAL_RULE_VERIFICATION.md` §5) |
| Every confirmed defect has source evidence | ✅ |
| Every unresolved item documented | ✅ (§5) |

| Area | Count | Status breakdown |
|---|---|---|
| 75 source concepts | 75 | **VERIFIED 43**, PARTIALLY VERIFIED 19, NOT IMPLEMENTED 5, **INCORRECT 5**, NOT APPLICABLE 2, UNRESOLVED 1 |
| 39 gates | 39 | VERIFIED 32, PARTIALLY VERIFIED 7, INCORRECT 0 |
| 28 templates | 28 | VERIFIED 15, PARTIALLY VERIFIED 10, **INCORRECT 3 (C05, C16, C17)** |
| 22 measurements | 22 | VERIFIED 18, PARTIALLY VERIFIED 2, NOT IMPLEMENTED 2 |
| Channels K0–K8 | 9 | VERIFIED 7, NOT IMPLEMENTED 2 |

## 2. Confirmed structural-rule violations

### SV-1 (DEF-01, revised): diagonal type 1 has no placement restriction

- **Source:**
  - p13: "Diagonal triangles type 1 occur in waves 5, C and sometimes in wave 1."
  - p12: "Diagonals are sort of impulsive patterns, which normally occur in terminal waves like a fifth or a C wave. **Don't confuse them with corrective triangles.**"
  - p10: "Wave 4 cannot overlap wave 1, except in diagonal triangles and sometimes in wave 1 or A waves, **but never in a third wave**."
  - p36: "**Only waves 1,3,5, A and C can be impulsive waves.**" and "**In wave 3 there is never an overlap between wave 4 and 1, as occurs in fifth waves (and first or A waves).**"
- **Spec:**
  - B17 (p24): "**Wave 3 overlap restrictions apply inside the evaluated third-wave structure. Ordinary fifth and A illustrations cannot waive an explicit prohibition.**"
  - B8 (p15): C05 "Terminal 5 or C, occasionally 1."
  - Matrix C05: "Compare type 2 by child grammar and **triangle by role**."
- **Implementation:** `pat/classic.py` `WITNESS["I"]` includes C05; `pat/modern.py:89` `WITNESS["I"]` includes MB_DIAGONAL_1. Neither template has a role gate. Consumed by `pat/leaf.py::witnessed_kinds`.
- **Runtime evidence:**
  - `audit_witness.py`: path (100,120,106,123,110,121) as a child in role 3 → kinds ['I'] via C05 (Classic) and MB_DIAGONAL_1 (Modern). An overlapping diagonal therefore verifies a wave-3 child.
  - `audit_final.py`: the C13 contracting-triangle path (100,120,104,116,107,113) is witnessed as "I" via C05 in **every** role tested (4, B, X, Y, Z, E, 2, A).
  - In roles 4/B/X the triangle child becomes an I+R fork → UNCERTAIN instead of VERIFIED.
  - In roles Y/Z it becomes I-only → FAIL (see SV-2).
- **Correction to the previous audit:** the previous report said a diagonal witness was improper for "wave 5, A or C". That was **partly wrong**:
  - Roles **5 and C are explicitly permitted** (p13, figure "5 or C").
  - Role 1 is "sometimes", so a decision is needed (U-1).
  - Role A is **not listed** for type 1, so a decision is needed (U-2).
  - **Role 3 and all corrective roles are prohibited.**
- **Severity:** **High.** Affects structural correctness and runtime (false VERIFIED wave-3 children, false UNCERTAIN triangles). Must be fixed before research use.

### SV-2 (DEF-21, new): a terminal triangle in a combination is rejected, including the source's own example

- **Source:**
  - p21: "**A triangle in a Combination should normally occur at the end.**"
  - Figure p21: Zigzag (W) – Flat (X) – **Triangle (Y)**.
  - p20: "Triangles occur only in waves B, X and 4."
- **Spec:**
  - B3 (p10): "**A terminal Y/Z triangle may be shown as the p21 interpretation while strict direct placement remains disputed.**"
  - B5 TRI: "Compound terminal placement conflicts with literal list."
  - Matrix C16: "Diagram needs the triangle-role policy."
- **Implementation:** `pat/predicates.py::TRI = _role(("B","X","X1","X2","4"))` returns a plain FAIL for role Y/Z with no alternative. Combined with SV-1, a triangle Y child is witnessed only as "I".
- **Runtime evidence (`audit_final.py`):** `child_evidence("R", <triangle>, role="Y")` → **FAIL**, "Known ('I',) where R is required: motive five: ['C05']". The p21 combination therefore cannot be accepted as C16 (or as C17 with a Z triangle), and its rejection reason is wrong.
- **Severity:** **High** (false negative of the source's own illustrated structure, plus a misleading reason). Must be fixed before research use.

### SV-3 (DEF-03, confirmed): the Wave 1/A overlap exception is attached where the source forbids it

- **Source:**
  - p10 (exception exists for an ordinary impulse in 1/A).
  - p12, extensions: "**Wave 4 cannot overlap wave 1.**" (no exception).
  - p24, M01: "**without penetrating the region of wave 1**".
- **Spec/rulebook CLEAR4:** "No exception within a third, **in extensions or M01**."
- **Implementation:** `pat/predicates.py::CLEAR4` attaches `DISPUTED_ROLE_1A_EXCEPTION` whenever `g.role in ("1","A")`, independent of template.
- **Runtime evidence:**
  - C02/C03/C04 with role 1 and overlap → `disputed_alternatives=['CLEAR4:DISPUTED_ROLE_1A_EXCEPTION']`.
  - M01 path (100,111,100,126,110,135), role 1 → `REJECTED_DISPUTED_ALTERNATIVE`.
- **Reach:** currently **latent**. Top-level evaluation passes `role=None`, and child proof treats any rejection as ineligible. It becomes live as soon as DEF-04 is fixed, so the two must be fixed together.
- **Severity:** Medium (structural correctness, latent).

## 3. Review of previous findings DEF-01 to DEF-20

| ID | Verdict | Source (page) / basis | Location | Severity | Nature | Fix before research use? |
|---|---|---|---|---|---|---|
| DEF-01 | **CONFIRMED, REVISED** (role 3 and corrective roles confirmed; roles 5/C claim **rejected**; role A and wave 1 → decisions U-1, U-2) | p10, p12, p13, p36; spec B17 | `pat/classic.py` WITNESS, `pat/modern.py:89`, `pat/leaf.py` | **High** | Structural, runtime | **Yes** |
| DEF-02 | **MERGED into DEF-01** (not a separate defect). The real issue is MB_DIAGONAL_1 without a role mask. MB_DIAGONAL_2 is correctly gated by ROLE12, and the duplicate `witness_by_role` listing is cosmetic. Modern p23 does add diagonals 1 and 2 to wave 1. | p23 | `pat/modern.py:88–93` | — | — | (with DEF-01) |
| DEF-03 | **CONFIRMED** | p12, p24; rulebook CLEAR4 | `predicates.CLEAR4` | Medium | Structural (latent) | **Yes** (with DEF-04) |
| DEF-04 | **CONFIRMED, EXTENDED**. The permitted C01 1/A exception is unreachable at child level (rejected → ineligible). At top level, role-unknown overlap is a plain FAIL, but spec B17 says such a count "stays conditional". | p10; spec B1 "Preserve the p10 exceptions as separate unresolved branches", B2, B17 | `pat/leaf.py::_eligible`; `ew/counting.py::_geometry` | Medium | Completeness, structural (under-acceptance) | **Yes** |
| DEF-05 | **REJECTED** | Spec B15 M05 test: "17/20 passes A, 17/35 fails B. Disputed. At C=108 both ratios pass." When both denominators agree, no selection between them is needed. Residual: the predicates-module docstring overstates "Q gates report DISPUTED" (documentation nit). | `predicates.MOD60` | — | — | No |
| DEF-06 | **CONFIRMED** (FA/FAz never generated; FDZ local projections absent) | p33; spec D11, D12 | `fibonacci.REGISTER`, `counting._record` | Medium | Completeness (evidence only) | No |
| DEF-07 | **CONFIRMED** (FX not produced for WXYXZ X1/X2) | p34; spec D12 | `fibonacci.projections_for` | Low | Completeness | No |
| DEF-08 | **CONFIRMED** (CHANNEL and RESEARCH_SETUP alerts never emitted; break events, clusters and third-leg setups are library-only) | Master prompt alert list; spec D4, D7 | `alerts.py`, `scanner.py` | Medium | Runtime completeness | No (not structural) |
| DEF-09 | **CONFIRMED** (no developing NOTBEYOND5 watcher for C07) | Spec C5: "Run a watcher for every condition enforceable before the next pivot" | `template.stage_invalidations` | Low | Runtime | No |
| DEF-10 | **REJECTED** | Spec D5 (p39): "Trial eps_slope=h/(t5-t1)". The code implements exactly this E parameter. | `predicates.UP/DOWN` | — | — | No |
| DEF-11 | **CONFIRMED** (K7 not wired; K0 not implemented) | p27, p31; spec D5, D13, D14 | `counting._record` (`k7=None`) | Medium (K7) / Low (K0) | Completeness | No |
| DEF-12 | **REVISED**. Depth-1 child proof **conforms** to spec B17 ("inspection depth one as the minimum"). The remaining defect is that 13- and 17-leaf extension frontiers (k=2, 3; spec B3) are unsupported and stay PENDING. | p11–12; spec B3 | `leaf._compress_extension` (`k != 1` → None) | Low | Completeness | No |
| DEF-13 | **CONFIRMED** (no degree ordinal or display style) | p8; spec A2, C6 | `market_structure.py` | Low | Completeness | No |
| DEF-14 | **REJECTED as a separate defect**. Top-level role-unknown → conditional is **required** by spec B17. Parent-consumption role binding is covered by DEF-04. | spec B17 | — | — | — | — |
| DEF-15 | **REVISED**. `BROKER_SERVER_CLOCK` labelling **conforms** to spec E3 ("If not supplied, record unknown. Never fabricate server time"). Residual: the freshness/weekend computation does not account for an unknown offset. | spec E3, E4 | `mt5_port.quality_report` | Medium | Operational | No (before live use: yes) |
| DEF-16 | **CONFIRMED** (AMBIGUOUS/UNMAPPED reserved, never assigned) | spec E2 | `scanner.py:54–55` | Low | Runtime | No |
| DEF-17 | **CONFIRMED** (projected 4.4–7.3 h full-universe pass; spec C9 targets of 500 ms per update are engineering targets) | spec C9 | — | Medium | Engineering performance | No |
| DEF-18 | **CONFIRMED** (no calibration or held-out evaluation; no real end-to-end run) | spec F5 | — | Medium | Validation | No (before decision use: yes) |
| DEF-19 | **CONFIRMED** (bundle >500 kB; no UI tests) | — | `frontend-vite` | Low | Usability | No |
| DEF-20 | **CLOSED**. This audit completed the visual inspection of both PDFs. Residual: tiny axis text on the historical charts (pp. 7, 40–45) is partly illegible and carries no rule. | — | — | — | — | — |

**Totals:**

| Outcome | Count | IDs |
|---|---|---|
| Confirmed, as stated or extended | 12 | DEF-03, 04, 06, 07, 08, 09, 11, 13, 16, 17, 18, 19 |
| Revised | 3 | DEF-01, 12, 15 |
| Merged | 1 | DEF-02 → DEF-01 |
| Rejected | 3 | DEF-05, 10, 14 |
| Closed | 1 | DEF-20 |

## 4. Newly discovered defects

| ID | Severity | Finding | Source / spec evidence | Location | Runtime evidence | Nature | Fix before research use? |
|---|---|---|---|---|---|---|---|
| **DEF-21** | **High** | A terminal triangle as Y/Z of a combination is hard-rejected, and mis-classified as "I" (see SV-2) | p21 text and figure; spec B3, B5, B11, B12; matrix C16 | `predicates.TRI`; leaf | `audit_final.py`: FAIL "Known ('I',) where R is required" | Structural, false negative | **Yes** |
| **DEF-22** | Medium | ROLE12 returns a plain FAIL for diagonal type 2 in 5/C. The spec requires the "observed terminal variant" as a disputed alternative. Classic rejection itself is correct ("EWP does not allow this"). | p13; spec B5 ("Observed terminal variant disputed"), B8 ("Keep terminal observation disputed") | `predicates._role` / ROLE12 | `audit_final.py`: C06 role 5/C → FAIL, alt=None | Completeness (disputed branch lost) | Recommended |
| **DEF-23** | Low | ELON records no alternative when B does not exceed the origin | spec B5 ("Record alternative if B does not exceed origin") | `predicates.ELON` | `audit_final.py`: C20/M05 → REJECTED, no alternative | Completeness | No |
| **DEF-24** | Low | C07 "slightly beyond 3" near miss is not tracked separately | p14 ("Fifth waves which travel only slightly beyond the top of wave 3 can also be classified as a kind of failure"); spec B9 ("Track a near miss separately") | C07 / validator | Code review: no such observation | Completeness | No |
| **DEF-25** | Medium | Correct triangles in wave 4/B/X children are downgraded to UNCERTAIN, because the same path also witnesses "I" via C05. This is a consequence of DEF-01, listed separately because it affects corrective-wave verification and ranking. | p12 "Don't confuse them with corrective triangles"; p36 "only waves 1,3,5,A and C can be impulsive" | `leaf.child_evidence` | `audit_final.py`: role 4/B/X → kinds {I, R, R5} | Runtime (completeness and certainty inflated to fork) | **Yes** (resolved by the DEF-01 fix) |

**Source/specification conflicts discovered.** These are reported, not silently resolved; decisions are in §5.

| ID | Conflict |
|---|---|
| SC-01 | The rulebook gives C05 **no role gate**, although source p13 states its placement and matrix C05 says "compare … triangle by role". This rulebook omission is the root cause of DEF-01, DEF-21 and DEF-25. |
| SC-05 | **Modern profile scope.** Source p9 and p23 describe Modern as Classic **plus** extra patterns ("in addition to the other trend patterns that a classic interpretation accepts"). Spec B1 and the rulebook make Modern top-level discoveries M01–M07 only, with reference-only bases; a regular impulse is not a top-level Modern discovery. The code follows the spec. Spec G6 itself lists this for review. |
| SC-06 | Triangle placement: the figures (p19, p20) say "B, X or E"; the text (p20) says "only in waves B, X and 4". |
| SC-07 | Failure placement: the figure (p14) says "1, 5, A? or C"; the text (p15) says "can only occur in a fifth wave or a C wave". |
| SC-11 | Flat: "Wave C shouldn't go beyond the end of A" (p17), wording between rule and guideline. Currently ungated (guideline). |
| SC-12 | Zigzag "can only be the first part of a corrective structure" (p16) vs double/triple zigzags (p16). The spec says do not ban Y/Z. |
| SC-13 | Expanded flat "composed of 3 waves" (p18) vs "composed of five waves … 3-3-5" (p19). Typo; the code uses 3. |
| SC-14 | "A B wave never can consist of five waves" (p37) vs a triangle in B (p20). The spec records the conflict. |
| SC-15 | Classic diagonal-in-wave-1: p13 says type 1 "sometimes in wave 1" and p14 says type 2 in "1 and A", yet p23 implies a classic interpretation does not accept diagonals in wave 1. |

## 5. Unresolved questions (decisions required before remediation)

| # | Question | Options | Recommended (pending your approval) |
|---|---|---|---|
| U-1 | How to represent diagonal type 1 as wave 1 ("sometimes", SC-15)? | (a) allowed; (b) disputed alternative; (c) forbidden in Classic, allowed in Modern | **Classic: disputed alternative (b). Modern: allowed (p23 explicit).** Never auto-accept in Classic. |
| U-2 | Diagonal type 1 as wave A (not listed in the source)? | allow / disputed / forbid | **Forbid in Classic** ("very strict interpretation", p9). Modern: same unless explicitly approved. |
| U-3 | Diagonal type 2 in 5/C? | — | Strict FAIL **plus** disputed "observed terminal variant" (spec B5/B8): DEF-22 |
| U-4 | Terminal triangle Y/Z in combinations | — | Strict FAIL on TRI **plus** disputed alternative, so that p21 is surfaced as disputed (spec B3): DEF-21 |
| U-5 | Modern profile scope (SC-05) | Keep the spec's restriction, or promote reference bases | Decision for you. The code currently follows spec B1. |
| U-6 | Triangle figure "E" (SC-06) | — | Keep the text list; record the figure as a non-binding observation (current behaviour) |
| U-7 | Failure figure "1, A?" (SC-07) | — | Keep text "only 5 or C" (current behaviour) |
| U-8 | M05 60% reference leg | — | Keep MOD60 dual reporting (current behaviour; matches the spec vector) |
| U-9 | 1/A exception representation (E1) | — | Scope to C01 (± C07); strict FAIL + unranked disputed child status; at unknown role, conditional. Never automatic acceptance. |
| U-10 | Fibonacci "at least" wording (F02 38.2%, F03 equality, F04 23%, FX 38.2%) | Evidence vs gate | Keep as evidence (source places them under "Targets"; p32 ">76% … doesn't break any rules") |
| U-11 | Flat "C shouldn't go beyond A" (SC-11) | Gate vs guideline | Keep ungated (guideline); expanded/running variants depend on it |

## 6. Recommended remediation order

No fix has been applied. Each step should start with a failing regression test that quotes the source page.

1. **P0-a: placement masks for diagonal witnesses (DEF-01, DEF-25; SC-01).** Requires decisions U-1 and U-2, and a rulebook version bump: "Changing a rule creates a new version with regression fixtures" (spec B1). Add a role mask for C05 / MB_DIAGONAL_1:
   - {5, C} allowed
   - 1 per U-1
   - A per U-2
   - 3 and corrective roles forbidden

   Tests:
   - a diagonal cannot verify a role-3 child (both profiles);
   - a triangle path in 4/B/X verifies as R without an I fork;
   - C05 in 5/C still verifies.
2. **P0-b: terminal triangle policy (DEF-21).** TRI: Y/Z → FAIL with an alternative. Leaf: a sole-disputed child → DISPUTED/UNCERTAIN, not FAIL/PENDING. Test: the p21 zigzag–flat–triangle combination surfaces as a disputed C16.
3. **P0-c: 1/A exception scope and reachability (DEF-03 + DEF-04, together).**
   - Restrict the alternative to C01 (± C07).
   - Never attach it in C02–C04, M01 or role 3.
   - Make it reachable as a disputed child or a conditional top-level branch.

   Negative tests: C02, C03, C04, M01. Positive test: C01 role 1/A disputed.
4. **P1: disputed variants the spec requires.** DEF-22 (ROLE12 terminal), DEF-23 (ELON), DEF-24 (C07 near miss).
5. **P1: evidence completeness.** DEF-06 (FA/FAz, FDZ), DEF-07 (FX for X1/X2), DEF-11 (K7 wiring; decide whether K0 is in scope), DEF-09 (C07 watcher).
6. **P2: runtime and operations.** DEF-08 (CHANNEL/RESEARCH_SETUP alerts), DEF-15 (offset-aware freshness), DEF-16, DEF-12 (k = 2, 3 frontiers), DEF-13 (degree ordinal).
7. **P3: validation and performance.** DEF-18 (real-data golden fixtures, held-out evaluation), DEF-17 (throughput), DEF-19 (UI).
8. Commit this audit's independent oracle, mirror and placement checks as permanent regression tests. Then re-run this conformance audit.

**Must be fixed before research use:** DEF-01 (with DEF-25), DEF-21, DEF-03 together with DEF-04. DEF-22 is recommended.

## 7. Audit integrity

| Check | Result |
|---|---|
| Implementation files changed | None |
| Rulebook, PDFs, frontend changed | None |
| Production DB | Hash verified unchanged; see the final chat report |
| Tracked files changed | None. Only the four audit documents were added, plus the previous untracked report, which is unchanged. |
| Dependency installation | PyMuPDF installed only into an isolated scratch venv (`…\scratchpad\pdfvenv`). No project dependency or lockfile touched. |
| MT5 | Not contacted. No trading, scanning or order operation run. |
