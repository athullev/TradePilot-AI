# Test Results: Elliott Wave remediation

Run on 2026-12-25, worktree `TradePilot-AI-worktrees/elliott-wave-intelligence`, branch `feature/elliott-wave-intelligence`, backend venv Python from the main checkout.

## Backend

| Suite | Command (from worktree root) | Result |
|---|---|---|
| Elliott Wave (all) | `python -m pytest tests/elliott_wave -q` | **324 passed**, 0 failed (46.7 s) |
| of which `test_source_remediation.py` (new) | same, single file | **117 passed** |
| of which `test_remediation_features.py` (new) | same, single file | **14 passed** |
| Full backend | `python -m pytest -q` (root `pytest.ini`, `testpaths = tests`) | **1244 passed**, 0 failed (73.6 s) |

Progression: baseline Elliott 193 → after P0/P1 305 → after P2 321 → after P3 323 → final 324. Full backend: 1225 → 1241 → 1243 → 1244.

## Frontend (`frontend-vite`)

| Check | Result |
|---|---|
| `npm test` | **43 passed**, 0 failed (was 42; +1 disputed-display test) |
| `npm run lint` (`tsc --noEmit`) | exit 0 |
| `npm run build` | exit 0, **no chunk-size warning**. Largest chunk `vendor-recharts` 454.7 kB, previously one 1,088 kB `index` chunk. Elliott page split into a 29.3 kB lazy chunk. `dist/` is gitignored. |

## Source-conformance probes

`audit_final.py` and `audit_checks.py` (the pre-remediation audit scripts) were re-run against the remediated code. The results are in `FINAL_SOURCE_CONFORMANCE_REPORT.md`. All Fibonacci, channel (K1–K6, K8) and ranking oracles still match independent calculations.

## Performance (DEF-17)

Synthetic 406-bar nested-impulse stream, `AnalysisEngine.analyse`, median of 5 warm runs, this machine:

| Version | Median |
|---|---|
| `fba6a10` (before remediation) | 466 ms |
| P2 without memoisation | 547 ms |
| Final (with per-pass memoisation) | **490 ms** |

This meets the spec C9 engineering target of 500 ms per update on this stream. The full-universe pass time on real broker data was not measured, because no real end-to-end run was performed (see DEF-18).

## Integrity and safety checks

| Check | Result |
|---|---|
| Production DB `TradePilot-AI/data/tradepilot.db` SHA-256 | `dc650af8cc7ac796a4fdfd0173a72131ad5f82a194089fd465bfe8408923378f`, 1,613,824 bytes: **unchanged** |
| Rulebook 1.0.0 SHA-256 | `fd09f92d5d48ebc6935d00fc9808d0045bb0b6ec1a8d5ca00351ddc4eb236e23`: unchanged (verified by `manifest.verify_rulebook`) |
| Rulebook 1.1.0 SHA-256 | `ecf79c04d13a8721fef70e2ebfcbe55090605f77f1d6ee6927ec74b27a048d34` |
| master | `08b0754`: unchanged |
| Locked worktree `fix-test-isolation-and-indentation` | no changes |
| Remote | nothing pushed; nothing merged |
| Order / execution routes | none added; the frontend test asserts that no order/trade/execute/position endpoint exists |

## Not tested / cannot be claimed

- **DEF-18:** there has been no calibration, held-out evaluation or real-market end-to-end run. All structural tests use synthetic paths derived from source figures. No trading-performance claim is made.
- **MT5:** not connected during these runs. Broker behaviour is covered only by the read-only port's fake-gateway tests.
- **UI rendering:** the UI changes are covered by type checking, unit tests of the display helpers and the production build. They have not been visually inspected in a browser.
