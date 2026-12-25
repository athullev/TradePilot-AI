# Controlled Real-Market Validation Report (Phase 8)

**Status: BLOCKED. Live-terminal validation was NOT performed.**
**Date:** 2026-12-25 (Friday, Christmas Day; major FX, metals and index markets closed).

## 1. Gate decision

| Precondition (from the programme) | Status |
|---|---|
| Phase 1 passed (isolation and stability) | Met at code level (`e2dce1e`; 14 isolation tests). **Not validated against a real terminal**, for the reasons below. |
| A **dedicated** read-only MT5 terminal is available, verified unable to execute trades | **Not available.** The only terminal on this machine is the user's **shared** terminal (build 6416, demo account, **Algo Trading enabled**). It is not dedicated and is able to trade. |
| The market is open, so advancing candles can be observed | **No.** It is a market holiday. "A holiday or closed market must not count as a live-candle test." |

Per the programme, *"Otherwise, prepare the validation plan and mark terminal validation blocked pending a safe environment."* That is what this report does.

- No request of any kind was sent to the shared terminal in this phase.
- No terminal setting, Algo Trading state, account permission, Market Watch content or running service was changed.

## 2. Earlier genuine-data evidence (not live-candle evidence)

The previous validation phase made a bounded read-only fetch from the shared terminal: 13 symbols, 102 streams of genuine history. That fetch stalled the terminal twice (8–15 s `/health` hangs) and directly motivated Phase 1. The cached bars support:

- offline integrity checks;
- engine invariants: 0 violations;
- replay with no look-ahead: 160 cuts, 0 leaks;
- the Phase 2 alert re-measurement;
- the Phase 4 benchmarks.

They are **historical, completed bars from a closed market**. They prove nothing about live-candle advancement, broker-clock correctness in live operation, or real-time alert latency, and are not reported as such.

## 3. Prepared procedure (tool committed, tested, not run)

**Tool:** `backend/services/elliott_wave/controlled_validation.py`. Tests: `tests/elliott_wave/test_controlled_validation.py` (11 passed, stub port only).

It **refuses before any market-data request** unless all of the following hold:
1. The operator passes `--i-confirm-dedicated-read-only-terminal`.
2. `terminal_info().trade_allowed` is **False**, meaning Algo Trading is disabled. The tool never changes this. `trade_allowed` and `tradeapi_disabled` are now reported read-only in `/status`.
3. The broker clock is configured (`TRADEPILOT_MT5_SERVER_TZ` or `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS`).
4. Bounds are respected: ≤ 10 symbols, ≤ 3 timeframes from M1/M5/M15, ≤ 60 min, poll interval ≥ 30 s.
5. Every symbol is already in Market Watch. Hidden symbols are skipped and never selected.

All access goes through the Phase 1 isolated gateway: hard timeout, serialized, throttled, circuit breaker, order and account functions tripwired.

**Verdicts per stream:**

| Verdict | Condition |
|---|---|
| `LIVE_CANDLE_VERIFIED` | ≥ 2 completed-bar advances observed, each within one poll interval plus 30 s of the bar's converted close, with freshness `LIVE` |
| `NOT_A_LIVE_TEST` | The quote never advanced (closed market, holiday, no ticks). **Never a pass.** |
| `NOT_VERIFIED` | Advances missing, late, or not LIVE |

**Operator procedure (dedicated terminal only):**
1. Install a **second** MT5 terminal in its own folder, logged in with an **investor (read-only) password**. Disable Algo Trading. Add 3–5 liquid symbols to Market Watch (e.g. EURUSD, XAUUSD, US500).
2. Establish the broker time zone from the broker's documentation or the terminal's server time, and set `TRADEPILOT_MT5_SERVER_TZ`, e.g. `Europe/Athens` for EET/EEST brokers.
3. On a weekday during liquid hours, from `backend\`:
   `..\backend\.venv\Scripts\python.exe -m services.elliott_wave.controlled_validation --symbols EURUSD,XAUUSD,US500 --timeframes M1,M5 --minutes 20 --i-confirm-dedicated-read-only-terminal --out validation.json`
4. Acceptance: every visible stream is `LIVE_CANDLE_VERIFIED`; call latency p95 < 1 s; no timeouts. Then run one bounded scanner pass (`python -m services.elliott_wave.run_scanner --max-batches 1`) against the same dedicated terminal, and confirm alerts, freshness and quarantine states in the UI.

**Note:** the `MetaTrader5` Python package attaches to whichever terminal it finds. With two terminals installed, the dedicated terminal's path must be targeted explicitly. This needs a small, separately reviewed change, because `initialize()` is currently called with no arguments (attach-only, no credentials). It is a **prerequisite** and is not implemented here: choosing the terminal path is an operator decision.

## 4. Result

| Check | Result |
|---|---|
| Live advancing candle | **BLOCKED** (no dedicated terminal; market holiday) |
| Broker clock in live operation | **BLOCKED** (time zone not configured; requires the operator's broker information) |
| Real-time alert latency | **BLOCKED** |
| Shared-terminal stability under the Phase 1 gateway | **Not tested.** Running it would be an uncontrolled test on the user's shared terminal, which is prohibited. |
| Orders placed | **None.** No order, position or account call exists on the Elliott path (`test_read_only_boundary.py`). |
