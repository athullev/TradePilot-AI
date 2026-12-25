# Multi-Crypto Data Engine (Crypto Expansion, Slice 2)

Status: **implemented and tested on synthetic data only.** It has not run against MT5 or Alpari. The operator runner exists but has never been executed.

## Architecture and data flow

```
Elliott scanner discovery (one symbols_get)        operator runner: services.crypto_data.run
        │  same result                                      │ (TRADEPILOT_CRYPTO_DATA_ENABLED=1)
        ▼                                                   ▼
crypto registry (Slice 1, crypto_registry.db) ──► CryptoDataEngine.run_cycle()
  authoritative instruments + metadata               │ per instrument (own error boundary)
        ▲                                            │   decision: COLLECT / NOT_COLLECTED / SELECTION_REQUIRED
        │ data status only                           │   per timeframe stream (H1 first: session profile)
        │ (verified timeframes, availability,        │     MarketDataSource.fetch_bars(exact symbol, tf, n)
        │  quality, observed sessions)               │     symbol check → validate → merge → gaps → freshness → score
        └────────────────────────────────────────────┤   quote → spread status vs own baseline
                                                     │   roll-up → instrument health
                                                     ▼
                                    crypto_market_data.db (own file, keyed by instrument ID)
                                                     ▼
                                    GET /api/v1/crypto/data/... (read-only)
```

| Module | Role |
|---|---|
| `services/crypto_data/sources.py` | `MarketDataSource` interface. `PortSource` adapts the existing `ReadOnlyMT5Port` (`rates` and `quote` only). |
| `services/crypto_data/validation.py` | Batch validation: drops invalid rows and counts them |
| `services/crypto_data/sessions.py` | Per-instrument session profile and gap classification, reusing the Elliott crypto session rules |
| `services/crypto_data/store.py` | Own SQLite file (`TRADEPILOT_CRYPTO_DATA_DB_PATH`, else `crypto_market_data.db` next to the platform database) |
| `services/crypto_data/engine.py` | Collection decisions, streams, spreads, health, recovery, registry write-back |
| `services/crypto_data/run.py` | Operator runner. Refuses unless `TRADEPILOT_CRYPTO_DATA_ENABLED=1`. Not run in development. |
| `backend/api_crypto_data.py` | Read-only API. There is no endpoint that triggers collection. |

The registry is not merged with the Elliott scan-state registry. The engine writes back only `timeframes`, `data_availability`, `data_quality` and `sessions` (`registry.record_data_status`). Classification, contract, flags and lifecycle are never touched.

## Timeframes

`M1, M5, M15, M30, H1, H4, D1`, all collected per instrument.

| Timeframe | Initial history (bars) | Minimum for sufficient history |
|---|---|---|
| M1 | 1440 | 200 |
| M5 | 1152 | 200 |
| M15 | 960 | 200 |
| M30 | 960 | 200 |
| H1 | 1008 (six weeks, for session profiling) | 200 |
| H4 | 540 | 120 |
| D1 | 365 | 60 |

Follow-up cycles request `max(50, bars since the last stored bar + 10)`, capped at 5000. This makes a recovery request sized to the outage. Each stream keeps 10,000 bars.

**Outages longer than the cap.** When a capped request still cannot reach the last stored bar, the stretch in between is recorded as a `HISTORY_DISCONTINUITY`:
- The stream keeps `metrics.discontinuity`, with the last bar before, `continuity_from` and the number of unrecovered bars, and an event is emitted.
- Continuity is judged only from `continuity_from` onwards.
- The older history is kept, and never counted as missing data.
- Missing bars after `continuity_from` are still detected.
- The marker persists across later saves (NO_DATA, NOT_COLLECTED), so a second outage never re-counts the old stretch.

## Collection decision (per instrument, from the registry)

| Registry state | Engine status | Data calls |
|---|---|---|
| Inactive (removed or no longer crypto) | `NOT_COLLECTED` / `INACTIVE`. Stored history is retained, and every existing stream of the instrument is also marked `NOT_COLLECTED` (score `null`). On re-addition (same instrument ID) the streams resume with a `COLLECTION_RESUMED` reason and event, and the removal window is backfilled. | none |
| CONFLICT or UNSUPPORTED | `NOT_COLLECTED` / `CLASSIFICATION_<status>`, with the registry's reason | none |
| Analysis disabled (default for PROBABLE) | `NOT_COLLECTED` / `ANALYSIS_DISABLED` | none |
| Hidden (`DISCOVERED_NOT_SELECTED`) | `SELECTION_REQUIRED` / `NOT_IN_MARKET_WATCH` | none (`symbol_select` is not permitted) |
| Active CONFIRMED, or PROBABLE with analysis enabled | collected | candles for each timeframe, plus one quote |

Every registered instrument gets a health record. None is silently dropped.

## Validation (rows are dropped and counted, never repaired)

| Issue | Rule |
|---|---|
| `invalid_ohlc` | Non-numeric, non-finite or non-positive price; high below open, close or low; low above open, close or high; negative volume or spread |
| `timestamp_invalid` | Missing, non-integer or non-positive time |
| `timestamp_misaligned` | Off the batch grid. The grid phase is the most common `time % seconds`, so broker-day D1 and H4 bars are accepted. |
| `timestamp_future` | Opens more than 60 s in the future |
| `forming` | Not closed yet. Dropped silently; not an issue. |
| `out_of_order` | Arrived out of order (sorted and counted) |
| `duplicates` | Identical repeats, collapsed |
| `conflicting_duplicates` | Same time with different values. Every row for that time is dropped. |
| `revised` | A stored bar changed by the source. The new value is stored and counted. |
| contamination | A result or quote labelled with another symbol or timeframe is discarded (`CONTAMINATION_REJECTED`) |

## Sessions: closures are not failures

Each instrument's H1 bars give a weekly slot profile (weekday × hour):
- A slot empty in every one of at least 3 observed weeks is a **break**.
- A slot with bars in at least half of those weeks is **traded**.
- Anything else is **unverified**.

The same profile judges missing bars on every timeframe. An H4 or D1 bar counts as a break only if all of its slots are breaks. With fewer than 3 weeks, the stream's own profile is used if it has enough weeks (D1 usually does); otherwise gaps are `UNVERIFIED`.

| Gap class | Counted as |
|---|---|
| `SCHEDULED_BREAK` | Nothing: a legitimate session gap |
| `MISSING_BARS` | Missing data (degrades the stream and lowers the score) |
| `UNVERIFIED` | Reported. Costs 5 points; never a failure. |

No broker session schedule is declared: the MT5 Python API does not expose one. A verified `SessionSchedule` can be passed per instrument (`schedules=`).

## Health model

**Stream status**, worst to best:

| Status | Meaning |
|---|---|
| `ERROR` | Exception or contaminated result |
| `NO_DATA` | Source error, empty result, or every row rejected |
| `STALE` | The last close is older than 2 bar periods, and an elapsed slot normally trades |
| `STALE_UNCONFIRMED` | No new bars, and session evidence is insufficient to call it a closure |
| `INSUFFICIENT_HISTORY` | Fewer stored bars than the minimum, or only a forming bar so far (a new listing) |
| `DEGRADED` | Usable, with missing bars, rejected rows, duplicates, timestamp issues, revisions, or an unknown broker clock (freshness `UNVERIFIED`) |
| `MARKET_CLOSED` | No new bars, and every elapsed slot is a break |
| `HEALTHY` | Fresh and clean |
| `RECOVERED` | First good cycle after `STALE`, `STALE_UNCONFIRMED`, `NO_DATA` or `ERROR`. Records the interruption start, bars backfilled and remaining missing bars, and emits a `RECOVERED` event. |

**Stream score** (0–100). NO_DATA and ERROR score 0. Otherwise, start at 100 and subtract:

| Deduction | Amount |
|---|---|
| Missing bars | 40 × `missing_ratio` (missing traded bars ÷ expected bars) |
| Invalid rows | 2 per row, at most 20 |
| Duplicates | 2 per conflicting row + 0.5 per identical duplicate, at most 10 |
| Timestamp issues | 2 per issue, at most 10 |
| Revisions | 2 per revised bar, at most 10 |
| Any unverified gap | 5 |
| STALE / STALE_UNCONFIRMED | 25 / 10 |
| INSUFFICIENT_HISTORY | 15 |
| Time basis not UTC | 10 |

**Spread** (per instrument, from one quote per cycle):
- Spread in points is `(ask − bid) / point`.
- The baseline is the instrument's own recent valid **quote** spreads, the measured quantity. All valid samples are included; the median/MAD statistic is robust to the anomalies among them.
- Until 20 quote samples exist, the smallest timeframe's bar spreads bootstrap the baseline. MT5 may record bar spreads differently from live quotes, so bars are never the long-term baseline.
- `ANOMALY` when the spread exceeds `median + 6 × max(1.4826 × MAD, 10 % of median, 1 point)`.
- `UNVERIFIED` until there are 20 samples.
- `INVALID_QUOTE` when bid or ask is non-positive or crossed.
- `NO_QUOTE` when no quote is returned.
- A quote older than 300 s is flagged `QUOTE_STALE`, unless the instrument's session profile says it is closed.

**Instrument health:**
- **Status** is the worst stream status. RECOVERED counts as HEALTHY. All streams closed gives MARKET_CLOSED. A spread `ANOMALY` or `INVALID_QUOTE` raises the status to at least `DEGRADED`.
- **Score** is the mean stream score, minus 10 for an anomaly or 5 for an invalid quote. The minimum stream score is also reported.
- **Reasons** list each stream reason with its timeframe.

## Isolation

- Every row, stream, sample and event is keyed by the instrument ID.
- Each instrument and each stream runs inside its own error boundary.
- A source result for another symbol is discarded.

Tests show that:
- another instrument's candles, score and status are identical whether or not a neighbour raises, sends invalid rows, or answers with the wrong symbol;
- two instruments with identical timestamps keep separate prices.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `TRADEPILOT_CRYPTO_DATA_DB_PATH` | `crypto_market_data.db` next to the platform database | Engine store |
| `TRADEPILOT_CRYPTO_DATA_ENABLED` | `0` | The runner refuses to start unless this is `1` |
| `TRADEPILOT_CRYPTO_REGISTRY_DB_PATH`, `TRADEPILOT_CRYPTO_REGISTRY_NAMESPACE` | see the registry doc | Registry |
| `TRADEPILOT_ELLIOTT_MT5_PATH` | not set | Exact-path terminal targeting for the runner's port (containment and one-shot apply) |

Thresholds are fields of `DataEngineConfig`.

## Operator runner (requires approval; contacts the configured terminal)

```
set TRADEPILOT_CRYPTO_DATA_ENABLED=1
python -m services.crypto_data.run --once --with-discovery
```

It uses `ReadOnlyMT5Port(allow_symbol_select=False)`, so the isolated worker, exact-path targeting, Job Object containment and the one-shot rule all apply. In exact-path mode one process makes one connection attempt: discovery and data share that one gateway. In loop mode the runner exits with code 3 once that one-shot gateway is spent (its worker is gone), instead of cycling without a connection.

## API (`/api/v1/crypto/data`, GET only)

Reads never create the database: before the first collection the endpoints return empty results (or 404), and no file is written.

| Path | Returns |
|---|---|
| `/health?status=` | Every instrument's health, plus counts by status |
| `/events?kind=` | Engine events: `STREAM_STATUS`, `HEALTH_STATUS`, `RECOVERED`, `SPREAD_ANOMALY`, `NOT_COLLECTED`, `COLLECTION_STOPPED`, `COLLECTION_RESUMED`, `HISTORY_DISCONTINUITY` |
| `/quality` | Data-quality summary per instrument: status, score, minimum stream score, spread status, per-timeframe status and score |
| `/{instrument_id}/health` | Health plus every stream's state |
| `/{instrument_id}/streams/{timeframe}` | One stream's status, score, reasons and metrics |
| `/{instrument_id}/candles?timeframe=&limit=` | Stored completed candles |
| `/{instrument_id}/spreads` | Spread samples |
| `/{instrument_id}/events` | Events for one instrument |

## Tests

`tests/crypto_data/test_crypto_data_engine.py` (34 tests), `tests/crypto_data/test_foundation_hardening.py` (18 regression tests for the final-audit fixes) and `tests/crypto_data/synthetic_market.py`. The synthetic market is deterministic, with per-instrument schedules (24/7, a daily maintenance hour, a weekend pause, new listings), prices, ticks and digits, plus fault injection. `test_read_only_boundary.py` covers every module. Six engine guards were mutation-tested, and each mutation was caught.

## Known limitations

1. Synthetic only. Real Alpari schedules, clock basis, spreads and history depth are unknown until the approved analysis machine runs.
2. Hidden crypto symbols get no data until `symbol_select` is separately approved.
3. Sessions are observed, not declared. Holidays inside normally traded slots appear as missing bars. Around DST changes, slots may show as `UNVERIFIED`.
4. Spread baselines need 20 samples. The anomaly threshold is a statistical rule, not a broker limit.
5. One sequential cycle covers every instrument and timeframe. On a large universe, cycle time grows linearly. Incremental requests are small, but the first cycle downloads full history.
6. Stored candle retention is fixed per stream (10,000 bars). There is no compaction or archival yet.
