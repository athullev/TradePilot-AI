# Elliott Wave Intelligence: implementation log (M0 to M13)

Branch `feature/elliott-wave-intelligence` in worktree
`TradePilot-AI-worktrees/elliott-wave-intelligence`, based on `90a10aa`. Nothing is committed,
pushed or merged. Mode is ANALYSIS_ONLY throughout.

Milestone gates were run as internal engineering gates, as the operator instructed. Each gate
lists the evidence that was actually produced. Test counts are from real runs on the dates shown.

## M0: Inventory and baseline (gate passed)

- Repository, worktrees, the production DB fingerprint and the MT5 process were inventoried
  read-only. See `M0-M2-review.md`.
- Test isolation was confirmed before any tests ran. `tests/conftest.py` points every test at a
  temporary SQLite file, guards `sqlite3.connect` against `data/tradepilot.db`, checks the
  production fingerprint, and blocks MT5 `initialize`, `login`, `order_send` and `order_check`.
- Baseline: backend `pytest` 920 passed (exit 0); frontend `npm test` 37 passed; `npm run lint`
  exit 0.

## M1: Source reconciliation (passed, with one limitation)

- The source PDF SHA-256 matches the digest. The text of the relevant pages was extracted and
  compared with the rulebook and matrix.
- All 28 templates, 39 gates, the F-register and the K-constructions were mapped.
- **Limitation:** page images could not be rendered here (no rasterizer), so drawings were not
  verified at diagram level. Recorded as a residual risk.

## M2: Design (passed)

See `M0-M2-review.md` for the design, paths, flags, schema shape and risk register.

## M3 to M6: Numeric core, causal swings, patterns (passed)

| Module | Content |
|---|---|
| `records.py`, `numeric.py` | Typed records; integer tick grid; Decimal rounding; grid errors |
| `market_structure.py` | Wilder ATR; frozen thresholds; REVERSAL/HYBRID/FRACTAL detectors; preview, checkpoint and restore |
| `patterns/geometry.py`, `predicates.py` | Normalized geometry; all 39 typed gates (29 H, 8 P, 2 Q) |
| `patterns/classic.py` | C01–C21, isolated registry |
| `patterns/modern.py` | M01–M07 plus 7 local reference-only bases (never promoted) |
| `patterns/validator.py`, `leaf.py` | Evaluation; disputed alternatives; depth-1 child proof from the next finer scale |

Tests: `test_patterns_classic.py` (31), `test_patterns_modern.py` (13) and
`test_market_structure.py` (19), covering positive and negative cases per template, mirrored
geometry, prefix equivalence and no-same-bar inference.

## M7 and M8: Counting, measurements, ranking, trajectories, engine (passed)

| Module | Content |
|---|---|
| `counting.py` | Budgeted enumeration; prefixes; lifecycle; invalidation watchers |
| `fibonacci.py` | 22-row register; D3 kernel and tolerance; clusters (prospective only) |
| `channeling.py` | K1–K8 constructions; projections; break events |
| `ranking.py` | D6 weights; coverage; dominance; ordering by verified constraints |
| `trajectory.py` | Scenarios with zones, horizons, channels, confirmation and invalidation; outcomes scored only after horizon maturity |
| `multi_timeframe.py` | As-of joins; link states; matrix |
| `engine.py` | Immutable snapshot with output hash; independent profiles; comparison pairs |
| `explain.py`, `manifest.py` | Deterministic summaries; manifest digests; rulebook consistency check |

Tests: `test_measurements.py` (18), including the D3 example (142.36, fit 0.75), the D5 channel
arithmetic and the D6 example (72). `test_engine.py` (16 functions, 36 cases) covers determinism,
profile order-independence, as-of cut equals truncated input, preview isolation, the C6
delayed-hour join and the dependency import scan.

Bugs found and fixed by tests:

- Missing stats in the early-return path.
- A false MTF conflict when a child starts inside the parent pivot's candle; now UNKNOWN.

## M9 and M10: Research setups and sizing (passed)

`signals.py` implements the D7 third-leg template and D8 sizing (lot grid, no round-up,
reward/risk floor). Outcomes are WATCH, REJECT, EXPIRED, CANCELLED and SIMULATED_QUALIFIED.
It contains no order path.

Tests: the D8 worked fixture (loss 26, gain 46, 1.9 lots, risk 49.40; floor 2 rejects), fresh
crossing only, cancel, expiry and dispute rejection.

## M11: Replay and evaluation (passed for implemented scope)

`backtesting.py` provides:

- OHLC-mode fills on the next open, with a modelled ask.
- Stop-first on ambiguous bars, with a target-first sensitivity run.
- Gap-through stops filled at the open.
- Open positions marked to market, never counted as closed.
- F-T16 metrics, walk-forward folds with embargo and holdout, causal regime labels, and a
  replay cursor that releases bars by `available_at`.

The F-T14 test case is reproduced. **Not done:** tick-mode replay and real historical held-out
evaluation. No trading performance is reported.

## M12: Application integration (passed)

- `store.py` uses a separate `elliott_wave.db` with an additive schema. Triggers make snapshots
  and scenario revisions immutable. It refuses `tradepilot.db` and `trading.db`.
- `mt5_port.py` is an allowlisted read-only port over the existing `MT5Gateway`. It never calls
  initialize, login, account or order functions. `symbol_select` is gated off by default.
- `scanner.py` covers full discovery, lifecycle states, resumable batches, fault isolation,
  incremental rescans and coverage metrics. It runs as an opt-in background thread.
- `alerts.py` covers 9 categories, preferences, dedupe, cooldown and escalation, preview
  labelling, a durable outbox, delivery through `notification_service` (new kind
  `elliott_wave`), ack, snooze and resolve.
- `api_elliott_wave.py` is mounted at `/api/v1/elliott-wave`. Writes are key-protected. It
  returns 503 when the feature is off.
- Frontend:
  - `ElliottWavePage.tsx` has six tabs: Scanner, Analysis, MTF Matrix, Trajectories, Alerts and
    Coverage.
  - The API client and its tests are in `lib/api/elliottWave.ts`.
  - The page is reachable from the nav item and a Strategy Centre entry card.

Tests: `test_integration.py` (30 functions, 46 cases) against FakeMT5. They cover full-universe
discovery outside Market Watch, a new symbol appearing without code changes, removed symbols
staying visible, alias conflicts never merged, one failing symbol isolated, stale quote handling,
forbidden-call spies (`order_send`, `order_check`, `positions_get`, `orders_get`, `initialize`,
`login` and `account_info` are never touched), immutability, alert dedupe, cooldown, preview,
failed delivery and restart idempotency, API end-to-end, write protection and the feature-off
switch.

**Edits to existing files:** all small and additive.

- `main.py`: router mount, plus an opt-in scanner start and stop.
- `notification_service.py`: one new kind.
- `App.tsx`, `TerminalShell.tsx`, `types/trading.ts`, `StrategyCentrePage.tsx`: navigation and
  the entry card.
- `package.json`: the test script lists the new test file.

## M13: Release assessment (passed with documented limitations)

See `release-assessment.md`.
