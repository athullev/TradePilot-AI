# Final Live Analysis Readiness Report (Phase 9)

**Branch:** `feature/elliott-wave-intelligence` @ `2ad006e` (+ this report). **Master:** `08b0754`, unchanged. **Date:** 2026-12-25.

## 1. Final state: **B — PARTIALLY READY**

| State | Meaning | Verdict |
|---|---|---|
| A — Ready for live analysis | All phases, including real-market validation, passed | **No.** Phase 8 is BLOCKED. |
| **B — Partially ready** | Code-level gates pass; real-market validation is pending a safe environment | **Yes** |
| C — Not ready | A critical code-level gate failed | No |

TradePilot's Elliott Wave module is an **analysis-only** system. Nothing in this programme assesses, enables or implies live-trading readiness.

## 2. Readiness matrix

| # | Phase | Priority | Result | Evidence (commit; report) |
|---|---|---|---|---|
| 1 | MT5 isolation and stability | Critical | **PASS (code); real terminal NOT validated** | `e2dce1e`; `MT5_ISOLATION_AND_STABILITY_REPORT.md` |
| 2 | Alert quality, deduplication, intelligence | High | **PASS** | `15957d9`; `ALERT_QUALITY_AND_DELIVERY_REPORT.md` |
| 3 | Broker time, freshness, live candles | Critical | **PASS (code); live candle BLOCKED** | `866383a`; `BROKER_TIME_AND_FRESHNESS_REPORT.md` |
| 4 | Scanner scalability | High | **PASS (offline, measured)** | `a44f10a`; `SCANNER_SCALABILITY_REPORT.md` |
| 5 | Source conformance and accuracy | Critical | **PASS** (0 INCORRECT); no real-market accuracy claim | `17dcd6e`; `FINAL_SOURCE_ACCURACY_REPORT.md` |
| 6 | Frontend and UX | Medium | **PASS** (isolated) | `ef0882c`; `FRONTEND_RELEASE_QA_REPORT.md` |
| 7 | Security, integrity, regression | Critical | **PASS** with documented risks R-1 and R-2 | `bd82d6a`; `FINAL_SECURITY_AND_REGRESSION_REPORT.md` |
| 8 | Controlled real-market validation | Critical gate | **BLOCKED** | `2ad006e`; `CONTROLLED_REAL_MARKET_VALIDATION_REPORT.md` |
| 9 | Final readiness | — | This report | — |

## 3. Major defects fixed in this programme

| ID | Phase | Defect | Impact before the fix |
|---|---|---|---|
| R1–R4 | 1 | Blocking MT5 IPC in API threads; no hard timeout; hidden-symbol history requests forced server downloads | The shared terminal stalled; `/health` hung for 8–15 s |
| A-757 | 2 | First scan emitted every pre-existing condition | 757 alerts delivered on the first scan; now 755 recorded as baseline and **2** delivered |
| T-1 | 3 | The last bar was always treated as forming; fixed offset only (no DST); D1 bar close wrong across DST | Latest completed bar hidden; one-hour errors for half the year |
| S1 | 4 | Process-wide lock on every store read | API reads stalled for up to 1.05 s during scans |
| S2 | 4 | Incremental pass superlinear | 4× symbols → 8× time |
| S5 | 4 | Discovery wrote per symbol | 250.6 s → **1.9 s** for 13,040 instruments |
| F-1 | 4 | D1 freshness window scaled with the bar length | D1 labelled FRESH on a 12.8-hour-old holiday quote |
| FE-1 | 6 | UI freshness came from the `stale` boolean only | **A closed market was shown as "fresh"** |
| FE-3 | 6 | Mobile layout widened to 496 px | Horizontal scroll on phones |
| SEC-1 | 7 | WebSocket accepted any browser origin | Any website could read the notification stream |

## 4. Test totals (final)

| Suite | Result |
|---|---|
| Whole repository (`pytest`, root) | **1591 passed**, 0 failed, 0 skipped. Final run on `2ad006e`: 152 s. |
| Elliott suite | **669** tests (part of the above) |
| New in this programme | 14 isolation, 13 alert quality, 10 broker time, 12 scalability, 8 source states, 33 boundary, 11 controlled validation, 2 WebSocket |
| Frontend | lint (tsc) exit 0; **45 passed**; build exit 0 |
| Browser QA (isolated, headless Chrome) | Desktop and 390 px mobile: 0 exceptions, 0 console errors, all API calls 200 |

## 5. Real-market evidence

| Evidence | What it proves | What it does not prove |
|---|---|---|
| Genuine bars from a bounded read-only fetch (previous phase; 13 symbols, 102 streams) | Data integrity, engine invariants (0 violations), replay without look-ahead (160 cuts, 0 leaks), alert baseline behaviour, offline throughput | Live-candle advancement, live broker-clock correctness, real-time alert latency, count "correctness" |
| Phase 8 | — | **Nothing. Not performed (BLOCKED).** |

## 6. Known limitations

- **No real-market validation of live operation** (Phase 8 BLOCKED): no dedicated read-only terminal, and a market holiday.
- **The broker's UTC offset is not configured.** Every stream reports `UNKNOWN_OFFSET`, which is correct. Absolute freshness (LIVE, FRESH, MARKET_CLOSED) needs `TRADEPILOT_MT5_SERVER_TZ`.
- **No labelled real-market corpus**, so count accuracy on real data is unmeasured. Scores are ordinal and **not probabilities**.
- A stuck MT5 IPC call cannot be cancelled inside the terminal. The isolated worker is killed and restarted, which bounds the impact on TradePilot but not on the terminal.
- **The first full pass over a 13,040-symbol universe takes ~13 min** (one-time recording of hidden symbols). Later passes skip hidden symbols.
- **External alert delivery** (Telegram, email, push) is not implemented; in-app only.
- **Dependency vulnerability audits** (`pip-audit`, `npm audit`) were not run, because they require an external service.
- Source conflicts SC-05…SC-15 remain **disputed** by design.

## 7. Security assessment

- **Read-only boundary:** enforced at three layers (port allowlist, worker tripwires, static AST test). No order was placed.
- **SEC-1** fixed.
- **R-1:** `TRADEPILOT_API_KEY` is unset on the running backend, so local write endpoints are open.
- **R-2:** this branch also carries the user's platform commits, including the demo execution service. Its default is SIGNAL_ONLY and LIVE_AUTO is refused; it was not modified.
- No secrets in history. Production DB untouched (hash verified); integrity ok on a read-only backup copy.

## 8. Risks

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| Live behaviour differs from offline (clock, candle timing) | Medium | Wrong freshness labels | Phase 8 procedure on a dedicated terminal before relying on LIVE labels |
| Shared-terminal stall | Low (hidden symbols get no requests; hard timeouts) | Terminal slowdown | Dedicated terminal; standalone scanner; circuit breaker |
| Open local write API (R-1) | Medium | Unwanted scans or config changes | Set `TRADEPILOT_API_KEY` |
| Demo execution enabled by environment (R-2) | Low | Demo orders by the platform | Keep `TRADEPILOT_EXECUTION_MODE` unset or SIGNAL_ONLY; review the platform commits separately before any merge |
| Over-trust in counts | Medium | Analytical misuse | UI states "Evidence scores are not probabilities"; disputed counts unranked |

## 9. Release prerequisites (to reach State A)

1. Dedicated MT5 terminal: investor (read-only) login, Algo Trading off, its own install path, and a reviewed change to target that path.
2. Configure `TRADEPILOT_MT5_SERVER_TZ` from the broker's documentation.
3. Run `controlled_validation` on a weekday during liquid hours. Every visible stream must be `LIVE_CANDLE_VERIFIED`, with call p95 < 1 s.
4. One bounded scanner pass on that terminal; verify freshness, alerts and quarantine in the UI.
5. Set `TRADEPILOT_API_KEY` (≥ 16 random characters).
6. Run `pip-audit` and `npm audit` on an approved machine.
7. Optional, for accuracy claims: a human-labelled real-market corpus.

## 10. Recommended configuration

| Setting | Value |
|---|---|
| `TRADEPILOT_ELLIOTT_WAVE` | `1` (default) |
| `TRADEPILOT_ELLIOTT_SCANNER` (API process) | `0` (default). Run the scanner separately. |
| `TRADEPILOT_ELLIOTT_MT5_ISOLATION` | `process` (default) |
| `TRADEPILOT_ELLIOTT_MT5_CALL_TIMEOUT` / `_MIN_INTERVAL` | `10` / `0.05` (defaults) |
| `TRADEPILOT_MT5_SERVER_TZ` | the broker's zone, e.g. `Europe/Athens` (operator-confirmed) |
| `TRADEPILOT_EXECUTION_MODE` | unset (SIGNAL_ONLY) |
| `TRADEPILOT_API_KEY` | set |
| Scanner config | defaults: `batch_size` 25, `loop_interval_seconds` 60, `max_memory_mb` 2048, `hidden_symbol_history` false |
| Market Watch | only the symbols to analyse |

## 11. Safe start (after review; nothing here was run against the user's services)

**Before starting, two warnings:**
- Every backend instance runs the platform's own MT5 poller. Two backends (the existing one on :8000 and a new one) double the polling load on one terminal. Whether to replace the stale :8000 backend is your decision; this programme did not stop it.
- Until Phase 8 passes on a dedicated terminal, run the scanner against the shared terminal only in bounded form (`--max-batches`), with only the intended symbols in Market Watch. Hidden symbols receive no requests.

In PowerShell:

```powershell
$PY = "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe"
$WT = "C:\Users\Athul T V\TradePilot-AI-worktrees\elliott-wave-intelligence"

# 1. Backend (analysis only). Use a port other than 8000 while the existing backend runs.
Set-Location "$WT\backend"
$env:TRADEPILOT_API_KEY = "<your long random key>"
$env:TRADEPILOT_MT5_SERVER_TZ = "<broker zone, e.g. Europe/Athens>"   # omit if unknown -> UNKNOWN_OFFSET
Remove-Item Env:TRADEPILOT_EXECUTION_MODE -ErrorAction SilentlyContinue
& $PY -m uvicorn main:app --host 127.0.0.1 --port 8001

# 2. Scanner in its own process (second window; set the same variables), bounded first:
Set-Location "$WT\backend"
& $PY -m services.elliott_wave.run_scanner --max-batches 2
#    then, if healthy:  & $PY -m services.elliott_wave.run_scanner

# 3. Frontend (third window), pointing at the new backend port:
Set-Location "$WT\frontend-vite"
$env:VITE_API_BASE_URL = "http://127.0.0.1:8001"
npm.cmd run dev -- --port 3001
```

Port 3001 is already an allowed CORS and WebSocket origin. A backend started from the worktree uses the worktree's own `data\` folder (`elliott-wave-intelligence\data\*.db`), **not** the production `TradePilot-AI\data\tradepilot.db`. Its Elliott store is migrated additively to schema v2 on first start. Check `GET /api/v1/elliott-wave/status`: `mode = ANALYSIS_ONLY`, `mt5.isolation.state = READY`, and `broker_clock.mode` is as configured.

## 12. Safe shutdown and rollback

- **Shutdown:** press Ctrl+C in the scanner window. It sets the stop flag, finishes the current symbol, keeps the checkpoint and closes the MT5 worker. Then Ctrl+C in the uvicorn and Vite windows. An interrupted scan resumes from its checkpoint; a crashed scanner's lease expires after 900 s.
- **Rollback:**
  - Everything is local commits on the feature branch, and master is unchanged. `git switch master` returns to the previous code.
  - The Elliott store is a separate file (`data/elliott_wave.db`). Its v2 migration is additive, so older code ignores the new columns and table.
  - To disable the module without a code change, set `TRADEPILOT_ELLIOTT_WAVE=0`.
  - The isolated gateway can be bypassed with `TRADEPILOT_ELLIOTT_MT5_ISOLATION=shared`. This is **not recommended**, because it restores the in-process blocking calls.

## 13. Confirmations

- **No orders** were placed, modified or closed. `order_send` was never called. LIVE_AUTO was never enabled. No terminal, account, Algo Trading or Market Watch setting was changed. **No MT5 terminal was contacted in this programme.**
- Production DB SHA-256 `dc650af8cc7ac796a4fdfd0173a72131ad5f82a194089fd465bfe8408923378f`, unchanged.
- `master` = `08b0754`, unchanged. Locked worktree untouched. No push, merge or deploy. The user's backend (:8000) and Vite (:3000) were not stopped or restarted.
- Rulebook 1.0.0 is byte-identical (`fd09f92d…`). Rulebook 1.1.0 remains `DESIGN_FOR_REVIEW` (`ecf79c04…`).
