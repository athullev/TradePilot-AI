# Elliott Wave Intelligence: operator notes

Analysis and alerting only. No endpoint, job or UI control can place, check or modify an order.
The MT5 port refuses `order_send`, `order_check`, `positions_get`, `orders_get`, `initialize`,
`login` and `account_info`.

## Switches (environment variables)

| Variable | Default | Effect |
|---|---|---|
| `TRADEPILOT_ELLIOTT_WAVE` | `1` | `0` disables the whole API (HTTP 503) and the scanner. Other features are unaffected. |
| `TRADEPILOT_ELLIOTT_SCANNER` | `0` | `1` starts the background scanner with the backend. |
| `TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT` | `0` | `1` lets the port call `symbol_select`, which adds symbols to Market Watch. |
| `TRADEPILOT_ELLIOTT_DB_PATH` | `<data dir>/elliott_wave.db` | Elliott store location. It can never be `tradepilot.db` or `trading.db`. |
| `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS` | unset | Existing setting. When set, bars are converted to UTC. Otherwise they are labelled `BROKER_SERVER_CLOCK`. |
| `TRADEPILOT_API_KEY` | unset | Existing setting. When set, every Elliott write (scan trigger, config, alert actions) needs `X-API-Key`. |

## Run

Backend, from the repository root:

```
cd backend
.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

Frontend, from `frontend-vite`:

```
npm run dev
```

Open http://localhost:3000, set the data mode to **live** in Settings, and choose
**Intelligence → Elliott Wave**.

Notes:

- The existing backend also starts its own MT5 market-data poller and platform runtime, as before
  this feature. That poller initializes the terminal and selects its configured symbols. This is
  pre-existing behaviour, unchanged by this feature.
- To keep the platform runtime off while evaluating, set `TRADEPILOT_PLATFORM_RUNTIME=0`.
- Keep `TRADEPILOT_EXECUTION_MODE` at its default, `SIGNAL_ONLY`.

## Scanner

The full universe on the probed terminal is 13,087 symbols. One complete pass over D1, H4 and H1
takes several hours of compute, so start narrow.

Limit the universe first:

```
PUT /api/v1/elliott-wave/scanner/config
{"include": ["EURUSD", "GBPUSD", "XAUUSD", "US30*"], "timeframes": ["D1", "H4", "H1"], "batch_size": 25}
```

Or select by category:

```
{"categories": ["FX", "METALS", "INDICES"]}
```

Run one batch, or a full pass:

```
POST /api/v1/elliott-wave/scanner/run   {"discover": true}
POST /api/v1/elliott-wave/scanner/run   {"discover": true, "full": true}
```

- Discovery always records the **whole** universe. Excluded symbols remain listed with their
  reason.
- Batches resume from a cursor stored in `ew_scan_runs`.
- A stream is rescanned only after a new bar has closed.

## API (read-only unless marked *write*)

| Endpoint | Purpose |
|---|---|
| `GET /api/v1/elliott-wave/status` | Mode, MT5 state, versions, manifest digests, rulebook consistency |
| `GET /instruments`, `GET /instruments/{symbol}`; `PATCH /instruments/{symbol}` (*write*) | Universe; exclude or prioritize |
| `GET /scanner/results`, `/scanner/coverage`, `/scanner/status`; `GET`/`PUT` (*write*) `/scanner/config`; `POST /scanner/run` (*write*) | Scanner |
| `GET /analysis/{symbol}/{tf}` (`?snapshot_id=`, `?as_of=`), `/analysis/{symbol}/{tf}/history` | Immutable snapshots |
| `POST /analysis/adhoc` (*write*) | Analyse supplied bars; nothing is stored |
| `GET /mtf/{symbol}?profile=classic\|modern` | Multi-timeframe matrix |
| `GET /scenarios`, `/scenarios/{id}/revisions` | Trajectories and revision history |
| `GET /alerts`; `POST /alerts/read\|acknowledge\|snooze\|resolve` (*write*); `GET`/`PUT` (*write*) `/alerts/preferences`; `GET /alerts/delivery` | Alerts Centre |
| `GET /diagnostics` | Coverage, universe events, problem streams, limitations |

All paths after the first row are relative to `/api/v1/elliott-wave`.

## Recovery

- **Feature off:** set `TRADEPILOT_ELLIOTT_WAVE=0` and restart. The Elliott API returns 503, no
  scanner thread starts, and the rest of the platform runs as before.
- **Full rollback:** stop the backend and move `elliott_wave.db` aside. No other database
  contains Elliott data. Nothing is purged automatically.
- **Alert delivery failures** do not stop scanning. Check `GET /alerts/delivery`. An alert is
  marked FAILED after 5 attempts with backoff.
