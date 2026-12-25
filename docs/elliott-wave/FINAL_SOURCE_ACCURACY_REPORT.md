# Final Source Accuracy Report (Phase 5)

**Base:** `a44f10a` (Phase 4). **Sources:**
- theory PDF `50d1af48…` (the manifest fingerprint);
- specification PDF `8edfd83b…`;
- `TradePilot_Rulebook.json` `fd09f92d…`, byte-identical to `rulebook_1.0.0-proposed.json`;
- `TradePilot_Source_Matrix.csv` `6a67df9b…`;
- `rulebook_1.1.0-proposed.json` `ecf79c04…`, status `DESIGN_FOR_REVIEW`.

**Status:** PASS for code-level accuracy against independent oracles. **Real-market accuracy** cannot be "verified" without a labelled corpus. This is stated, not claimed (§5).

## 1. Conformance matrix (75 source concepts)

| Status | Count | Items |
|---|---|---|
| VERIFIED | 67 | — |
| PARTIALLY VERIFIED | 4 | A05, A10, A15, FDZ. Limited by missing source data or a deliberate spec restriction. |
| NOT IMPLEMENTED | 1 | K0: the source gives no measurable criterion |
| INCORRECT | **0** | — |
| NOT APPLICABLE | 2 | — |
| UNRESOLVED | 1 | A06 / SC-05: Modern scope. Decision U-5 keeps M01–M07. |

These counts are unchanged in this phase. No rule behaviour changed in Phases 1–4, and both rulebooks are untouched (§4).

## 2. Pattern-family verification (independent oracles)

| Evidence | Tests | Oracle |
|---|---|---|
| Every top-level template of both profiles, **both orientations** (mirror): positive fixture accepted, single-pivot perturbation rejected by the template's **own** hard gate, wrong-kind child fails the parent, incomplete prefix never rejected for unseen legs | `test_structure_catalogue.py` (157 parametrised cases) | Source fixture paths and gate classes from the rulebook; the engine's own output is not the oracle |
| Fibonacci ratios, retracements, extensions, channel constructions | `test_measurement_oracle.py` (76) | Closed-form arithmetic, computed independently |
| Classic and Modern pattern rules | `test_patterns_classic.py` (31), `test_patterns_modern.py` (13) | Page-cited rule fixtures |
| Source remediation invariants (disputed witnesses never verified, exception roles, U-5/U-9) | `test_source_remediation.py` (64) | Rulebook rule ids |
| **New:** engine-level state distinctions | `test_source_accuracy_states.py` (8) | See §3 |

## 3. Analytical states (engine level, new in Phase 5)

| State | Requirement | Test and oracle |
|---|---|---|
| Insufficient data | No forced count | `test_insufficient_data_is_not_forced_into_a_count`: too few bars → INSUFFICIENT_DATA or NO_VALID_COUNT, no primary, no alternates |
| Mirror | Orientation-independent | `test_mirror_symmetry_of_primary`: the price-mirrored series gives the same template (M06↔M07 where direction-specific), stage and labels, with opposite bias |
| Invalidated | Removed from ranking and justified | `test_every_claimed_invalidation_is_confirmed_by_raw_bars` (both orientations). For **every** invalidated candidate, the cited bar **independently** breaches the recorded level (side, comparator, wick or close basis) from raw OHLC. **No earlier bar** after the count's last boundary breached it, so the first breach is the one reported. The candidate is not ranked. At least 5 cases are checked per run. |
| No forced single count | Alternates retained; profiles never merged | `test_at_most_one_primary_alternates_retained_profiles_never_merged` |
| Disputed | Never ranked | `test_disputed_interpretations_are_never_ranked` (both orientations) |
| Provisional | Shown as preview only | Existing `test_engine.py` and the chart legend ("dashed circles: provisional pivots"); preview alerts are labelled PREVIEW |
| Confirmed vs uncertain | Certainty is never VERIFIED_TO_DEPTH when it relies on an unresolved exception | `test_source_remediation.py::test_invariant_disputed_witness_never_verified` |
| Scores | Not probabilities | `test_scores_are_labelled_non_probabilities`. No "probability" wording appears in any snapshot except the explicit "not a probability" disclaimers. |

## 4. Rulebooks

- `rulebook_1.0.0-proposed.json`: SHA-256 `fd09f92d5d48ebc6935d00fc9808d0045bb0b6ec1a8d5ca00351ddc4eb236e23`. Byte-identical to the source `TradePilot_Rulebook.json`. Last changed in `fba6a10`, never since. Asserted by `test_rulebook_versions_unchanged`.
- `rulebook_1.1.0-proposed.json`: SHA-256 `ecf79c04d13a8721fef70e2ebfcbe55090605f77f1d6ee6927ec74b27a048d34`. Status **`DESIGN_FOR_REVIEW`**, still a proposal and not approved.

## 5. Source conflicts preserved (not resolved)

SC-05, SC-06, SC-07, SC-11, SC-12, SC-13, SC-14 and SC-15 are unchanged, with the conservative handling recorded in `FINAL_SOURCE_CONFORMANCE_REPORT.md`. Where the sources conflict, the reading stays **disputed and unranked** (for example SC-15, `DISPUTED_DIAG1_WAVE1`).

## 6. What this does not establish

- **Real-market accuracy.** No independently labelled real-market wave corpus exists. The genuine-data runs (102 streams, 160 replay cuts) established integrity, invariants and absence of look-ahead, **not** that the counts are "correct". A human-labelled corpus is a release prerequisite for any accuracy claim.
- **Scores are ordinal ranking aids.** They are not calibrated probabilities, and no calibration was attempted.

## 7. Test results

- `tests/elliott_wave/test_source_accuracy_states.py`: **8 passed** (0 skipped).
- A first draft of the invalidation test skipped: the fixture's primary is COMPLETED and carries no forward watcher. It was replaced by the stronger raw-bar oracle above. No skip remains.
