# Multi-Instrument Crypto Elliott Wave Analysis (Slice 3)

Status: implemented and tested on **synthetic data only**. It has not run against MT5, Alpari or real candles, so nothing here claims real-market validation.

## 1. Architecture

There is **no second Elliott engine.** `services/elliott_wave/crypto_analysis.py` is an adapter. For each eligible instrument and timeframe it:

1. reads completed candles from the Slice 2 store (`crypto_market_data.db`), by instrument ID and timeframe only;
2. checks the data engine's stream status (the quality gate, §4);
3. calls the existing `AnalysisEngine.analyse`, unchanged. Both profiles, the rulebooks and manifests, the validation gates, Fibonacci evidence, degree hierarchy, impulse/diagonal/corrective/triangle validation, disputed handling, ranking, trajectories and explanations are therefore identical to the NASDAQ/US30 path;
4. stores the snapshot, scenario revisions, stream state and events in instrument-keyed tables of the existing Elliott store (`elliott_wave.db`, §5);
5. sends derived alert events through the existing alert pipeline (`alerts.derive_events` / `emit_all`), with the instrument ID added (§6).

| Module | Role |
|---|---|
| `services/elliott_wave/crypto_analysis.py` | `CryptoElliottAnalyzer` (cycle, eligibility, quality gate, window anchoring, higher-timeframe context, deduplication, records, alerts), `mtf_summary`, `scenario_update` |
| `services/elliott_wave/crypto_store.py` | Instrument-keyed persistence (`ew_ci_*`). Reads never create the database file. |
| `services/elliott_wave/run_crypto_analysis.py` | Operator runner, disabled by default (§9) |
| `backend/api_crypto_analysis.py` | Read-only API `/api/v1/crypto/analysis` (§8) |
| `frontend-vite/src/pages/CryptoAnalysisPage.tsx`, `src/lib/api/cryptoAnalysis.ts` | Dashboard views (§10) |

## 2. Flow

```
crypto_registry.db ──(active, eligible, analysis on, visible)──┐
crypto_market_data.db ──(cd_streams status + cd_candles)───────┤
                                                               ▼
                                 CryptoElliottAnalyzer.run_cycle()
                       per instrument: D1 → H4 → H1 → M30 → M15 → M5 → M1
                                                               │
               AnalysisEngine.analyse(StreamKey("CRYPTO", symbol, tf, "BID", instrument_id), ...)
                                                               │
          elliott_wave.db: ew_ci_streams / ew_ci_snapshots / ew_ci_scenarios / ew_ci_events
                           ew_alerts (+instrument_id) → audit trail, outbox (in-app only)
```

One instrument's failure is caught, recorded as `ANALYSIS_ERROR` and never stops the others. The same holds for one timeframe's failure.

## 3. Isolation

- **Key.** The engine's stream key is `StreamKey("CRYPTO", <exact symbol>, <tf>, "BID", <instrument ID>)`. The engine derives the stream ID from that key, and with it every pivot, count and scenario ID. Two instruments with identical symbols in different namespaces, or identical prices, never share an identifier (tested).
- **Candles** are fetched with `candles(instrument_id, timeframe)`. Each row's instrument ID and timeframe are re-checked before analysis.
- **Higher-timeframe context** comes only from the *same* instrument's snapshots (`latest_snapshot(instrument_id, htf, as_of=...)`).
- **Storage** rows are keyed by `(instrument_id, timeframe)`. The legacy symbol-keyed Elliott tables (`ew_streams`, `ew_snapshots`, `ew_scenarios`) are not used.
- **Alerts:** each condition key is re-hashed with the instrument ID, and each alert row carries `instrument_id`.

## 4. Analysis statuses and the data-quality gate

| Data engine stream status | Analysis status | Snapshot | Alerts |
|---|---|---|---|
| none for this timeframe | `DATA_UNAVAILABLE` | previous kept | no |
| `NOT_COLLECTED`, `SELECTION_REQUIRED` | `NOT_ANALYSED` | previous kept | no |
| `NO_DATA`, `ERROR` | `DATA_UNAVAILABLE` (event) | previous kept | no |
| `DEGRADED` with score < 80 | `QUALITY_REJECTED` (event `DATA_QUALITY_REJECTED`) | none | no |
| fewer than 120 stored candles | `INSUFFICIENT_DATA` (event) | none, no wave count | no |
| `STALE`, `STALE_UNCONFIRMED`, `INSUFFICIENT_HISTORY` | `ANALYSED_NOT_ACTIONABLE` | yes | **suppressed** (`ALERTS_SUPPRESSED` event) |
| `HEALTHY`, `RECOVERED`, `MARKET_CLOSED`, `DEGRADED` ≥ 80 | `ANALYSED` | yes | yes |
| engine itself finds too few confirmed pivots | `INSUFFICIENT_DATA` | yes (engine output) | no |
| no new completed candle since last run | `UNCHANGED` | not duplicated | no |

Instrument-level gates come from the registry. An instrument that is inactive, not CONFIRMED/PROBABLE, has analysis disabled, is hidden (`DISCOVERED_NOT_SELECTED`) or has no tick size gets `NOT_ANALYSED` with the reason. Its stored history is kept (`ANALYSIS_STOPPED` event), and analysis resumes on re-addition (`ANALYSIS_RESUMED`).

The engine receives a `quality` dict built from the data engine's stream status, score, freshness and gap counts. Its research-setup logic still requires `clean_ratio == 1`.

## 5. Schema and migration (Elliott store, schema version 3)

The change is additive and non-destructive. It uses the store's existing `CREATE TABLE IF NOT EXISTS` and `MIGRATIONS` mechanisms, and is applied on first connection. A schema-2 file upgrades in place, keeps all rows, and records version 3 in `ew_schema` (tested).

| Table | Key | Content |
|---|---|---|
| `ew_ci_streams` | `(instrument_id, timeframe)` | status, reason, actionable flag, last candle time, knowledge time, window start, latest snapshot ID, analysis digest, data status/score, compact summary |
| `ew_ci_snapshots` | `snapshot_id` (indexed by instrument, timeframe, knowledge time) | full engine snapshot plus the Slice 3 record (`payload.crypto`), analysis digest, status, actionable |
| `ew_ci_scenarios` | `instrument_id:scenario_id:revision:status` | every scenario revision and status change (history) |
| `ew_ci_events` | autoincrement | `ANALYSIS_ERROR`, `DATA_QUALITY_REJECTED`, `DATA_UNAVAILABLE`, `INSUFFICIENT_DATA`, `ALERTS_SUPPRESSED`, `ANALYSIS_STOPPED`, `ANALYSIS_RESUMED`, `SCENARIO_UPDATE` |
| `ew_alerts.instrument_id` | new column (migration) | stable ID of crypto-analysis alerts (NULL for the existing scanner's alerts) |

`SCENARIO_UPDATE` records, per profile: scenarios created and retired, status changes, revisions, and counts newly invalidated together with the breaking rule ID.

No production database is touched. The store's `_assert_isolated` still refuses the platform databases.

## 6. Analysis record (per instrument, timeframe and snapshot)

`snapshot.crypto` (also summarised in `ew_ci_streams.summary`) contains:
- `instrument_id`, `symbol` (exact broker name), `category` (`CRYPTO`), `classification`, `timeframe`;
- `analysed_at`, `candle_time` (open time of the last completed candle used), `knowledge_time`, `bar_count`, `window_start`;
- `data_freshness`, `data_quality`, `analysis_status`, `actionable`, `reason`, `engine_version`, `snapshot_id`.

Per profile it contains:
- `count` and `degree` (the engine's relative degree; absolute degree is not inferred);
- `position` (stage, expected legs, last label, next labels, lifecycle);
- `structure` (`CONFIRMED` when the count is completed, else `PROVISIONAL`), `certainty`, `direction`;
- `primary_scenario`, `alternatives`, `alternative_scenarios`, `invalidation_levels` (rule, level, side, basis, reason);
- `confidence` (evidence score, coverage, dominance and reason, ranking policy, evidence IDs; **not a probability**);
- `higher_timeframe_links`.

## 7. Multi-timeframe behaviour

- Timeframes are analysed slow to fast, so each faster frame can see its slower frames' snapshots.
- Context is passed only if the higher snapshot's knowledge time and source end are at or before the faster frame's `as_of` (**no look-ahead**). Otherwise the store is asked for the latest snapshot known at that time.
- The engine's own `multi_timeframe.link` scores alignment as evidence. **Alignment is never forced.**
- `mtf_summary(instrument_id, profile)` lists each timeframe's status, direction, structure, count, position and candle time. It reports every pair of directional frames that disagree as a **conflict** and never reconciles them.
- **No look-ahead inside a frame:** each bar's `available_at` is its close, and `as_of` is the last bar's close.
- **Window anchoring:** the analysed window starts at an anchor that moves only in steps of 250 bars, so it holds 500–750 bars. Pivot, count and scenario IDs therefore stay stable between steps, and the same candles always give the same snapshot (reproducibility tested).
- **Deduplication:** a cycle with no new completed candle writes nothing new (`UNCHANGED`). A new candle that leaves the analysis digest unchanged and raises no alert event does not store a new snapshot either.

## 8. API: `/api/v1/crypto/analysis` (GET only)

| Route | Content |
|---|---|
| `/overview?profile&reference_timeframe` | every registry instrument: data health, latest candle and freshness, per-timeframe analysis status, latest scenario at the reference timeframe |
| `/scanner?timeframe&search&status&profile&actionable&direction&limit&offset` | one row per instrument and timeframe |
| `/events?kind` | analysis events, all instruments |
| `/{id}` | instrument, data health and streams, analysis rows, multi-timeframe summary |
| `/{id}/mtf?profile` | multi-timeframe summary |
| `/{id}/{tf}/snapshot` | latest full snapshot |
| `/{id}/{tf}/history` | snapshot history |
| `/{id}/scenarios?timeframe&scenario_id` | scenario revisions |
| `/{id}/alerts` | alerts for this instrument ID |
| `/{id}/events?timeframe` | analysis events for this instrument |

Candles come from `/api/v1/crypto/data/{id}/candles`. The router shares the Elliott feature gate (`TRADEPILOT_ELLIOTT_WAVE=0` → 503). It has no write route: POST/PUT/PATCH/DELETE return 405 even with a valid key (tested). Reads never run analysis and never create a database file.

## 9. Runner

```
TRADEPILOT_CRYPTO_ANALYSIS_ENABLED=1 python -m services.elliott_wave.run_crypto_analysis --once
TRADEPILOT_CRYPTO_ANALYSIS_ENABLED=1 python -m services.elliott_wave.run_crypto_analysis --interval 60
```

- **Disabled by default:** without the variable it exits with code 2 and writes nothing.
- It reads `crypto_registry.db` and `crypto_market_data.db`, and writes `elliott_wave.db`.
- It **never** connects to MT5, collects data or runs the crypto data runner. It imports no port, gateway, terminal locator, scanner or data-collection module.
- Enforcement in `tests/elliott_wave/test_read_only_boundary.py`:
  - static import and call bans;
  - a subprocess check that MetaTrader5 is never loaded;
  - runtime tripwires on the port, gateway, `PortSource` and `CryptoDataEngine` constructors during a full cycle.
- `--source-kind` labels the stored candles (default `MT5_LIVE`, meaning candles the data engine collected; tests use `SYNTHETIC_TEST`).
- Containment (exact path, Job Object, one-shot) is unchanged and irrelevant to this runner, which opens no terminal.

## 10. Dashboard

"Crypto Elliott" in the Intelligence section of the existing terminal shell. It uses the same design primitives, `useResource` polling and `apiFetch` client as the Elliott Wave page, with no new framework.

- **Market Overview:** data health and score, last close, candle time, freshness, latest scenario at a chosen reference timeframe.
- **Instrument Explorer:** registry state (classification, active, Market Watch, analysis flag) and a per-timeframe status matrix, with search and filters.
- **Elliott Wave Scanner:** one row per instrument and timeframe, showing status, data quality, candle used, count, position, structure, direction, alternatives, invalidation and evidence score. Filters: timeframe, direction, actionable only.
- **Instrument Detail:**
  - stored candles with the primary invalidation level, current count and position, alternatives;
  - multi-timeframe table with conflicts reported;
  - scenario history, snapshot history;
  - alerts, analysis events.

In mock data mode the page shows "Live backend required" and simulates nothing. No control on the page places, checks or modifies an order, or starts analysis or collection.

## 11. Safety

- Analysis only. Alerts are analytical ("no order is implied"), deduplicated by the existing pipeline, delivered in-app only, with the audit trail preserved.
- Stale or poor-quality input produces no alert.
- No execution, paper or demo-trading path. The execution service is not imported, and its default (`SIGNAL_ONLY`) is unchanged.
- No MT5 contact from analysis code, and no production database access.

## 12. Limitations

1. **Synthetic validation only.** Behaviour on real Alpari crypto candles (gaps, weekend schedules, spreads, history depth) is unverified.
2. **Sequential processing:** one cycle analyses instruments and timeframes in turn (about 0.1–0.3 s per stream on synthetic data). There is no parallelism.
3. **Fixed thresholds:** the minimum is 120 candles and the DEGRADED cut-off is a score of 80. These are configurable in code (`CryptoAnalysisConfig`) but not by environment variables.
4. **Window anchoring** means a new count beginning just before an anchor step can be renamed once when the anchor moves. That event is recorded as a normal scenario update.
5. **Absolute wave degree is not inferred** (the engine's existing rule). Degree is relative to the analysed scale.
6. **Crypto-analysis alerts appear in the existing Elliott alert feed** (shared table with `instrument_id`), and the outbox delivers them in-app only.
7. **The dashboard chart is a light SVG** of the stored candles plus the primary invalidation line. It does not draw wave labels.
