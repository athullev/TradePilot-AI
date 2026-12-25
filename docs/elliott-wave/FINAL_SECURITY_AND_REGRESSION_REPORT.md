# Final Security, Data-Integrity and Regression Report (Phase 7)

**Base:** `ef0882c` (Phase 6). **Branch:** `feature/elliott-wave-intelligence`. **Status:** PASS, with documented risks (§6).

## 1. Read-only boundary (analysis only)

| Control | Evidence |
|---|---|
| No Elliott module imports an execution, order or platform-runtime service, or **calls** `order_send`, `order_check`, `send_order`, `positions_get`, `orders_get`, `account_info`, `login` or history functions | **New** `tests/elliott_wave/test_read_only_boundary.py`: AST scan of every module of `services/elliott_wave/**` plus `api_elliott_wave.py`, parametrised per module. **All passed.** |
| Port allowlist: `ForbiddenCallError` for every other name | `mt5_port.READ_ONLY_CALLS` / `FORBIDDEN_CALLS`; `test_integration.py` parametrised forbidden-call tests |
| Isolated worker: allowlist plus **tripwires** on 17 order, position, account, login and market-book functions. `initialize()` with no credentials (attach only). | `mt5_isolation.WORKER_ALLOWED` / `TRIPWIRED`; `test_mt5_isolation.py` (forbidden calls never reach the backend) |
| The real MT5 worker cannot start inside pytest | `TEST_GUARD`, tested |
| `symbol_select` is never used by default, and history is never requested for hidden symbols | `allow_symbol_select=False`, `hidden_symbol_history=False`; neither can be set through the API (`ScannerConfigBody` exposes neither) |
| Terminal trade capability is visible to the operator | `/status` now reports `trade_allowed` and `tradeapi_disabled`, read-only |
| Controlled validation refuses a terminal that can trade | `controlled_validation.check_gates` refuses unless `trade_allowed` is False; tested (Phase 8) |

**Orders executed during this programme: none.** No code path from the Elliott package reaches an order function, and no MT5 terminal was contacted in Phases 1–9.

## 2. Authentication, API keys, CORS, WebSocket

| Area | Finding | Status |
|---|---|---|
| Write endpoints | Elliott writes (`scanner/run`, `scanner/config`, quarantine release, ad-hoc analysis, alert actions, preferences, instrument flags) depend on `require_api_key` (constant-time compare, key never logged) | OK when `TRADEPILOT_API_KEY` is set. **Risk R-1:** the user's running backend has it **unset**, so writes are open to local processes. Mitigated by the 127.0.0.1 bind, the run lock and lease, and the bounded config schema. **Release prerequisite: set the key.** |
| Read endpoints | Unauthenticated (local dashboard design) | Accepted for a localhost deployment; documented |
| CORS | Explicit origin list, `*` refused because credentials are allowed, scheme validated | OK |
| **WebSocket `/ws/notifications`** | **Defect SEC-1 (fixed):** no Origin check. CORS does not cover WebSockets, so any web page in the user's browser could subscribe to `ws://127.0.0.1:8000/ws/notifications` and read the notification stream, which now includes Elliott alerts (cross-site WebSocket hijacking). | **Fixed.** Browser origins must be in the CORS list; otherwise the socket closes with code 1008. Non-browser clients (no Origin) are unaffected. Tests: cross-site rejected, the dashboard origin and a configured origin accepted, and the defaults match `main.DEFAULT_CORS_ORIGINS`. |
| Secrets in the repository and history | Regex scan of every added line on the branch (keys, tokens, private keys, AWS, GitHub and OpenAI patterns) | Only documentation placeholders (`"choose-a-long-random-phrase"`, `"paste-the-generated-key-here"`). Account-like numbers appear only in fake test terminals (`12345678`, `99999999`). **No secrets.** |
| Logging | No logger call formats a key, password or token | OK |

## 3. Input validation, SQL, files, workers

- **SQL:** every value is bound (`?`). The f-string SQL in `store.py` and `alerts.py` interpolates only code-defined column lists, `?` placeholder lists, or WHERE clauses built from fixed column names. **No user input reaches SQL text.**
- **API inputs:** query bounds (`limit` ≤ 1000, `search` ≤ 64 chars, `priority_max` 1–3), allowlists (category, alert state, timeframe, profile) and a bounded scanner config schema.
- **File access:** no endpoint reads or serves a path derived from the request. The Elliott store refuses `tradepilot.db` and `trading.db` (`_assert_isolated`).
- **Workers:** the MT5 worker is a spawned process with a hard timeout (killed on timeout), restarted on crash, with a circuit breaker. The standalone scanner is single-instance through the lease.
- **Transactions:** `connect()` commits or rolls back. Reads use `query_only` connections (a write fails); tested. The lease uses `BEGIN IMMEDIATE`. The schema migration is additive and idempotent.

## 4. Data integrity

| Check | Result |
|---|---|
| Production DB `C:\Users\Athul T V\TradePilot-AI\data\tradepilot.db` | SHA-256 `dc650af8cc7ac796a4fdfd0173a72131ad5f82a194089fd465bfe8408923378f`, 1,613,824 bytes, **identical before and after** the checks. Last modified 2026-12-21, before this programme. |
| Integrity of a **copy** (SQLite online backup from a `mode=ro` connection, into the scratchpad) | `PRAGMA integrity_check` = **ok**; foreign-key violations **0**; 3 tables. The copy was deleted afterwards. |
| Elliott store | Separate file; WAL; additive migrations only; alerts never deleted (audit trail) |

## 5. Repository state

| Check | Result |
|---|---|
| Branch | `feature/elliott-wave-intelligence` |
| `master` | `08b075450e762b589f8534ac1531b0fc4c8c65df`, **unchanged** |
| Locked worktree `…\.claude\worktrees\fix-test-isolation-and-indentation` | At `90a10aa`, clean, **untouched** |
| Push / merge / remote | None; no remote configured |
| Rulebook 1.0.0 | `fd09f92d…`, byte-identical |
| Rulebook 1.1.0 | `ecf79c04…`, `DESIGN_FOR_REVIEW` |

## 6. Branch-vs-master risk (execution platform)

`git log master..HEAD` contains, **below** the Elliott commits, the user's earlier platform commits:
- `4f02c0d`, `f3f59c7`, `ab5b7ef`, `5798fa3`, `dc421e6`, `3fe7606`;
- **`f9c6071` "Trading platform backend: … demo execution"**;
- `90a10aa` (notifications and dashboard).

Merging this branch into master would bring the **demo execution service** with it.

Its guards, verified read-only and **not modified**:
- `TRADEPILOT_EXECUTION_MODE` defaults to **SIGNAL_ONLY**;
- `LIVE_AUTO` is refused in code ("no code path to real-money orders");
- `DEMO_AUTO` sends demo orders only after `pre_trade_checks`, including fresh demo verification of the account through MT5 `trade_mode`;
- `order_send` is reachable only through `mt5_gateway.send_order` (existing test `test_order_send_only_reachable_through_execution_service`).

**Risk R-2:** if `TRADEPILOT_EXECUTION_MODE=DEMO_AUTO` is set, the *platform* (not Elliott) places demo orders. Keep it unset, or `SIGNAL_ONLY`, for an analysis-only deployment. A reviewer should decide whether to merge the platform commits separately. These services were **not removed**, as instructed.

## 7. Regression and quality checks

| Check | Result |
|---|---|
| Full backend suite (`pytest`, repository root) | **1591 passed**, 0 failed, 0 skipped (130 s). The working tree included the Phase 8 tool tests. |
| Elliott suite | 669 collected in the same tree; 658 without the 11 Phase 8 tool tests |
| Frontend `npm run lint` (tsc) / `npm test` / `npm run build` | exit 0 / **45 passed** / exit 0 (Phase 6) |
| Static boundary scan | 33 passed |
| `pip-audit`, `npm audit`, `bandit` | **Not run.** The audits send the dependency list to external services (not authorised in this programme), and `bandit` is not installed (installing it would mean downloading packages). Recommended before release, on an approved machine. |

## 8. Test totals (this phase)

| Area | Result |
|---|---|
| New security tests | 33 static boundary tests; 2 WebSocket origin tests |
| Whole repository | 1591 passed |
| Frontend | 45 passed |
