# Elliott Wave Intelligence: M0-M2 review record

Status: M0, M1 and M2 completed 2026-12-25. The owner authorised autonomous
execution of M0-M13 in the same session, so the M2 design was not held for a
separate review; every decision below is documented as a conservative
engineering choice and remains reviewable.

## M0 Inventory and baseline

### Repository facts (captured read-only)

| Item | Value |
|---|---|
| Repository root | `C:/Users/Athul T V/TradePilot-AI` |
| Main checkout | branch `master`, HEAD `08b0754` (initial backup), clean except the untracked `.claude/worktrees/` folder |
| Other worktree | `.claude/worktrees/fix-test-isolation-and-indentation` on `feature/mt5-demo-trading-platform` @ `90a10aa`, **locked by another live Claude session** (pid 24544), clean |
| Branches | `master`, `fix/test-isolation-and-indentation`, `fix/mt5-broker-utc-offset`, `feature/mt5-demo-trading-platform` (linear: each builds on the previous) |
| Merge / detached HEAD | none |
| Chosen base | `90a10aa` (newest committed integrated state: MT5 gateway, notification service, strategy catalog, production-DB test guard) |
| New branch / worktree | `feature/elliott-wave-intelligence` at `C:/Users/Athul T V/TradePilot-AI-worktrees/elliott-wave-intelligence` (outside the repo, so the main checkout gains no untracked files) |
| Interpreter | `backend/.venv` in the main checkout, CPython 3.12.10 |
| Key packages | MetaTrader5 5.0.6231, numpy 2.5.5, fastapi 0.168.3, pydantic 2.14.4, pytest 9.2.0, pandas 3.1.2 (no ORM, no migration tool) |
| Package manager | pip venv (no lockfile); frontend npm with `package-lock.json` |
| Backend entry | `backend/main.py` (FastAPI, lifespan starts the MT5 poller and `PlatformRuntime`); routes in `main.py` and `backend/api_platform.py` |
| MT5 connection owner | `services/mt5_gateway.py` (`MT5Gateway`, process-wide `MT5_LOCK`); `order_send` gated to the execution service |
| Scheduled jobs | `PlatformRuntime` daemon thread (quotes 1 s, account 2 s, reconcile 3 s, AMT 60 s); MT5 quote poller |
| Persistence | raw `sqlite3`; market DB `data/tradepilot.db` (read by tests only through a guard); platform state in `trading.db`; no migrations framework (`CREATE TABLE IF NOT EXISTS`) |
| Auth | optional `TRADEPILOT_API_KEY` (`X-API-Key`) for write endpoints; reads open |
| Notifications | `services/notification_service.py` (SQLite + WebSocket `/ws/notifications`, dedupe key) |
| Strategies | `strategy_engine.py` (three AMT models needing order flow); no Fabio Valentini source exists in the repo (per the platform tracker) |
| Frontend | `frontend-vite` (React 19, Vite, Tailwind, TypeScript 7); page switch in `App.tsx`, navigation in `TerminalShell.tsx`, `StrategyCentrePage.tsx` |
| Tests | `pytest.ini` (`pythonpath=backend`, `testpaths=tests`); frontend `npm test` (tsx --test) and `npm run lint` (tsc) |

### Production database

- `data/tradepilot.db`, 1,613,824 bytes, SHA-256
  `dc650af8cc7ac796a4fdfd0173a72131ad5f82a194089fd465bfe8408923378f`
  (identical to the value recorded by the platform tracker). No `-wal`/`-shm`
  files. Only hashed, never opened.

### Test isolation proof (gate)

`tests/conftest.py` (autouse) redirects `market_data_store.DATABASE_PATH` to a
`tmp_path` database, replaces `sqlite3.connect` with a guard that refuses any
`data/tradepilot.db` (plain path, bytes, path object or `file:` URI, including
other checkouts), fingerprints the production file at session start and fails
the run if it changes, and blocks MT5 `initialize`, `login`, `order_send`,
`order_check`. The trading store derives its path from the redirected folder.

### Baseline results (worktree, before any change)

| Command | Exit | Result |
|---|---|---|
| `backend/.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider` | 0 | 920 passed in 56 s |
| `npm ci` (frontend-vite, from lockfile) | 0 | installed |
| `npm test` | 0 | 37 passed |
| `npm run lint` (`tsc --noEmit`) | 0 | clean |

No pre-existing failures.

## M1 Source reconciliation

| Artifact | Check | Result |
|---|---|---|
| `Elliot Wave Theory.pdf` | SHA-256 | `50d1af48…5531b92`, matches the master-prompt digest and `TradePilot_Rulebook.json.source.sha256` |
| `TradePilot_Rulebook.json` | schema | `1.0.0-proposed`, 39 gates, 28 patterns, 22 measurements, 9 channels; gate predicates and pattern test lists equal section B of the master prompt |
| `TradePilot_Source_Matrix.csv` | rows | 75 concept rows + header, ten columns |
| `TradePilot_Elliott_Wave_Specification.pdf` | presence | present (SHA-256 `8edfd83b…db8203`); the master prompt embeds its A-G content |

Page text was extracted with `pdftotext` and compared with the catalog for
pp. 10, 13-14, 17, 19-22, 24-27 and 32-34. Every checked rule sentence agrees
with the gate it is mapped to (for example p10 ORIGIN2/NS3/CLEAR4/BEYOND5,
p17 "B retraces more than 61.8%" = strict BMIN, p20 "only in B, X and 4" = TRI,
p22 "not more than 100% of B but more than 60% of A" = CMAX + C60A,
p24 "between 51.5% and 62%" = DEEP4, p26 "more than 60%" without a reference
leg = MOD60 (Q), p34 "E cannot be longer than C" = ELEC).

**Limitation:** page images could not be rendered on this host (no
`pdftoppm`), so diagram-level verification (figure labels, dashed arrows,
p16 question mark, p21 drawing) was **not independently performed**. The
diagram readings in the master prompt are used as supplied and are tagged
as such in the engine's provenance.

### Template outcome map (all 28)

Each template's positive, negative and unresolved outcome comes from the
`Test` line of section B; all are executable fixtures in
`tests/elliott_wave/test_patterns_*.py`. Unresolved-by-design outcomes:
C14 drawing (HOLD2 conflict, DISPUTED), C15 modifier without a proven base,
C20 (SHORTC is Q, always DISPUTED), M05 one-denominator MOD60 (DISPUTED),
role-constrained templates at an unknown role (PENDING / conditional).

## M2 Design

### Path mapping

| Logical component | Repository path |
|---|---|
| domain root | `backend/services/elliott_wave/` (the repo has no `backend/app/`) |
| mt5 port | `elliott_wave/mt5_port.py`, read-only allowlist proxy over the existing `gateway` (same `MT5_LOCK`, no second terminal owner) |
| market_structure | `elliott_wave/market_structure.py` |
| patterns | `elliott_wave/patterns/` (`predicates.py`, `classic.py`, `modern.py`, `leaf.py`, `validator.py`) |
| counting | `elliott_wave/counting.py` |
| fibonacci / channeling | `elliott_wave/fibonacci.py`, `elliott_wave/channeling.py` |
| ranking | `elliott_wave/ranking.py` |
| multi_timeframe | `elliott_wave/multi_timeframe.py` |
| analysis / explanation | `elliott_wave/engine.py`, `elliott_wave/explain.py` |
| trajectories | `elliott_wave/trajectory.py` |
| signals (research only) | `elliott_wave/signals.py` |
| backtesting | `elliott_wave/backtesting.py` |
| scanner | `elliott_wave/scanner.py` |
| alerts | `elliott_wave/alerts.py` |
| persistence | `elliott_wave/store.py` (separate SQLite file `elliott_wave.db`) |
| api | `backend/api_elliott_wave.py`, mounted at `/api/v1/elliott-wave` |
| tests | `tests/elliott_wave/` |
| UI | `frontend-vite/src/pages/ElliottWavePage.tsx`, `src/lib/api/elliottWave.ts` |

### Dependency rule

The numerical core (`types`, `numeric`, `market_structure`, `patterns`,
`counting`, `fibonacci`, `channeling`, `ranking`, `multi_timeframe`,
`trajectory`, `signals`, `backtesting`) imports no terminal, database, web
framework, execution or AMT module. A test scans the imports to enforce it.

### Decisions (conservative defaults, all reviewable)

1. **Analysis only.** No code path in the package can reach `order_send`,
   `order_check`, `positions_get` or `orders_get`; the port is an allowlist.
2. **No commits, pushes or merges.** Work stays uncommitted on the feature
   worktree until the owner approves a commit.
3. **Storage.** New file `elliott_wave.db` next to the market database
   (override `TRADEPILOT_ELLIOTT_DB_PATH`). It refuses `tradepilot.db` and
   `trading.db`. Additive `CREATE TABLE IF NOT EXISTS` schema with a version
   row; no change to existing tables. Rollback = turn the feature off.
4. **Feature flags.** `TRADEPILOT_ELLIOTT_WAVE` (default on) gates the API;
   `TRADEPILOT_ELLIOTT_SCANNER` (default **off**) gates the background
   scanner, because a full universe scan (13,087 symbols on the audited
   terminal) is a deliberate operational decision.
5. **Market Watch.** `symbol_select` is not called unless
   `TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT=1`; otherwise the state is
   `SELECTION_REQUIRED`.
6. **Time.** MT5 bar times are broker-server clock (repo finding). They are
   converted with the existing configured offset; without it the stream is
   labelled `BROKER_SERVER_CLOCK` and cross-timeframe joins still use one
   consistent basis.
7. **Timeframes.** MN1, W1, D1, H4, H1, M30, M15, M5, M1 resolved by name
   (`TIMEFRAME_*`) from the installed module; never raw integers or M12.
8. **Inspection depth 1.** Children are verified from the next finer swing
   scale; a single primitive swing never proves a kind.
9. **Scales.** Three reversal scales per stream (ATR multipliers 1.5, 3, 6;
   Wilder n=14). Research tag: uncalibrated.
10. **Profiles.** Classic and Modern are separate registries; Comparison only
    pairs results and never pools scores.
11. **Ranking.** D6 weights and dominance rule exactly as specified; scores
    are diagnostics, never probabilities.
12. **Alerts.** Stored in `elliott_wave.db` with an outbox; delivered in-app
    through the existing `notification_service` (one additive notification
    kind `elliott_wave`). No email/Telegram/push provider is configured, so
    only an adapter interface exists.
13. **Retention.** Snapshots, scenario revisions and alerts are append-only;
    no automatic purge in this release; storage size is reported in
    diagnostics.
14. **Search budget.** 300 pivots per scale, last 60 pivots searched for
    completed structures, every prefix ending at the last pivot; results carry
    evaluated / skipped counts and `SEARCH_LIMITED`.

### Risk register

| Risk | Mitigation |
|---|---|
| Terminal contention with the live platform | all calls under the shared `MT5_LOCK`; scanner off by default; bounded batches |
| Look-ahead | completed bars only, frozen thresholds, prefix-equivalence tests |
| Source contradictions hidden | DISPUTED/PENDING states persisted with rule IDs and pages |
| Production DB | separate file, path refusal, test guard, fingerprint check |
| Other session's work | separate worktree and branch; nothing in the other worktree touched |
