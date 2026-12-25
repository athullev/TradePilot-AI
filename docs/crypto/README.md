# Multi-Crypto Foundation: Overview

State at the end of Crypto Expansion Slices 1, 2 (plus the final hardening pass) and 3. Everything here was built and tested on **synthetic data only**. Nothing has run against MT5 or Alpari, and acceptance against the real account is pending the approved analysis machine.

Detailed documents:
- `CRYPTO_INSTRUMENT_REGISTRY.md`: discovery, classification, flags, registry API.
- `CRYPTO_DATA_ENGINE.md`: streams, validation, sessions, health model, data API.
- `CRYPTO_ELLIOTT_ANALYSIS.md`: Slice 3, per-instrument Elliott Wave analysis (existing engine), isolation, quality gate, multi-timeframe, schema 3, analysis API, runner, dashboard.
- `../elliott-wave/ANALYSIS_TERMINAL_SETUP.md`: exact-path terminal, Job Object containment, one-shot rule, deployment (Option A).

## Architecture

| Layer | Module | Store |
|---|---|---|
| Terminal access (read-only) | `services/elliott_wave/mt5_port.py` (`ReadOnlyMT5Port`), `mt5_isolation.py` (worker process, one-shot), `process_containment.py` (Job Object), `terminal_locator.py` (exact path) | none |
| Discovery | `Scanner.discover()`: one `symbols_get()`, whose result feeds both the Elliott scan state and the crypto registry | Elliott store (`elliott_wave.db`) |
| Crypto registry | `services/crypto_registry/`: classification, stable IDs, contract and provenance, lifecycle, flags | `crypto_registry.db` |
| Market data | `services/crypto_data/`: source abstraction, validation, sessions, engine | `crypto_market_data.db` |
| Elliott analysis (Slice 3) | `services/elliott_wave/crypto_analysis.py` (adapter over the existing `AnalysisEngine`), `crypto_store.py` | `elliott_wave.db` (`ew_ci_*` tables, schema 3) |
| API | `api_crypto_registry.py` (`/api/v1/crypto/instruments`), `api_crypto_data.py` (`/api/v1/crypto/data`), `api_crypto_analysis.py` (`/api/v1/crypto/analysis`) | reads only, except the registry flag PUT |
| Operator runners | `python -m services.crypto_data.run` (disabled unless `TRADEPILOT_CRYPTO_DATA_ENABLED=1`; contacts the terminal); `python -m services.elliott_wave.run_crypto_analysis` (disabled unless `TRADEPILOT_CRYPTO_ANALYSIS_ENABLED=1`; reads stored candles, never contacts MT5) | the stores above |
| Dashboard | `frontend-vite/src/pages/CryptoAnalysisPage.tsx` ("Crypto Elliott": overview, explorer, scanner, instrument detail) | via the APIs |

Each crypto store is its own SQLite file. Without an override, it sits next to the platform database (`market_data_store.DATABASE_PATH`). It is created only by a write (discovery sync, collection or a flag change), never by a read. The platform database is never written by these modules.

## Data flow

1. **Discovery.** An approved run calls `Scanner.discover()` once. The same result goes to the registry.
2. **Registry sync.** Crypto candidates are classified and stored under their exact names and stable IDs. Changes are recorded as events.
3. **Data cycle.** For each registry instrument, the engine decides whether to collect. Collected instruments get seven timeframe streams and one quote each. Results are stored per instrument and rolled up into health.
4. **Write-back.** Verified timeframes, availability, quality and observed sessions go back to the registry.
5. **Analysis (Slice 3).** The analysis runner reads the registry and the stored candles, runs the existing Elliott engine per instrument and timeframe (slow to fast, higher context known at decision time only), and stores instrument-keyed snapshots, scenario revisions, events and analytical alerts.
6. **API.** Consumers read the registry, data and analysis APIs. No read triggers collection or analysis, and no read creates a file.

## Instrument lifecycle

| Stage | Registry | Data engine |
|---|---|---|
| Discovered, crypto evidence | `ADDED`. CONFIRMED / PROBABLE / CONFLICT / UNSUPPORTED. Analysis on by default only for CONFIRMED; paper off; demo execution locked off. | Collected if active, eligible, analysis on and visible in Market Watch |
| Hidden from Market Watch | `DISCOVERED_NOT_SELECTED` (never selected) | `SELECTION_REQUIRED`, no data calls |
| Contract or classification changes | `SPEC_CHANGED` / `CLASSIFICATION_CHANGED`. An operator flag is forced off if the instrument becomes ineligible. | Follows the new eligibility |
| Removed by the broker | `REMOVED` (or `NO_LONGER_CRYPTO`): inactive, same ID kept | `NOT_COLLECTED` on the instrument and every stream; history kept |
| Re-added | `REAPPEARED`, same ID | `COLLECTION_RESUMED`, removal window backfilled (or labelled `HISTORY_DISCONTINUITY` beyond the cap) |
| Empty or incomplete discovery | Nothing is marked removed | unchanged |

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `TRADEPILOT_CRYPTO_REGISTRY` | `1` | `0` stops discovery feeding the registry |
| `TRADEPILOT_CRYPTO_REGISTRY_DB_PATH` | `crypto_registry.db` next to the platform database | Registry store |
| `TRADEPILOT_CRYPTO_REGISTRY_NAMESPACE` | `default` | Namespace in instrument IDs |
| `TRADEPILOT_CRYPTO_DATA_DB_PATH` | `crypto_market_data.db` next to the platform database | Data store |
| `TRADEPILOT_CRYPTO_DATA_ENABLED` | `0` | The runner refuses to start unless this is `1` (`true`/`yes`/`on` also accepted) |
| `TRADEPILOT_CRYPTO_ANALYSIS_ENABLED` | `0` | The crypto Elliott analysis runner refuses to start unless this is `1` |
| `TRADEPILOT_ELLIOTT_DB_PATH` | Elliott store default | Store of the crypto analysis tables (`ew_ci_*`) as well as the existing Elliott tables |
| `TRADEPILOT_ELLIOTT_MT5_PATH` | not set | Exact-path terminal targeting; enables containment and the one-shot rule |
| `TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT` | `0` | Must stay `0` (the runner forces selection off regardless) |

## Safety boundaries (enforced in code and by tests)

- **No MT5 contact in development.** Every crypto test uses synthetic data. The conftest blocks MetaTrader5, and the runner refuses to start unless explicitly enabled. It has never been run.
- **Read-only terminal access.** The static boundary test (`tests/elliott_wave/test_read_only_boundary.py`) parses every Elliott, registry and data module. It forbids:
  - order, position and account calls;
  - `symbol_select`;
  - direct MT5 calls outside the port;
  - imports of execution services.

  The registry never touches MT5. The data engine reads only through `MarketDataSource` (`PortSource` → `ReadOnlyMT5Port.rates` / `.quote`).
- **Exact-path mode.** Job Object launch containment (no additional process, no breakaway, verified by read-back and a canary) runs before MetaTrader5 is imported. Packaged (Store) Python is refused. Each run makes one connection attempt with no re-attach. The runner stops when that attempt is spent.
- **Demo execution locked off:**
  - no setter;
  - the API rejects the field;
  - the schema has `CHECK (demo_execution_enabled = 0)`.
- **Discovery never enables any execution.** Paper trading is off by default and only operator-enabled for CONFIRMED instruments.
- **Account permission is never inferred** from symbol trade mode (`NOT_CHECKED`).
- **Base and quote assets** come only from broker fields, with provenance. Otherwise they are `UNVERIFIED`; never guessed from names.
- **Execution service untouched.** Not imported by any crypto or Elliott module. Its default is still `SIGNAL_ONLY`; the change to `DISABLED` is planned for the execution-engine phase.

## Current limitations

1. **No real-account validation yet.** Classification against Alpari's real group names, real schedules, clock basis, spread behaviour and history depth are all untested.
2. **Hidden crypto symbols get metadata only** until selecting them on the dedicated analysis terminal is approved.
3. **Sessions are observed from bars, not declared.** Holidays inside normal hours count as missing bars, and DST shifts can make slots unverified.
4. **One sequential cycle** covers all instruments and timeframes, and the first cycle downloads full history.
5. **Fixed retention** of 10,000 bars per stream, with no archiving.
6. **One empirical containment test failed once** under heavy machine load during Slice 2 verification. That output was not captured, and the test passed in every rerun (including 12 parallel stress runs). It now records the full Windows result in its failure message.

7. **Slice 3 analysis is synthetic-validated only.** Its limitations are listed in `CRYPTO_ELLIOTT_ANALYSIS.md` §12.

## Slice 3 (done)

Multi-instrument Elliott Wave analysis runs the existing engine per instrument and timeframe from `crypto_market_data.db` candles. The instrument ID and exact symbol are carried into every snapshot, scenario and alert, and instruments are never mixed. It adds per-instrument analysis history and the dashboard views. See `CRYPTO_ELLIOTT_ANALYSIS.md`.

## Next development stage

Roadmap phases 10–16 with multi-crypto scope: strategy, risk, and paper trading (operator-enabled per instrument). Demo execution stays locked off, and the execution default becomes `DISABLED` in the execution-engine phase.

Separately approved operational steps remain: deploying the analysis machine, the MT5 launch-containment check there, the first real discovery run, and later the selection of hidden symbols.
