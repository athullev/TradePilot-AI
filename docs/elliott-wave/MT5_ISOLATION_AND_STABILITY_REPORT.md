# MT5 Isolation and Stability Report (Phase 1)

**Base:** `63c0ff0`. **Status:** code-level and isolated tests PASS. **Real-terminal validation:** BLOCKED (see Phase 8 and the last section).

## 1. Root causes of the 2026-12-25 stalls

| # | Cause | Evidence |
|---|---|---|
| R1 | The scanner requested history for symbols **outside Market Watch**. It checked visibility only *after* a failed request. `copy_rates_from_pos` on such a symbol makes the terminal download server history first, and that blocked a terminal shared with the trading app. | `scanner._scan_symbol` (before this phase). Stalls coincided with US500/EURNZD/AAPL W1/D1 requests on non-visible symbols (fetches of 9.9 s and more). |
| R2 | Elliott calls ran **inside the backend process** through the host's `MT5Gateway`, with the same lock and no timeout. A blocking call held that lock, and a Python-level timeout cannot cancel a running MetaTrader5 call. | `mt5_port.gateway` → `services.mt5_gateway.gateway` |
| R3 | No throttling and no circuit breaker. A failing terminal would be hit again on the next symbol straight away. | `scanner.run_batch` |
| R4 | `run_batch` **waited** on an in-process lock. An API-triggered batch during a background batch blocked a request thread. There was no cross-process exclusion. | `with self._busy:` |

## 2. Implementation

| Requirement | Implementation | File |
|---|---|---|
| Controlled access layer, genuine isolation | `IsolatedMT5Gateway` runs every Elliott terminal call in one dedicated **worker process** (spawn), which talks to the backend over a pipe | `mt5_isolation.py` (new) |
| Bounded execution / safe timeout | After `call_timeout` (default 10 s, `TRADEPILOT_ELLIOTT_MT5_CALL_TIMEOUT`) the call is abandoned and the **worker process is killed**. That closes its IPC connection, so nothing keeps running in the backend. | same |
| Serialized access | One request at a time per gateway (lock). Never overlapping inside the terminal (tested). | same |
| Throttling | At least `min_interval` between request starts (default 0.05 s, `TRADEPILOT_ELLIOTT_MT5_MIN_INTERVAL`) | same |
| Backoff and retry limits | Circuit breaker: after a timeout or crash, calls are refused immediately (`CIRCUIT_OPEN`) for 5 s, doubling to 300 s. It resets on the first success. Timeouts are **never** retried. Worker-side exceptions are retried at most once. | same |
| Market Watch restriction | `ScannerConfig.hidden_symbol_history=False` (default). Before any history request the scanner probes `symbol_info(...).visible`, which is cheap and starts no download. Hidden symbols become `SELECTION_REQUIRED` with **no history request**. `symbol_select` stays disabled. | `scanner.py`, `mt5_port.symbol_visible` |
| Missing-history detection | Empty or None history → `WAITING_FOR_HISTORY` with per-stream exponential back-off (60 s × 2^n, capped at 1 h). Unknown symbol → `NOT_FOUND`/`UNAVAILABLE`. Unchanged and re-tested through the worker. | `scanner.py` |
| Scanner job locking | `run_batch` returns `busy` immediately if a batch is running in this process (non-blocking lock) **or** in another process (atomic SQLite lease `lease:scanner`, `BEGIN IMMEDIATE`, TTL 900 s, renewed per symbol, taken over after expiry). | `scanner.py`, `store.acquire_lease/release_lease` |
| Terminal back-off inside a batch | A `CALL_TIMEOUT`, `CIRCUIT_OPEN` or worker crash stops the batch. The symbol stays at the cursor (checkpoint), the stream becomes `WAITING_FOR_HISTORY`, progress shows `BACKOFF`, and one deduplicated DATA_HEALTH alert "MT5 access paused" is raised. | `scanner.py` |
| Safe reconnection | A fresh worker starts lazily on the first call after the back-off expires | `mt5_isolation.py` |
| Backend health isolation | The host `MT5Gateway` lock is never taken by Elliott. `GET /api/v1/elliott-wave/status` uses `call_nowait` and returns `BUSY` with the last known state instead of queueing behind a hung call. | `mt5_port.status` |
| Shutdown | `reset_scanner()`, which the existing application shutdown already calls, now also stops the worker. `close()` is idempotent and takes under 6 s. | `scanner.py` |
| Read-only, enforced twice | The port allowlist is unchanged. The worker refuses names outside its allowlist and replaces MetaTrader5 order, position, account, history-deal, login and market-book functions with tripwires before attaching. | `mt5_isolation.py` |
| Test safety | The real worker **refuses to start inside a pytest process** (`TEST_GUARD`), so no test can attach to the terminal | same |

### Terminal attachment (design decision)

The worker calls `MetaTrader5.initialize()` **with no login, password or server**. This attaches to the terminal the user already started and logged in. Account and terminal settings are never changed. `shutdown()` closes only the worker's own connection.

The earlier rule was "this port never initializes". It still holds for the port. The worker needs its own connection because it is a separate process, and that separation is the only way to hard-cancel a blocking call.

Legacy mode, `TRADEPILOT_ELLIOTT_MT5_ISOLATION=shared`, restores the in-process host gateway. It is not recommended.

### Hard-cancellation limitation (stated explicitly)

Killing the worker releases the backend: no Python thread and no lock stays blocked. It **cannot cancel work the terminal itself has started**, for example a server history download. The terminal may stay busy for a while after the kill. The 2026-12-25 watchdog kills recovered the user's app in about 5 s.

The real mitigation is therefore R1: hidden-symbol history is never requested. The circuit breaker then keeps Elliott away from the terminal while it recovers.

## 3. Tests (SYNTHETIC, isolated worker process with a fake backend)

Command: `python -m pytest tests/elliott_wave/test_mt5_isolation.py -q -p no:cacheprovider`. **14 passed, exit 0, 31.9 s.**

| Scenario | Test |
|---|---|
| Real backend can never start in tests | `test_real_backend_never_starts_in_tests` |
| Default port uses the isolated gateway, never the host gateway | `test_default_port_uses_isolated_gateway_not_host_gateway` |
| Slow calls | `test_normal_and_slow_calls_answer` |
| Hung call: bounded, worker killed, circuit open, recovery | `test_hung_call_is_bounded_worker_killed_circuit_opens_then_recovers` |
| Retry storm (50 calls during an open circuit: 0 new workers) and back-off doubling | `test_retry_storm_is_refused_and_backoff_grows` |
| Worker crash or disconnection | `test_worker_crash_is_isolated_and_recovers` |
| Order functions refused even if the port is bypassed | `test_worker_refuses_order_functions_even_if_port_is_bypassed` |
| Concurrent requests serialized and throttled (4 threads × 3 calls) | `test_concurrent_requests_are_serialized_and_throttled` |
| Invalid symbol, missing history | `test_invalid_symbol_and_missing_history_are_reported_not_raised` |
| API status during a stall (returns BUSY in under 0.5 s) | `test_status_never_queues_behind_a_hung_call` |
| Hidden symbols: zero history requests | `test_hidden_symbols_get_no_history_request` |
| Stall inside a batch: stop, checkpoint, alert, open-circuit batch, resume same run | `test_stall_stops_batch_keeps_checkpoint_and_resumes` |
| Job lock and cross-process lease (busy, expiry takeover, in-process) | `test_scanner_job_lock_and_cross_process_lease` |
| Shutdown | `test_shutdown_stops_worker_and_is_idempotent` |

**Existing tests:** the two fixtures whose fakes keep every symbol outside Market Watch (`test_integration.py`, `test_data_revisions.py`) now set `hidden_symbol_history=True` explicitly. They test states, quarantine and the API, not visibility. No assertion was changed.

**Full repository suite:** `python -m pytest -q -p no:cacheprovider` → **1502 passed, 0 failed, 0 skipped. Exit 0.**

## 4. Not validated here

- **Behaviour against the real shared terminal.** I did not run it: you asked for no stress testing of the shared terminal, and Phase 8 has no dedicated terminal. Isolated tests prove the backend-side bounds. They cannot reproduce a terminal-side stall.
- **Whether a second IPC client** (the worker) has any measurable effect on the host application's poller. The 2026-12-25 harness also used separate clients without trouble except during history downloads. A dedicated terminal removes the question.
