# Structure, Fibonacci and Channel Test Coverage (Gates 3–5)

All tests are synthetic and deterministic. Real-data coverage is in `REAL_MARKET_VALIDATION_REPORT.md`.
**Command:** `python -m pytest tests/elliott_wave -q -p no:cacheprovider`, run from the worktree root. **Result: 568 passed, 0 failed, 0 skipped. Exit 0.**

| File | Tests | New in this phase |
|---|---|---|
| Existing suite (M0–M13 and remediation) | 324 | no |
| `test_structure_catalogue.py` | 157 | yes |
| `test_measurement_oracle.py` | 76 | yes |
| `test_data_revisions.py` | 6 | yes |
| `test_alert_catalogue.py` | 4 | yes |
| `test_engine.py::test_matrix_does_not_judge_staleness_on_broker_clock` | 1 | yes |

## Gate 3: patterns (top-level templates C01–C20 and M01–M07)

Every template with a synthetic fixture (all 27) has the following tests.

**Positive tests**
- `test_positive_fixture_not_rejected[...]`: the fixture, bullish and mirrored bearish, is not rejected by the template.
- M06 and M07 are direction-specific. The mirror of M06 is evaluated as M07, and vice versa.

**Negative tests**
- `test_negative_perturbation_rejected_by_own_hard_gate[...]`: a seeded single-pivot integer perturbation must be rejected by one of the template's own class-H gates.
- `test_wrong_kind_child_fails_parent`: a child of the wrong kind fails `CHILD_*`.
- `test_incomplete_prefix_is_pending_not_rejected_for_unseen_legs`: an incomplete structure is pending, not failed, for legs not yet seen. The fails on a prefix are a subset of the fails on the full structure.

**Combinations (C09, C10, C16–C19)**
- `test_only_combinations_lack_price_hard_gates` asserts that these are exactly the templates with no price hard gate.
- Their negative test is `test_combination_negative_is_rejected_by_link`: a W child given as I/5 is rejected by LINK.

**Placement and recursion**
These are covered by the existing remediation tests (`test_source_remediation.py`, `test_def12_*`) and confirmed with a child-level probe:
- Triangle witnessed only in 4/B/X. Disputed in Y/Z (SC-06). Never in 2/A.
- Diagonal type 1 only in 1/5/A/C. Diagonal type 2 only in 5/C.
- Impulse placement enforced by the parent's required kind.
- 13- and 17-wave extensions.
- Five-swing composites are not witnessed at depth 1. This is spec B17 and conforms.

**Disputed and unknown roles**
- Unknown roles stay CONDITIONAL or DISPUTED.
- A child relying on an unresolved exception is never VERIFIED (U-9).
- Disputed interpretations are unranked. On real data this is checked by an invariant with 0 violations.

## Gate 4: Fibonacci (`test_measurement_oracle.py`)

An independent oracle table recomputes the following register rows: F01–F05, F05b–e, FA, FAz, FB, FBf, FBx, FC, FCt, FD, FE, FX, FX[X1], FX[X2]. The engine does not compute the oracle values.

For each row, the tests check:
- reference tokens, origin, sign, ratios and leg;
- that the bullish and bearish results are exact mirrors;
- tick rounding within half a tick on 0.00001;
- provenance (pages and reference);
- that a missing anchor or a zero span produces no record;
- that hypothesis rows appear only with their hypothesis;
- that F02 above 76% gives a warning only;
- that realised-match fields are present;
- that every reusable register row is covered.

## Gate 5: channels

- K1–K6 and K8 mirror exactly for IMPULSE, TRIANGLE, DIAGONAL and ZIGZAG.
- Every anchor is required.
- Wick excursion ×3 → sustained break → re-entry, with the event sequence tested on the lower side.
- A single close outside the channel is not a sustained break.
- K7 projection checked by hand: bar 8 gives base 96 and far line 87.
- **K0 is not implemented.** p27 gives a guideline with no measurable criterion, and the source forbids inventing one.

## Known coverage limits

- No historical fixture comes from the source PDFs for A10 or A15 (mirror and gap stress). Real-data replay is not a substitute for a source fixture.
- Diagram-level PDF verification was not possible (text extraction only).
