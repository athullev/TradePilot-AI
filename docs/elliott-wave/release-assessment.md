# Elliott Wave Intelligence: release assessment (M13)

**Verdict:** the feature works as an ANALYSIS_ONLY research tool on this branch. It is **not**
released, merged or deployed. Trading stays disabled; this feature contains no order path at all.

## Verification (run on 2026-12-25)

| Check | Command | Result |
|---|---|---|
| Backend full suite | `python -m pytest -q -p no:cacheprovider` (repo root, backend venv) | **1113 passed**, 0 failed, 0 skipped, exit 0 (baseline 920; 193 new Elliott tests) |
| Elliott tests only | `python -m pytest -q tests/elliott_wave` | 193 passed |
| Frontend unit tests | `npm test` | 42 passed (baseline 37; 5 new) |
| Type check | `npm run lint` | exit 0 |
| Production build | `npm run build` | exit 0; Vite warns about a chunk over 500 kB |
| Production DB fingerprint | `sha256sum data/tradepilot.db` | `dc650af8…923378f`, unchanged from M0 |
| Main checkout | `git status` in `TradePilot-AI` | unchanged (`master`; only pre-existing untracked `.claude/`) |
| Locked worktree | `.claude/worktrees/fix-test-isolation-and-indentation` | not touched |

## Real MT5 compatibility evidence (read-only probe)

The probe used MetaTrader5 package 5.0.6231 against the already-running terminal, build 6416.

- **Connection:** the probe attached by explicit terminal path. It passed no credentials, read no
  account data and called no `symbol_select`. It shut down its own connection afterwards.
- **Timeframes:** all nine constants (MN1, W1, D1, H4, H1, M30, M15, M5, M1) are exposed by the
  package and match the documented values.
- **Discovery:** `symbols_get()` returned 13,087 symbols in 0.95 s, equal to `symbols_total()`,
  so it is non-lossy. Only 18 are in Market Watch, and the full universe was still discovered.
- **Categories:** FX 126, metals 14, indices 26, equities 7,158, ETFs 5,763. These come from path
  and calculation-mode metadata.
- **History and analysis:** AUDUSD, EURUSD and GBPUSD were each fetched with 600 bars on D1 and H1.
  - Fetch time was 0.06–0.6 s; the first cold D1 fetch took 4.6 s.
  - Analysis took 0.46–0.77 s per stream.
  - Both profiles returned VIABLE counts.
  - Time basis was `BROKER_SERVER_CLOCK`, because no UTC offset is configured.
- **Calls made:** only `terminal_info`, `symbols_total`, `symbols_get`, `copy_rates_from_pos` and
  `symbol_info_tick`.
- **Follow-up fix:** D1 weekend closures were being counted as gaps. They are now reported
  separately as `weekend_closures`, with a test.

The full application was not run against the real terminal. The existing market-data poller
calls `mt5.initialize()` and `symbol_select` for its own symbols. That is pre-existing behaviour,
but it changes Market Watch, so it was not triggered without the operator present. API behaviour
was verified end to end with FastAPI's TestClient against FakeMT5.

## Capacity (SYNTHETIC benchmark, compute only, single thread)

Command: `python scripts/elliott_wave_benchmark.py --streams 10 --bars 300 600 1200`

| Bars per stream | Mean | p95 | Projected pass, 13,087 symbols × 3 timeframes |
|---|---|---|---|
| 300 | 0.41 s | 0.52 s | ~4.4 h |
| 600 | 0.49 s | 0.55 s | ~5.3 h |
| 1200 | 0.67 s | 0.78 s | ~7.3 h |

These figures exclude MT5 fetch and persistence time. A whole-universe pass is a multi-hour
background job, which is why the scanner is opt-in and supports include, exclude and category
filters, priorities and incremental rescans.

## Gate accounting

| Gate | State | Evidence or gap |
|---|---|---|
| M0 baseline and isolation | Pass | Baselines recorded; disposable test DB proven |
| M1 source reconciliation | Pass, with limitation | Text-level check only; diagrams not rendered |
| M2 design | Pass | `M0-M2-review.md` |
| M3–M6 core and patterns | Pass | 63 tests; all 28 templates and 39 gates typed; rulebook consistency check returns no differences |
| M7–M8 measurements, ranking, trajectories | Pass | D3, D5 and D6 worked examples; as-of and determinism tests |
| M9–M10 setups and sizing | Pass | D7/D8 fixture reproduced exactly |
| M11 replay | Partial | OHLC mode, F-T14 case, F-T16 metrics and walk-forward are implemented. Tick mode and a real held-out evaluation are **not** done. |
| M12 integration | Pass | Store, port, scanner, alerts, API, UI; 46 integration cases |
| M13 release assessment | Pass, with limitations | This document |

## Known limitations

1. **Diagrams:** PDF drawings were not verified at diagram level because no image rasterizer was
   available. Rule text and page references were verified.
2. **Child structure depth:** only depth 1 is checked, from the next finer detector scale. Deeper
   nested proof is reported as PENDING or UNCERTAIN rather than assumed.
3. **Evidence scores** are D6 diagnostics, not probabilities. There is no calibration release.
4. **Time:** horizons are in bar counts. Calendar windows are approximate, and sessions and
   holidays are not modelled.
5. **Broker clock:** without `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS`, all times are on the broker
   server clock and are labelled that way.
6. **Replay:** tick-mode replay, real-data walk-forward results, expert-label agreement and
   trading performance are not produced. None are claimed.
7. **Alert delivery:** only in-app delivery, through the existing notification service and its
   WebSocket. Email, Telegram and push are reported as "not configured".
8. **Lifecycle states:** AMBIGUOUS and UNMAPPED are reserved for explicit symbol mappings, which do
   not exist yet. Similar names are reported as alias conflicts and never merged.
9. **Throughput:** a whole-universe pass takes hours. Analysis runs on one thread and is
   serialized through the shared MT5 lock.
10. **UI:** checked by type-check, unit tests and production build. It has not been visually
    reviewed in a browser against live data.
11. **Bundle size:** the frontend bundle is over 500 kB. Vite warns about it, and the build still
    succeeds.
