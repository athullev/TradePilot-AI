# Crypto Instrument Registry (Crypto Expansion, Slice 1)

Status: **code-complete on synthetic data and FakeMT5 only.** It has not run against Alpari. Acceptance criteria 1, 3, 4 and 9 of the crypto expansion can only be met on the approved analysis machine.

## What it is

A dedicated registry of every crypto candidate exposed by the broker:
- Module `backend/services/crypto_registry/`.
- Its own SQLite file: `TRADEPILOT_CRYPTO_REGISTRY_DB_PATH`, else `crypto_registry.db` next to the platform database.

It is independent of the Elliott Wave scan-state store (`ew_instruments`, which is unchanged) and of every execution service.

**One discovery pass.** `Scanner.discover()` already calls `ReadOnlyMT5Port.discover()` (`symbols_get()` with no filter, hidden symbols included). It hands that **same result** to `registry.sync_discovery()`. The registry never enumerates symbols, imports MetaTrader5, calls `symbol_select` or contacts the terminal; a static AST test enforces this. Disable the registry with `TRADEPILOT_CRYPTO_REGISTRY=0`. A registry failure is reported in the discovery result and never stops the Elliott scan.

## Classification (`classification.py`)

| Status | Rule |
|---|---|
| `CONFIRMED` | The broker's own group (`path` segment) names a crypto group (`Crypto…`, `Digital asset/currency…`), the calculation mode is a CFD mode (2/3/4), and nothing contradicts it |
| `PROBABLE` | Only the description or the symbol name contains crypto wording, with a CFD mode and no contradiction. Never promoted without broker evidence. |
| `CONFLICT` | A FOREX calculation mode (0/5), an exchange, futures or bond mode, an expiration time (a dated contract), or a non-crypto broker group (Forex, Metals, Indices, Energy, Stocks, Commodities, ETFs, Bonds, Futures) |
| `UNSUPPORTED` | Essential contract metadata missing or invalid: `digits`, `trade_calc_mode`, `volume_max` or `currency_profit` missing, or `point`, `trade_tick_size`, `trade_contract_size`, `volume_min` or `volume_step` missing or not positive, or `volume_max` below `volume_min` |

- A symbol with no crypto evidence (no crypto group and no crypto wording) is not a candidate and is not registered.
- CONFLICT takes precedence over UNSUPPORTED.
- A forex instrument is never classified as crypto because of its name: crypto wording plus a FOREX mode is CONFLICT.
- Every record stores the evidence list. Each item gives its kind, field, value, whether it is authoritative, and what it supports.
- The hint words (`crypto`, `bitcoin`, `ethereum`, `litecoin`, `ripple`, `blockchain`, `coin`, `token`) only nominate candidates. They are not a list of assumed instruments.

## Record

| Field | Content |
|---|---|
| `instrument_id` | `CRY-` plus the first 16 hex digits of SHA-256(namespace + NUL + exact symbol). Stable across syncs and removals. Case and suffix are significant (`BTCUSD`, `BTCUSD.m` and `btcusd` are different instruments). |
| `namespace` | `TRADEPILOT_CRYPTO_REGISTRY_NAMESPACE` (default `default`). The broker server name is not read, because `account_info` is forbidden on the analysis port. |
| `symbol`, `description` | Exactly as the broker reports them, never renamed |
| `classification`, `classification_reason`, `evidence` | See above |
| `assets` | `base` and `quote`, each with value, source and status. The base comes from `currency_base` only when it differs from the profit currency; otherwise it is `UNVERIFIED` (many brokers report USD/USD). Never inferred from the name. |
| `contract` | Group path, description, currencies, calculation, trade and execution modes, digits, point, tick size, contract size, volume min/max/step, stops and freeze levels, expiration, plus `quote_driven` (spread and tick values) |
| `provenance` | Source call, sync ID, observation time, fields reported and fields missing |
| `selection_status` | `IN_MARKET_WATCH`, `DISCOVERED_NOT_SELECTED` (hidden: metadata recorded, never selected) or `VISIBILITY_UNKNOWN` |
| `symbol_tradeable` | From `trade_mode` at symbol level only. `account_permission` is `NOT_CHECKED` (it needs the separate demo account). |
| `sessions` | `UNVERIFIED` until the data engine profiles the instrument's own H1 bars (`OBSERVED`, with recurring break slots). The MetaTrader5 Python API does not expose session times. |
| `timeframes`, `data_availability`, `data_quality` | Target M1, M5, M15, M30, H1, H4, D1. Initially `NOT_CHECKED` / `NOT_ASSESSED`; updated by the Slice 2 data engine (`record_data_status`), which never changes classification, contract or flags. |
| `active`, `status_reason`, `first_seen_at`, `last_seen_at`, `last_metadata_update`, `removed_at` | Lifecycle |
| `analysis_enabled`, `paper_enabled`, `demo_execution_enabled` | Flags (below) |

## Flags

- **Analysis** defaults on only for active CONFIRMED instruments. The operator may enable it for active CONFIRMED or PROBABLE instruments only.
- **Paper** defaults off. The operator may enable it for active CONFIRMED instruments only.
- **Demo execution** is **locked off**:
  - no parameter in `set_flags`;
  - the API rejects the field (HTTP 422);
  - the schema has `CHECK (demo_execution_enabled = 0)`, so even direct SQL fails.
- An operator choice survives syncs. It is forced off, with a `FLAG_FORCED_OFF` event, when the instrument becomes ineligible, and it is **not** switched back on automatically. A default (non-operator) analysis flag follows eligibility.

## Change history (`cr_events`, plus one `cr_syncs` row per sync)

Events:
- `ADDED`, `REMOVED`, `REAPPEARED` (same ID)
- `NO_LONGER_CRYPTO`: still listed, but the evidence is gone
- `SPEC_CHANGED`: a field-by-field diff; quote-driven values are excluded
- `CLASSIFICATION_CHANGED`, `SELECTION_CHANGED`
- `FLAG_SET`, `FLAG_FORCED_OFF`, `FLAG_DEFAULT_CHANGED`

Safeguards:
- An **empty or incomplete** discovery (`symbols_total` differing from `symbols_get`) never marks instruments removed.
- A failed discovery changes nothing.
- Duplicate names within one discovery are ignored and reported.

## API (`/api/v1/crypto/instruments`)

| Method | Path | Notes |
|---|---|---|
| GET | `` | Filters: `classification`, `selection_status`, `active`, `analysis_enabled`, `paper_enabled`, `asset`, `search`, `limit`, `offset` |
| GET | `/summary` | Counts and the last sync |
| GET | `/events` | Optional `kind` filter |
| GET | `/{instrument_id}`, `/{instrument_id}/events` | 404 if unknown |
| PUT | `/{instrument_id}/flags` | Body: `analysis_enabled` and/or `paper_enabled` only. Unknown fields give 422; an ineligible flag gives 409. Requires the API key when write protection is on. |

## Tests

`tests/crypto_registry/test_crypto_registry.py` (52 tests, synthetic data and FakeMT5) covers:
- classification for every status;
- suffixes and prefixes;
- contract differences;
- hidden symbols;
- default and operator flags, and the demo lock (function, API and schema);
- history: add, remove, reappear, spec change and quote noise;
- empty or incomplete discovery;
- the API and its write key;
- one `symbols_get` and no `symbol_select` through the real scanner path;
- separation from the Elliott store.

`test_read_only_boundary.py` now also covers the registry modules and forbids any MT5 call in them. Six guards were mutation-tested, and each mutation made at least one test fail.

## Known limitations

1. Only exercised on synthetic metadata. Alpari's real group names and metadata are unknown until the approved analysis machine runs discovery. A crypto group named in a way that does not match `CRYPTO_GROUP` would appear as `PROBABLE` (or not at all, if it has no crypto wording) and need review.
2. Base asset is often `UNVERIFIED` because the broker reports USD/USD.
3. Sessions, timeframes, data availability and quality are filled by the data engine (`docs/crypto/CRYPTO_DATA_ENGINE.md`); they stay placeholders for instruments it does not collect.
4. "Currently tradeable" is symbol-level only. Account permission is checked in the demo-execution phase on the demo account.
5. The registry is populated only when the Elliott scanner runs discovery. There is no standalone refresh, by design: one discovery pass.
