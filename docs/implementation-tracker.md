# TradePilot AI: MT5 demo trading platform implementation tracker

Branch: `feature/mt5-demo-trading-platform` (from `3fe7606`). Production database
`data/tradepilot.db` must stay byte-identical (SHA-256 `dc650af8…923378f`).

## Audit (2026-12-24, read-only)

### Account and terminal
- Account: `account_info().trade_mode = 0` (DEMO), server `MetaQuotes-Demo`,
  company MetaQuotes Ltd. USD, leverage 1:100, hedging, balance 100,000.
- Terminal: connected. `terminal_info().trade_allowed = False`: the Algo Trading
  button is off, so the API cannot send orders until the owner enables it.

### Instruments (13,087 discovered)

| Category | Count | Tradable on this server |
|---|---|---|
| Nasdaq stocks | 12,921 | 11,005 full |
| Forex | 126 | all |
| Metals | 14 | 9 full, 2 close-only, 3 disabled |
| Indexes | 26 | **none** (`trade_mode = 0`), including USTEC and US30 |

### Data capabilities
- `copy_rates_*`: broker OHLC works (bid-based); `real_volume = 0`; `tick_volume` is
  a tick count, not traded volume.
- `copy_ticks_*`: quotes only (flags 2/4/6). `COPY_TICKS_TRADE` returns 0 for index
  CFDs and for Nasdaq stocks, so there is no genuine executed-trade or aggressor data.
- History: only the initial 100,000 deposit deal.

### Strategy code
- No Fabio Valentini source material exists in the repository.
- The engine (`strategy_engine.py`) implements three AMT models, all of which
  require order-flow confirmation:
  - mean reversion: CVD divergence + absorption
  - trend following: CVD + footprint
  - momentum squeeze: tape speed + big orders + footprint
- It defines no entry/SL/TP rule; risk parameters are supplied by the caller.

## Decisions
- Trading state lives in a separate SQLite file `trading.db` next to the market
  database (`TRADEPILOT_TRADING_DB_PATH` overrides). The production DB is never written.
- One MT5 gateway with a process-wide lock; injectable fake for tests.
- Strategy rules are preserved verbatim. Without genuine order flow they report
  `awaiting_confirmation`; no signal is confirmed from quotes.
- SL/TP template (stop beyond the value-area extreme + the regime buffer, target
  the POC) is a documented TradePilot default, configurable, **not** from source
  material.
- Modes:
  - `SIGNAL_ONLY` (default)
  - `DEMO_AUTO` (only with verified demo account, unchanged identity, Algo Trading on,
    kill switch off, all risk checks)
  - `LIVE_AUTO` refused in this build
- Market Profile (TPO) from broker M30 OHLC ranges. Volume profile, CVD, footprint,
  delta, absorption, imbalances and tape speed are unavailable (no trade data).

## Milestones
- [x] M0 audit
- [x] M1 gateway, account service
- [x] M2 instruments, watchlist
- [x] M3 broker candles
- [x] M4 AMT + provenance
- [x] M5 signals
- [x] M6 risk, execution, positions, kill switch
- [x] M7 notifications (WebSocket), analytics
- [x] M8 dashboard
- [x] M9 docs, verification

## Status (2026-12-24)
All milestones implemented and tested (backend 920 passed, frontend 37 passed, build OK).
Full guide: `docs/trading-platform.md`. Open items needing the owner:
- Enable Algo Trading in MT5 and start with `TRADEPILOT_EXECUTION_MODE=DEMO_AUTO` to verify a live demo order.
- Provide Fabio Valentini source material if the original rules should replace the TradePilot SL/TP template.
- A paid futures order-flow feed (e.g. CME via Databento) would be required for CVD/footprint confirmations.

## Crypto multi-instrument expansion
- [x] Slice 1: crypto instrument discovery and registry (classification evidence, stable IDs, exact symbols, contract storage, hidden symbols as `DISCOVERED_NOT_SELECTED`, change history, analysis and paper flags, demo execution locked off, read API). Synthetic data only; see `docs/crypto/CRYPTO_INSTRUMENT_REGISTRY.md`.
- [x] Slice 2: multi-crypto data engine (M1–D1 streams per instrument, validation, session profiles, freshness vs closures, spread anomalies, health and quality scores, recovery with backfill, isolation, registry write-back, read-only API, gated runner). Synthetic data only; see `docs/crypto/CRYPTO_DATA_ENGINE.md`.
- [x] Final hardening of Slices 1–2: reads never create databases; long-outage discontinuities labelled instead of counted as missing; stopped streams marked NOT_COLLECTED and resumed on re-addition; quote-based spread baseline; runner stops on a spent one-shot gateway; quality and per-stream endpoints. Overview: `docs/crypto/README.md`.
- [x] Slice 3: multi-instrument Elliott Wave analysis. The existing engine runs per instrument and timeframe on `crypto_market_data.db` candles, with:
  - instrument-keyed snapshots, scenario history and events (Elliott store schema 3);
  - a data-quality gate, `INSUFFICIENT_DATA`, and no-look-ahead higher-timeframe context with conflicts reported;
  - analytical alerts carrying the instrument ID;
  - a read-only analysis API and a disabled-by-default runner that never contacts MT5;
  - the Crypto Elliott dashboard (overview, explorer, scanner, instrument detail).
  Synthetic data only; see `docs/crypto/CRYPTO_ELLIOTT_ANALYSIS.md`.
- [ ] Roadmap phases 10–16 with multi-crypto scope (execution default to become `DISABLED` in the execution-engine phase)
