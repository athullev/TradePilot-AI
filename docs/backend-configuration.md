# Backend configuration

This page lists the settings the TradePilot AI backend reads, and the
behaviour that changed in Phase 2 (backend stabilisation).

## Environment variables

| Variable | Required | Default | Purpose |
|---|---|---|---|
| `TRADEPILOT_API_KEY` | No (recommended) | not set | Protects every endpoint that changes data. When set, clients must send the same value in the `X-API-Key` header. When not set, those endpoints are open (local development only) and a warning is logged at startup. |

The backend reads environment variables from the shell that starts it. It
does **not** load a `.env` file automatically.

Never commit a real key to git, and never paste it into chats or issues.

### Creating and setting a key (Windows PowerShell)

1. Generate a long random key:

   ```powershell
   backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
   ```

2. Set it for the current PowerShell window, then start the backend from
   that same window:

   ```powershell
   $env:TRADEPILOT_API_KEY = "paste-the-generated-key-here"
   ```

   The setting lasts until the window is closed.

3. Check that protection is on: open `http://127.0.0.1:8000/health`. The
   response contains `"security": {"write_protection": "enabled"}`. The key
   itself is never shown.

### Calling a protected endpoint

```powershell
curl.exe -X POST http://127.0.0.1:8000/alerts/test -H "X-API-Key: $env:TRADEPILOT_API_KEY"
```

Without the header, or with a wrong key, the API answers `401`.

### Endpoints that require the key (when it is set)

| Method | Path | Why |
|---|---|---|
| POST | `/market-data/events` | stores a market event |
| GET | `/market-data/simulate/{symbol}` | stores a synthetic event |
| POST | `/market-data/simulate/{symbol}/batch` | stores synthetic events |
| POST | `/order-flow/analyze` | stores and analyses a trade |
| POST | `/order-flow/analyze/batch` | stores and analyses trades |
| POST | `/order-flow/reset/{symbol}` | clears analysis state |
| POST | `/alerts/{alert_id}/acknowledge` | changes an alert |
| POST | `/alerts/test` | stores a test alert |

Read-only endpoints (`/`, `/health`, `/mt5/status`, `GET /market-data/events`,
`GET /alerts`, `/order-flow/summary/{symbol}`) and the calculation-only
endpoints (`/strategy/evaluate`, `/strategy/score`) never need the key.

## Behaviour changes in Phase 2

- **`/health`** now reports API, MT5 and market-data freshness separately.
  `status` is `"healthy"` only when the MT5 poller is running and connected
  and every monitored symbol has a broker tick no older than 60 seconds.
  Otherwise it is `"degraded"`, and `issues` explains why. Outside market
  hours the data is stale, so `"degraded"` is expected then. The fields
  `status`, `mt5_poller` and `mt5_connected` are kept.
- **`/strategy/evaluate` is a dry run.** It never saves alerts. Alerts that
  would be created are returned with status `"preview"`, and the response
  has `"alerts_persisted": false`. Alerts are only saved by the live
  order-flow pipeline.
- **`/order-flow/analyze` and `/order-flow/analyze/batch` are
  all-or-nothing.** If any event is rejected, no event is stored and no
  analysis state changes. Batch errors name the failing event's index.
  A storage failure returns `503`.
- **Order-flow summary and reset accept only supported instruments:**
  `NASDAQ_CFD` and `US30_CFD` (market type `cfd`), `NQ` and `YM`
  (market type `futures`). Anything else returns `422`.
- **Order-flow availability:** the summary response includes
  `order_flow_available` and `order_flow_note`. MT5 supplies CFD quotes
  (bid/ask) only, so order flow and CVD are reported as unavailable for the
  CFDs. Volume and aggressor side are never derived from quotes.
- **Non-finite numbers** (`NaN`, `Infinity`) are rejected with `422`
  in market events and strategy requests.

## MT5 connection handling

- The adapter checks the terminal every polling cycle with the read-only
  `terminal_info()` call. If the terminal has closed, the connection is
  shut down and re-established on a later cycle. If the terminal has lost
  the broker, polling pauses until the broker connection returns.
- Ticks up to 5 seconds in the future are accepted, to allow for small
  clock differences between this PC and the broker. Ticks further in the
  future are rejected, and ticks older than 60 seconds are ignored.
- `/mt5/status` shows each symbol's `last_tick_time` (broker time, UTC) as
  well as `last_tick_at` (when this PC processed it).
- Only read-only MT5 functions are used. Nothing places, changes or checks
  orders.

## SQLite decisions

- Each database operation opens a connection, commits on success, rolls
  back on error, and always closes the connection.
- A writer waits up to 10 seconds for another writer (for example the MT5
  poller) before reporting `database is locked`.
- **WAL mode is not enabled.** Enabling it permanently rewrites the
  existing database file's header, which would modify `data/tradepilot.db`
  the next time the backend starts. At the current load the default
  journal mode with a busy timeout is sufficient. Enabling WAL is a
  separate, opt-in decision.
- **No new indexes were added.** Current queries read the newest rows by
  primary key, and the tables are small (about 14,000 rows), so an index
  would not help yet and would also change the production file. When the
  `market_events` table grows large, an index on `(symbol, id)` is the
  first candidate.

## Phase 3: trading engine validation

### Instrument specifications

Futures and CFD specifications are kept completely separate
(`backend/services/instruments.py`).

| Instrument | Where its values come from |
|---|---|
| NQ, YM futures | Exchange contract facts: NQ tick 0.25, YM tick 1.0, CME trading day |
| USTEC, USTECH100M, US30, US30M CFDs | Read from the broker with MT5 `symbol_info()` (read-only) |

- CFD `trade_tick_size`, `point` and `digits` must be finite and positive,
  `point` must equal 10^-digits, and the tick size must be a whole multiple
  of `point`. Otherwise the spec is **unknown**, with the reason.
- Nothing is guessed: there is no 1.0 fallback. While a spec is unknown,
  calculations that need a tick size refuse to run.
- Specs are read after every MT5 (re)connect and retried while unknown.
  They are kept in memory only (not written to the database), so they are
  unknown until MT5 has been reachable since the backend started.
- Current specs: `GET /mt5/status` -> `symbol_specs`.
- Analysis parameters are tunable judgement values, not market facts:

| Symbol | Regime buffer (points) | TPO row size (points) |
|---|---|---|
| NQ, USTEC, USTECH100M | 10 | 5 |
| YM, US30, US30M | 30 | 10 |

A TPO row size must be an exact multiple of the broker tick size, otherwise
the profile reports "unavailable".

### Order flow for CFDs stays unavailable

MT5 supplies CFD quotes only. Posting a CFD trade to `/order-flow/analyze`
or `/order-flow/analyze/batch` returns 422 and stores nothing. CFD summaries
return `order_flow_available: false` and `summary: null`; no CFD analyzer
(and so no zero-filled CVD) is ever created.

### Sessions

| Session | Meaning | Rule |
|---|---|---|
| `new_york_rth` | Analytical reference only | Date D if the New York time is in [09:30, 16:00) on weekday D |
| `analytical_day` | Analytical grouping only | [previous weekday 18:00, D 18:00) New York time; at or after 18:00 counts toward the next day; weekends roll to Monday |
| CME trading day | NQ/YM futures | Same 18:00 New York roll (CME 17:00 Central); 17:00-18:00 New York daily halt |

- All conversions use `zoneinfo("America/New_York")`, so daylight saving is
  handled by the tz database. 30-minute periods count elapsed real time from
  the session start, so a DST change cannot shift them.
- **Broker trading hours are unknown.** The MetaTrader5 Python package has
  no trading-session function, and `symbol_info().session_open` and
  `session_close` are prices, not times. Broker availability is reported
  only as the broker trade mode and the quotes actually observed.
- Exchange holidays and early closes are not modelled.
- Futures order-flow session value areas now roll on the CME trading day
  instead of UTC midnight.

### Near VAH / near VAL

One definition is shared by the strategy engine, the integration and the
scorer (`backend/services/value_area.py`): price is near VAH (or VAL) when it
is within 10% of the value-area width **on either side** of the level. If
both apply, the closer level wins; an exact tie counts as neither.

### Alert identity

- The live pipeline gives strategy evaluation the stored `event_id`
  (SQLite AUTOINCREMENT, never reused).
- `processed_trade_count` is no longer used as an identity: it restarted
  after a reset or restart and silently suppressed new alerts.
- With a market bar: at most one alert per symbol, market type, strategy,
  direction, session date and 1-minute bar. Without one: the stable event
  identity. The identity is stored in the alert payload (`alert_identity`).

### Quote-derived Time-at-Price Profile

`GET /market-profile/tpo/{broker_symbol}?session_date=YYYY-MM-DD&segment=new_york_rth|analytical_day`

- **Read-only.** It never writes to the database and needs no API key.
- Uses only genuine MT5 quotes for that exact broker symbol (`source`
  `mt5:<broker symbol>`, `data_quality` broker, `event_type` quote). Test,
  manual and synthetic rows are excluded, and USTEC is never mixed with
  USTECH100M.
- **Not a volume profile.** No volume, CVD or aggressor data is used or
  produced.

**Calculation** (pure module `backend/services/tpo_profile.py`):

- **Exact integer prices.** Prices become exact integer ticks. A price off
  the tick grid is excluded, never rounded.
- **Half-tick midpoint.** The midpoint is kept in half-ticks (`bid_ticks +
  ask_ticks`) and never rounded.
- **Rows.** `row = floor(mid_half_ticks / (2 x ticks_per_row))`. A midpoint
  exactly on a row edge belongs to the upper row.
- **Periods.** Each 30-minute period marks every row between its lowest and
  highest sampled midpoint, once per row.
- **POC.** The row with the most TPOs. Ties go to the row nearest the
  centre of the profile range, then the lower row.
- **70% value area.** `target = ceil(70 x total / 100)`. Starting from the
  POC, compare the next two rows above with the next two below and add the
  larger pair. If the pairs are equal, add both. If one side has no rows
  left, take the other. The area may overshoot the target.
- **Initial balance** (RTH only). The first two periods.

**Limitations:**

- The poller samples about once per second, so moves between samples can
  be missed.
- Marked ranges assume price passed through the rows in between.
- Quotes are only those the poller stored while it was running.

## Phase 4: dashboard support

### `TRADEPILOT_CORS_ORIGINS`

Comma-separated browser origins allowed to call the API. Unset or empty uses
the defaults (`http://localhost:3000`, `http://127.0.0.1:3000`,
`http://localhost:3001`, `http://127.0.0.1:3001`). `*` is refused because
credentials are allowed; every origin must start with `http://` or `https://`.

```powershell
$env:TRADEPILOT_CORS_ORIGINS = "http://localhost:3000,http://localhost:5173"
```

### New read-only endpoints

| Endpoint | Returns |
|---|---|
| `GET /strategy/catalog` | The three engine strategies: rules, required data, per-instrument availability. `performance` is always `null`: no backtest or live performance exists |
| `GET /market-data/quote-bars/{broker_symbol}?timeframe=1m\|5m\|15m\|1H\|4H&limit=1..500` | Open/high/low/close of the bid/ask midpoint from stored genuine MT5 quotes for that broker symbol only. Bars align to UTC; empty periods are omitted. `sample_count` is the number of stored quote samples, not volume |

Neither endpoint writes to the database or needs the API key.

## MT5 broker server clock offset (`TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS`)

MetaTrader 5 reports tick times in the **broker server's clock**, not in
UTC. A broker whose server runs on UTC+2 reports a tick made at 14:57 UTC as
16:57. TradePilot converts tick times to UTC by subtracting this offset.

| Value | Meaning |
|---|---|
| unset | Every quote is rejected; `/mt5/status` explains why and suggests the offset a fresh tick implies |
| `2`, `3`, `-5`, `5.5`, `5.75` | Server clock offset in hours (whole quarter hours, -12 to +14) |
| anything else | Treated as not configured; the error names the bad value |

```powershell
# Set before starting the backend, in the same PowerShell window:
$env:TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS = "2"
```

To find the right value, check the current offset in your broker's
documentation. You can also run the read-only diagnostic while the market is
open: `python diagnose_mt5_ticks.py` prints "Implied server offset if this
tick is fresh". Many brokers use UTC+2 in winter and UTC+3 in summer.

Protections are unchanged: ticks more than 5 s in the future are rejected,
and ticks older than 60 s are treated as stale.

**Daylight-saving changes.** The offset is never changed automatically.
Quotes are rejected with an error in `/mt5/status`
("MT5 server clock appears to be UTC+3 but … is 2") in two cases:

- a fresh tick only fits a different whole offset, or
- a tick that has just arrived looks stale under the configured offset.

Update the variable and restart the backend.

`GET /mt5/status` includes `broker_clock` with the configured offset and any
configuration error.


## Crypto registry, data engine and analysis

| Variable | Default | Purpose |
|---|---|---|
| `TRADEPILOT_CRYPTO_REGISTRY` | `1` | `0` stops the Elliott discovery pass from feeding the crypto registry |
| `TRADEPILOT_CRYPTO_REGISTRY_DB_PATH` | `crypto_registry.db` next to the platform database | Crypto instrument registry store |
| `TRADEPILOT_CRYPTO_REGISTRY_NAMESPACE` | `default` | Namespace in stable instrument IDs |
| `TRADEPILOT_CRYPTO_DATA_DB_PATH` | `crypto_market_data.db` next to the platform database | Data engine store (candles, streams, health, spreads, events) |
| `TRADEPILOT_CRYPTO_DATA_ENABLED` | `0` | The operator runner `python -m services.crypto_data.run` refuses to start unless this is `1`; it contacts the configured terminal, so it requires approval |
| `TRADEPILOT_CRYPTO_ANALYSIS_ENABLED` | `0` | The crypto Elliott analysis runner `python -m services.elliott_wave.run_crypto_analysis` refuses to start unless this is `1`. It reads stored candles and writes the Elliott store (`TRADEPILOT_ELLIOTT_DB_PATH`); it never contacts MT5 |

APIs:
- `/api/v1/crypto/instruments` (registry; only the flags PUT for analysis and paper needs the API key);
- `/api/v1/crypto/data` (GET only);
- `/api/v1/crypto/analysis` (GET only; 503 when `TRADEPILOT_ELLIOTT_WAVE=0`).

Details: `docs/crypto/`.
