# Scanner Scalability and Performance Report (Phase 4)

**Base:** `866383a` (Phase 3). **Status:** PASS (offline, measured). **No benchmark touched the MT5 terminal.**

**Method:**
- Genuine MT5 bars captured read-only on 2026-12-25 (13 symbols × D1/H4/H1/M15) are served by an in-memory fake terminal under replicated synthetic names.
- They pass through the **real** `ReadOnlyMT5Port`, `Scanner`, engine and store, against scratch databases.
- Harness: scratchpad `bench_scale.py` and `bench_separate.py`. 12-CPU Windows machine, shared with the user's running applications.
- Timings vary by roughly ±40% between runs with machine load. A first 4× pass took 157 s in one run and 303 s in another with the same code path.

## 1. Root causes found (profiled)

| # | Finding | Evidence | Fix |
|---|---|---|---|
| S1 | **API reads blocked behind scanner writes.** `store.connect()` held a process-wide lock for every call, reads included, and the DB was not in WAL mode. | API read p95 888 ms, max 1.05 s during a scan | WAL. New lock-free `store.read()` with `PRAGMA query_only` for all read paths. The feed's expiry write is throttled and never waits for a writer; past-lifetime alerts are filtered out of reads meanwhile. |
| S2 | **Incremental pass superlinear.** The previous snapshot was loaded twice per stream, and bar conversion called numpy `.item()` per field (about 1M calls). | 4× symbols → 8× time (12.6 → 6.6 streams/s) | Load once and reuse; one `tolist()` per array; per-path cache for the isolation check |
| S3 | **Queue built with one query per instrument** | 13,040 queries per new run | 2 queries in total |
| S4 | **Hidden symbols processed every pass.** About 7 store connections each, plus a per-symbol `symbol_info` probe. | ~8 hidden symbols/s | Discovery metadata (refreshed every pass) marks them hidden **without a terminal call**. One transaction per hidden symbol. After that they **leave the queue** until discovery reports them in Market Watch, then they are due immediately. |
| S5 | **Discovery eligibility:** 2 store connections per symbol | `discover` 250.6 s for 13,040 instruments | One read plus one bulk write transaction; unchanged states are not rewritten |
| S6 | **GIL contention:** the scanner runs in the API process | In-process API read p95 ~0.4–0.5 s during first-pass analysis, even after S1 | New `python -m services.elliott_wave.run_scanner` runs the scanner in its own process. The SQLite lease keeps it single-instance. |

**Also added:**
- **Market Watch-first ordering** of the queue.
- **Memory guard** `max_memory_mb` (default 2048). A batch stops with state `MEMORY_LIMIT` and keeps its checkpoint.
- **Per-batch metrics** in `progress.last_batch`: symbols/s, p50, p95 and max per symbol, errors, error rate, working set.
- **Freshness fix:** the quote-current window is the scanner's existing rule (3 × the fastest scanned timeframe) on every timeframe. Before this, D1 streams were labelled FRESH with a 12.8-hour-old holiday quote.

## 2. Measured results (offline; genuine bars, fake terminal)

### Progressive sizes (all visible; 4 timeframes)

| Size | Pass | Wall | CPU | Streams | Streams/s | Per-symbol p50 / max | Errors | Peak working set | API read p50 / p95 / max (in-process) |
|---|---|---|---|---|---|---|---|---|---|
| 13 symbols | first | 88.9 s | 82.7 s | 52 | 0.59 | 6.9 / 8.3 s | 0 | 116 MB | 108 / 519 / 712 ms |
| 13 | incremental | 5.6 s | 5.0 s | 52 | **9.4** | 0.38 / 0.43 s | 0 | 118 MB | 51 / 73 / 106 ms |
| 52 symbols | first | 302.8 s | 279.4 s | 208 | 0.69 | 7.0 / 8.4 s | 0 | 120 MB | 109 / 541 / 1050 ms |
| 52 | incremental | 23.0 s | 21.0 s | 208 | **9.1** | 0.40 / 0.54 s | 0 | 96 MB | 85 / 146 / 220 ms |

- After S2, incremental throughput is flat with size: 9.4 → 9.1 streams/s, against 12.6 → 6.6 before.
- First-pass analysis is **CPU-bound**: about 1.3–1.7 CPU-s per stream, with CPU ≈ wall.
- Terminal calls per pass = symbols × (1 quote + 4 rates), e.g. 65 for 13 symbols.
- Memory stays flat at ~100–120 MB. Bars are held for one symbol at a time.

### Full broker-sized universe (13,040 instruments; 44 visible, 12,996 hidden)

| Measure | Before S5 | After S5 |
|---|---|---|
| Discovery (13,040 instruments) | **250.6 s** | **1.86 s** |
| Queue build | 0.34 s | 0.38 s |
| First full pass | 748.8 s wall, including a second discovery | 792.4 s wall |
| Terminal calls in the first pass | **220** = 44 visible × 5. **Hidden symbols: 0 calls.** | **220**; hidden: 0 |
| Queue after the pass | 44 due (all hidden skipped), 0.99 s | 44 due, 0.71 s |
| Second pass | 61.6 s; 220 terminal calls | **9.6 s**; 220 terminal calls |
| Errors | 0 | 0 |
| Peak working set | 194 MB | 190 MB |
| API read p50 / p95 / max (in-process) | 49 / 207 / 731 ms | 48 / 363 / 896 ms (first pass); 36 / 226 / 297 ms (second) |

The first full pass is about 5 min of analysis for the 44 visible symbols (176 streams) plus a **one-time** recording of 12,996 hidden symbols. That recording runs at ~28/s, one durable transaction each, and is bound by fsync. Later passes skip hidden symbols entirely. Wall-clock differences between runs of the same code are machine load (see Method).

### API isolation (scanner in a separate process; 13-symbol first pass)

| | p50 | p95 | max | Errors |
|---|---|---|---|---|
| Scanner **in** the API process (13-symbol first pass) | 108 ms | 519 ms | 712 ms | 0 |
| Scanner in a **separate** process | **20 ms** | **56 ms** | 791 ms (one outlier) | 0 |

### Checkpoint recovery

- An interrupted run was resumed by a new scanner instance, equivalent to a process restart: same `run_id`, cursor 5 → 10.
- The resumed batch took 15.3 s, which is analysis time; resuming itself is immediate.
- A crashed holder's lease expires after `lease_ttl_seconds` (900 s). Phase 1 tests cover the lease and the stall checkpoint.

## 3. Extrapolated (NOT measured)

- For the user's universe of **44 visible symbols × 4 timeframes = 176 streams**: first pass ≈ 176 × 1.3–1.7 CPU-s ≈ **4–5 min**. Incremental passes ≈ 176 / 9 ≈ **20 s** of CPU, dominated by snapshot reads.
- Every pass costs **220 MT5 calls**. At the Phase 1 throttle (`min_interval` 0.05 s) that is ≥ 11 s of serialized terminal access, well under the 60 s loop interval.
- Hidden symbols cost 0 terminal calls and, after their first recording, 0 store writes per pass.
- **A scan of all 13,087 symbols' history against the shared terminal was not performed and is not recommended.** It would require selecting every symbol into Market Watch, which forces server downloads; that is the documented stall cause.

## 4. Tests

`tests/elliott_wave/test_scanner_scalability.py`: **12 passed.**
- Hidden symbols make no terminal calls, and visible ones go first.
- The queue is built with a constant number of queries.
- The memory limit pauses and resumes from the same checkpoint.
- Batch metrics are produced, and one failing symbol does not stop the batch.
- The memory probe works.
- API reads don't wait for the writer lock.
- The read connection refuses writes.
- Past-lifetime alerts are hidden before the expiry write.
- A D1 stream is not FRESH with an old quote.
- The standalone runner respects its batch bound.
- A hidden symbol is recorded once, then leaves the queue until it becomes visible.
- Discovery's store transactions do not grow with the universe.

## 5. Recommended configuration

- Keep `TRADEPILOT_ELLIOTT_SCANNER=0` (default) in the API process.
- Run `python -m services.elliott_wave.run_scanner` as a separate process, with `TRADEPILOT_ELLIOTT_MT5_ISOLATION=process` (default) and the default `hidden_symbol_history=false`.
- Add only the symbols to be analysed to Market Watch, ideally on a dedicated terminal (Phase 8).
- Keep `batch_size` 25, `loop_interval_seconds` ≥ 60 and `max_memory_mb` 2048.
