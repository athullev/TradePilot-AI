# BITCOIN (Alpari MT5 Demo) Live-Data Integration: Implementation Report

**Branch:** `feature/elliott-wave-intelligence` (base `940caa2`). **Master:** `08b0754`, unchanged. **Date:** 2026-12-25.
**Status:** implementation and automated tests complete. **The live probe has NOT been run** (awaiting operator approval). No MT5 terminal was contacted.

## 1. Symbol support

- The existing classifier already puts `BITCOIN` in **CRYPTO**: the name matches `bitcoin` in `CATEGORY_RULES`, whatever the path. Alpari's CFD calc mode (2) is not an exchange mode, so it cannot override that.
- The Elliott module keys everything on the **exact broker symbol**, so no internal mapping is needed and none was added. The probe reports `broker_symbol = internal_key = "BITCOIN"`.
- `BITCOIN` is **not** in `instruments.CFD_BROKER_SYMBOLS`; adding it would enrol it in the platform quote poller and the execution path. The NASDAQ/US30 mapping is pinned by a test.

## 2. Crypto session-aware gaps (`session_gaps.py`)

For `CRYPTO` only, `quality_report(..., category=...)` replaces the Saturday/Sunday closure rule:

| Class | Rule | Counted as |
|---|---|---|
| `SCHEDULED_BREAK` | Every missing bar is in a slot covered by a declared, source-labelled `SessionSchedule`, or empty in every observed week (≥ 3 weeks). | `scheduled_breaks` |
| `MISSING_BARS` | Any missing bar is in a slot that normally trades (present in ≥ 50 % of ≥ 3 weeks). | `gaps` |
| `UNVERIFIED` | Insufficient or irregular evidence. | `unverified_gaps` (neither a closure nor missing) |

For crypto, `weekend_closures` is `None`, and `session_evidence` lists the recurring break slots for an operator to verify against Alpari's contract specification. Non-crypto output is unchanged byte for byte, so existing snapshot hashes are unaffected. The scanner passes the instrument category.

**Limitation:** with a daylight-saving broker clock converted to UTC, intraday slots shift by one hour between seasons. Their gaps then become `UNVERIFIED`, which is conservative.

## 3. Read-only probe (`live_probe.py`)

Gates, in order: operator flag `--i-confirm-read-only-probe`; bounds (1 symbol; M15/H1/H4/D1; ≤ 1000 bars; ≤ 30 tick samples); **exactly one running `terminal64.exe`**, checked before any worker exists, so nothing can launch a terminal; the terminal is attached and `connected`; `trade_allowed` is False; the symbol is already visible in Market Watch.

Then it:
1. Samples ticks. **Live only if `time_msc` advances** between reads.
2. Measures the broker offset from at least 2 agreeing fresh arrivals (server time minus host UTC, rounded to 30 min, residual ≤ 120 s). Otherwise the offset is `UNDETERMINED` and times stay on the server clock.
3. Reads bounded bars and runs the existing integrity and freshness checks.
4. Runs the existing engine **in memory**.
5. Derives alerts with the pure functions only. Nothing is emitted, stored or delivered.

No environment variable is changed; the measured clock is passed in memory. Errors are redacted by `classify_error`. No account details are read.

Read-only protection layers that still apply: the port allowlist, the worker tripwires, and the static AST boundary test, which covers the new modules automatically. New tests also check the terminal-call log, the forbidden calls, and that no database is created.

## 4. Tests

| Suite | Result |
|---|---|
| New `tests/elliott_wave/test_bitcoin_live_probe.py` | **50 passed** |
| Elliott suite | 720 passed, 1 failed (`test_concurrent_requests_are_serialized_and_throttled`, a cross-process timing assertion in unchanged code; passed 3/3 when rerun alone and in the full run) |
| Full repository | **1643 passed**, 0 failed |

## 5. Safety confirmations

No order, position, account or login call exists in the new code. No terminal was contacted. Production DB SHA-256 `dc650af8…923378f`, unchanged. Master and the locked worktree are untouched. No push, merge, reset or rebase.

## 6. Remaining blockers before live validation

1. **Operator approval to run the probe.** The terminal is shared with the :8000 backend, and the readiness report requires a dedicated read-only terminal for live validation.
2. Alpari's broker UTC offset and DST rule are unverified. The probe measures only the current offset.
3. Alpari BITCOIN session breaks are unverified. Compare the probe's `recurring_break_slots` with the contract specification, then declare a `SessionSchedule`.
4. H1/H4/D1 give data availability and integrity, not live-candle advancement (that needs `controlled_validation` on M1/M5/M15).

Run command, after approval:

```powershell
Set-Location "C:\Users\Athul T V\TradePilot-AI-worktrees\elliott-wave-intelligence\backend"
& "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe" -m services.elliott_wave.live_probe `
    --symbol BITCOIN --timeframes H1,H4,D1 --i-confirm-read-only-probe --out live_probe_report.json
```
