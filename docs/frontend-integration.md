# Vite dashboard ↔ FastAPI integration (Phase 4)

The primary dashboard is `frontend-vite/` (Vite + React + TypeScript). The
Next.js app in `frontend/` is unchanged.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | FastAPI backend URL |
| `VITE_DATA_MODE` | `live` | `live`: real backend data. `mock`: labelled simulated data only, no backend requests |

Both can be overridden at runtime on the **Settings** page (stored in this
browser only). The backend allows browser origins listed in
`TRADEPILOT_CORS_ORIGINS` (comma-separated; default `http://localhost:3000`,
`http://127.0.0.1:3000`, `http://localhost:3001`, `http://127.0.0.1:3001`).

## Running locally (Windows PowerShell)

```powershell
# Terminal 1: backend (from the repository root)
cd backend
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000

# Terminal 2: dashboard
cd frontend-vite
npm run dev        # http://localhost:3000
```

## How every value is labelled

| Badge | Meaning |
|---|---|
| **Live MT5** | Read from the MT5 terminal by the backend (read-only) and fresh (≤ 60 s) |
| **Stale** | Real MT5 data older than the freshness limit (market closed or MT5 disconnected) |
| **Quote-derived** | Calculated from stored MT5 bid/ask quotes (midpoint candles, EMA of midpoints, Time-at-Price Profile) |
| **Simulated** | Sample or mock data; never real account or market data |
| **Unavailable** | The data does not exist for this instrument (for example CFD volume, CVD, order flow) |

In mock mode a banner on every page states that the data is simulated.

## Page → data source

| Page | Live mode |
|---|---|
| Top bar / sidebar | `/health`: backend, MT5 connection and quote freshness |
| Overview | Live quote cards from `/mt5/status`; performance panels kept but labelled **sample data, not your account** |
| Market Watch | `/mt5/status` bid/ask, spread, tick age, broker spec; change, VWAP, volume and delta shown as unavailable |
| Charts | `/market-data/quote-bars/{USTEC\|US30}` midpoint candles + EMA 20 of midpoint closes; VWAP and volume disabled |
| Order Flow | CFD footprint/CVD/tape **unavailable** (text from `/order-flow/summary`); `/market-profile/tpo/{symbol}` Quote-derived Time-at-Price Profile |
| Alerts | Backend strategy alerts from `/alerts` (read-only); local rules stay in the browser and are not monitored |
| Strategy Centre | `/strategy/catalog`: rules, required data, availability; **no performance figures** |
| Paper Trading | Browser-only simulation with virtual capital; never sent to any broker; starts empty in live mode |
| Risk Management | Local calculator, CME futures specs, sample account values |
| Settings | Data mode, API URL, list of endpoints used and features without backend support |

## Symbols

| Dashboard | MT5 broker symbol | Stored canonical symbol |
|---|---|---|
| NAS100 | `USTEC` | `NASDAQ_CFD` |
| US30 | `US30` | `US30_CFD` |

These are CFDs. NQ / YM futures specifications are never applied to them.

## Requests

The dashboard only issues `GET` requests. Shared resources are fetched once
per interval no matter how many components use them, and polling pauses while
the browser tab is hidden: status 5 s, alerts 30 s, candles 30 s, TPO 60 s,
strategy catalog once.

## Tests

```powershell
cd frontend-vite
npm run lint       # tsc --noEmit (the project's lint step; no ESLint is installed)
npm test           # node:test via tsx
npm run build
```

Backend contract tests that pin the fields the dashboard reads:
`tests/test_frontend_contract.py`.
