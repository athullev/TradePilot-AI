# Scanner Validation and Performance Report (Gate 9)

**This report does not claim support for the full 13,040-symbol universe. It was not tested.** See section 4.

## 1. Measured workloads

| Workload | Data | Result |
|---|---|---|
| Real `Scanner.run_full()`, isolated QA store (`qa_populate.py`) | Genuine MT5 bars captured once; 13 symbols × D1/H4/H1/M15 = 52 streams | 34.96 s wall, 30.55 s CPU. 2.69 s per symbol, about 0.67 s per stream, excluding terminal I/O. Coverage 100%, 0 errors. |
| Engine only, 102 genuine 600-bar streams (`rm_offline.py`) | M1–W1 | median 375 ms, p95 464 ms, max 493 ms per stream. 70.9 s CPU. |
| Live direct port, read and analyse (`rm_validate.py`) | 79 live streams | 80–788 ms analysis per stream. Stopped by the shared-terminal incident. |
| Terminal history fetch (600 + 1,000 bars) | 102 streams | median 9 ms, p95 76 ms, max 0.40 s for Market-Watch and recently loaded symbols. **Symbols outside Market Watch: up to 2.1 s (AAPL D1) and 9.9 s (US500 D1), and stalls that froze the shared terminal** (see `REAL_MARKET_VALIDATION_REPORT.md` section 2). |

Memory could not be measured. `psutil` is not installed, I did not install it, and my ctypes probe returned 0. **Memory is NOT measured.**

## 2. Restart and interruption recovery

I interrupted a run after one batch (batch_size 3, 13 symbols) and started a new `Scanner` instance, simulating a process restart. It resumed the same run id, with the cursor moving from 3 to 6.

## 3. States and coverage

- Every symbol and timeframe is listed with a state and reason. None was skipped silently.
- On the holiday all 13 symbols showed `NO_LIVE_QUOTE` at symbol level (quotes too old), while their streams were analysed from completed history.
- History quarantine on revised bars and contradictory duplicates was added this phase (spec C5). It is tested with a fake terminal.

## 4. Extrapolation (NOT measured)

**Engine CPU only:** 13,040 symbols × 3 timeframes × about 0.6 s ≈ 6.5 CPU-hours per full pass on one core.

This excludes terminal I/O. Terminal I/O is the binding constraint: most of the universe is equities and ETFs outside Market Watch, and requesting their history stalled the shared terminal.

**Required before universe-scale scanning:**
- per-call timeouts and throttling in the port;
- or a dedicated terminal instance for scanning;
- then a measured soak test.

## 5. Commands

All scripts are in `C:\Users\Athul T V\AppData\Local\Temp\claude\s\289179403691\scratchpad\`.

| Command | Exit | Output |
|---|---|---|
| `python qa_populate.py` | 0 | `qa_populate.json` |
| `python -u rm_offline.py` | 0 | `rm_offline.json` |
