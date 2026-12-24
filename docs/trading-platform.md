# TradePilot AI: MT5 demo trading platform

This is the guide to the trading platform added on branch `feature/mt5-demo-trading-platform`. It covers:
- what each part does and where it lives
- how to start it (with exact PowerShell commands)
- how the account is verified
- how signals and demo orders flow
- what is not possible with the current broker data, and why

> **Safety summary.**
> - The platform starts in **SIGNAL_ONLY** mode, where it never sends orders.
> - Demo orders are sent only in **DEMO_AUTO** mode, and only to an account that MT5 itself reports as a demo account (`trade_mode == 0`).
> - **LIVE_AUTO does not exist in this build.** Requesting it falls back to SIGNAL_ONLY.
> - Every order has a protective stop loss and passes the full set of risk checks.
> - The emergency kill switch can always be activated.

---

## 1. Architecture

```
MT5 terminal (already open, logged in)
   │  MetaTrader5 Python API (one lock: services/mt5_gateway.MT5_LOCK)
   ▼
mt5_gateway.MT5Gateway ── the only module allowed to call order_send (send_order, execution_service only)
   │                       server-clock → UTC conversion (TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS)
   ├── account_service      account identity, demo verification, permissions, health
   ├── instrument_service   discovery of all symbols, search, watchlist, quotes (watchlist only)
   ├── candle_service       broker OHLC M1–D1, cache, incremental refresh, gap list
   ├── amt_service          Market Profile (TPO), value area, migration, regime, provenance
   ├── signal_service       signal lifecycle + history (trading.db)
   ├── risk_controls        risk settings, position sizing from broker specs, kill switch
   ├── execution_service    pre-trade checks, demo orders, reconciliation, recovery
   ├── analytics_service    metrics from genuine account deals
   ├── notification_service WebSocket hub + persistent notifications (trading.db)
   ├── trading_pipeline     AMT analysis → strategy engine → signal lifecycle → (DEMO_AUTO) execution
   └── platform_runtime     background thread: quotes 1 s, account 2 s, reconcile 3 s, analysis 60 s
api_platform.py            REST + WebSocket endpoints (included by main.py)
frontend-vite/             dashboard (React + Vite)
```

**Databases**
- **Market database:** `data/tradepilot.db`, the existing production database. The platform does **not** write new tables to it. The existing quote poller keeps working as before.
- **Trading database:** `trading.db`, next to the market database or at `TRADEPILOT_TRADING_DB_PATH`.
  - It holds the watchlist, settings, signals, orders and notifications.
  - The code refuses to open the market database, or any file named `tradepilot.db`, as the trading database.
- **Tests:** they use temporary databases only, and a guard fails the run if the production database changes.

## 2. Install

Nothing new needs installing. The platform uses packages that are already in `backend/.venv`: fastapi, uvicorn, MetaTrader5, numpy and websockets. The frontend uses only existing dependencies.

## 3. MT5 setup (manual, one time)

1. Open the MetaTrader 5 terminal and log in to your **demo** account (currently `MetaQuotes-Demo`).
2. Keep the terminal open; the backend uses its existing session. The backend never asks for or stores your password.
3. **Only if you want demo orders:** click **Algo Trading** in the MT5 toolbar so it turns green.
   - Also check **Tools → Options → Expert Advisors → "Allow algorithmic trading"**.
   - While Algo Trading is off, the platform reports it and refuses every order. TradePilot never changes this setting itself.

## 4. Broker clock (UTC offset)

MT5 reports times in the broker's server clock, not UTC. `MetaQuotes-Demo` is **UTC+2**. Set:

```powershell
$env:TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS = "2"
```

- Without this setting, quotes are marked invalid, and candles and AMT refuse to run. The platform never guesses the offset.
- `GET /mt5/status` shows the broker clock in use.
- If the broker moves to summer time (UTC+3), quotes will look one hour in the future and be rejected. Set the value to `3` when that happens.

## 5. Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS` | (none) | Broker server clock offset from UTC. **Required.** `2` for MetaQuotes-Demo |
| `TRADEPILOT_EXECUTION_MODE` | `SIGNAL_ONLY` | `SIGNAL_ONLY` or `DEMO_AUTO`. `LIVE_AUTO` is refused |
| `TRADEPILOT_API_KEY` | (none) | Protects write endpoints (header `X-API-Key`). **Required in DEMO_AUTO** to change risk settings |
| `TRADEPILOT_TRADING_DB_PATH` | `data/trading.db` | Location of the trading database |
| `TRADEPILOT_PLATFORM_RUNTIME` | `1` | `0` disables the background runtime (quotes, reconciliation, analysis) |
| `TRADEPILOT_CORS_ORIGINS` | localhost:3000/3001 | Allowed dashboard origins |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Backend URL used by the dashboard |
| `VITE_DATA_MODE` | `live` | `live` = real backend data; `mock` = labelled simulated data |

## 6. Start the platform (PowerShell)

Open **two** PowerShell windows in the repository root (`C:\Users\Athul T V\TradePilot-AI`). Close any backend that is already running on port 8000 first: press `Ctrl+C` in its window.

**Window 1: backend, signals only (safe default)**

```powershell
cd "C:\Users\Athul T V\TradePilot-AI\backend"
$env:TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS = "2"
$env:TRADEPILOT_EXECUTION_MODE = "SIGNAL_ONLY"
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Window 1 (alternative): backend with automated DEMO orders**

```powershell
cd "C:\Users\Athul T V\TradePilot-AI\backend"
$env:TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS = "2"
$env:TRADEPILOT_EXECUTION_MODE = "DEMO_AUTO"
$env:TRADEPILOT_API_KEY = "choose-a-long-random-phrase"   # type your own; do not share it
.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Window 2: dashboard**

```powershell
cd "C:\Users\Athul T V\TradePilot-AI\frontend-vite"
npm run dev
```

Open http://localhost:3000. If you set an API key, enter it under **Settings → Backend API key**. It is kept for the browser tab session only.

**Quick checks from PowerShell**

```powershell
Invoke-RestMethod http://127.0.0.1:8000/account | Select-Object status, account_type, server, balance
Invoke-RestMethod http://127.0.0.1:8000/execution/status | Select-Object -ExpandProperty mode
```

## 7. Account verification

- **Demo check:** an account counts as demo **only** when MT5 reports `trade_mode == 0` (DEMO). The server name (e.g. "Demo") is recorded as supporting evidence but never decides on its own.
  - Contest (`1`) and real (`2`) accounts are never treated as demo.
  - A real account is shown in red and every automated order is refused.
- **Identity lock:** the first verified identity is locked for the backend process. The lock is a salted hash of login and server; the login itself is never stored in plain text.
  - If the terminal switches to a different account, the platform reports **identity changed** and blocks execution until the backend restarts.
  - It never switches accounts itself.
- **Masking:** the login is shown masked, e.g. `11*****70`.

## 8. Instruments and market data

- **Discovery:** all symbols the terminal exposes are discovered (13,087 on MetaQuotes-Demo) and cached for 10 minutes. You can search by symbol or description, filter by category, and show tradable instruments only.
- **Streaming:** only **watchlist** instruments are streamed (maximum 30). They are seeded with USTEC and US30. Use Add / Remove / Favourite in Market Watch.
- **Candles:** these are **broker OHLC** from MT5 `copy_rates`, M1 to D1, converted to UTC.
  - They are cached and refreshed incrementally, at most once per second.
  - Gaps such as weekends and closures are **listed, never filled**.
  - `tick_volume` is a count of quote updates, not traded volume. Real volume is shown only when the broker provides it (> 0).
- **Quote-midpoint candles:** the older USTEC/US30 bars built from stored quotes are still available. Choose **Charts → Quote midpoint**. They are labelled as quote-derived, never as broker OHLC.

## 9. External data sources (investigated, none integrated)

| Option | Real-time? | Aggressor (buy/sell) trades? | Cost / licence |
|---|---|---|---|
| MT5 MetaQuotes-Demo | Yes (quotes) | **No:** `COPY_TICKS_TRADE` returns 0 trades for indexes and stocks | Free with the demo account |
| Databento (CME Globex MDP3: NQ, YM) | Yes | Yes, per-trade aggressor side | Paid (usage-based or subscription) |
| CME Group real-time data | Yes | Via licensed feeds | Licensed exchange fees; CME narrows its non-professional definition from 1 March 2027 |
| TradingView free tier | Delayed | No | Free (delayed) / paid real-time |
| Free CFD tick datasets | Historical | No (bid/ask only) | Varies |

**Decision:**
- No free source provides genuine real-time aggressor-flagged trades for the Nasdaq-100 or Dow, so nothing was integrated.
- Futures order flow would also differ from the broker's CFD prices, and mixing providers silently is not allowed.
- If you buy a futures feed later, it should be added as a separate, clearly labelled provider.

## 10. Strategy (Auction Market Theory)

- **Source material:** no Fabio Valentini source material exists in this repository.
  - The **original TradePilot strategy engine** (`strategy_engine.py`) is used unchanged, with its three models: mean reversion, trend following and momentum squeeze.
  - No entry rules or thresholds were invented.
- **What the platform computes from broker data:**
  - Market Profile (TPO) from M30 bars
  - POC and the 70% value area (VAH / VAL)
  - prior vs. current value migration
  - breakout acceptance
  - market regime
- **Provenance:** every metric carries a record of its source, method and availability (Order Flow page → *Data provenance by metric*).
- **Missing order flow:** CVD, delta, footprint, absorption, volume profile and trades-per-second need genuine executed trades.
  - The broker does not provide them, so they are marked **unavailable**. They are never estimated from quotes.
  - Every original model requires at least one of these confirmations, so **no strategy can confirm with the current broker data**.
  - Strategies therefore stay at "awaiting confirmation" or "not eligible", and no signal is published.
  - This is deliberate: "never publish unsupported signals".

**Stop loss / take profit:**
- The original engine has no SL/TP rules. The platform uses a documented **TradePilot default template**, not one taken from source material:
  - **Mean reversion:** stop beyond VAH/VAL plus the instrument buffer; target the POC.
  - **Trend following:** stop back inside value; target a reward-to-risk multiple.
  - **Squeeze:** the instrument buffer.
- The template is shown under every signal table.

## 11. Signal lifecycle

`DETECTED → CONFIRMED → RISK_VALIDATED → PUBLISHED → EXECUTION_ELIGIBLE → EXECUTED / REJECTED → MONITORED → CLOSED → ANALYSED`

- **DETECTED:** a strategy sees a direction. This is recorded for history; there is no alert.
- **CONFIRMED:** the original engine returns `eligible`, meaning all its confirmations are met.
- **RISK_VALIDATED:** the existing RiskManager accepted the entry, stop and target.
- **PUBLISHED:** a notification is sent.
- **EXECUTION_ELIGIBLE / EXECUTED:** these happen in DEMO_AUTO only, after all pre-trade checks pass.
- **MONITORED → CLOSED → ANALYSED:** reconciliation follows the position until the account history shows it closed (SL, TP, manual or other) and records the result.
- **Rules:**
  - Duplicate signals for the same symbol, strategy, direction and session are ignored.
  - Every transition is validated and stored with a timestamp in `trading.db`.

## 12. Execution modes

| Mode | Behaviour |
|---|---|
| `SIGNAL_ONLY` (default) | Analysis and signals only. **No orders.** |
| `DEMO_AUTO` | Published signals become demo orders, after every safeguard passes |
| `LIVE_AUTO` | **Not available.** Requests fall back to SIGNAL_ONLY with a warning |

## 13. Risk controls (checked before every order, in this order)

1. The mode is DEMO_AUTO.
2. The kill switch is off.
3. A fresh account read shows a verified demo account, an unchanged identity, Algo Trading on, and trading allowed.
4. The time is within the allowed trading hours (optional).
5. The symbol's trade mode allows this direction.
6. The quote is fresh (≤ 10 s).
7. The stop loss is on the correct side and respects the broker's minimum distance. **A stop loss is mandatory.**
8. Spread ≤ 10% of the stop distance.
9. Reward-to-risk ≥ 1.5.
10. Risk per trade ≤ the setting (default 0.5%, hard maximum 2%).
11. **Position size** comes from the broker's tick size and tick value, rounded down to the volume step.
    - If the size would fall below the broker minimum, the order is refused, never rounded up.
    - If the broker specification is missing, the order is blocked.
12. Exposure: maximum 3 open positions, maximum 1 per symbol, daily loss ≤ 2%, drawdown ≤ 5%.
13. Margin: checked with `order_calc_margin` against free margin (≤ 90% usage).
14. The filling mode is supported by the symbol.
15. MT5 `order_check` passes. Only then is `order_send` called.

**After the order:**
- **Reconciliation (every 3 s):**
  - detects closures (SL / TP / manual)
  - restores a missing stop loss in DEMO_AUTO
  - raises a critical alert for any unprotected position
  - recovers state after a restart
- **Kill switch:** **activating** it needs no key. **Releasing** it needs the API key when one is configured.
- **Settings:** risk settings live in Strategy Centre / Risk; changing them through the API needs the key in DEMO_AUTO.

## 14. Dashboard pages

- **Overview:** live account card and quotes.
- **Market Watch:** watchlist and instrument discovery.
- **Charts:** broker OHLC with POC/VAH/VAL and position entry/SL/TP lines.
- **Order Flow:** TPO profile plus per-metric provenance.
- **Strategy Centre:** AMT state, strategy switches, execution and kill switch, signal history.
- **Trade Monitor:** positions, TradePilot orders, closed trades.
- **Alerts:** real-time notification history.
- **Analytics:** genuine account metrics, or an empty state.
- **Risk Management:** existing calculator plus the live execution panel.
- **Settings:** API key and browser notifications.
- **Notifications:** the bell in the top bar shows unread notifications, reconnects automatically and resyncs missed ones.
- **Labels:** only genuine MT5 data carries a "Live" badge. Mock mode is clearly labelled as simulated.

## 15. Limitations (current broker and data)

1. **USTEC, US30 and all 26 indexes are trade-disabled** on MetaQuotes-Demo, so they can be analysed but not traded. Forex (126), most metals and about 11,000 Nasdaq stocks are tradable.
2. **No genuine trade ticks** exist for any instrument, so CVD, footprint, delta and volume profile are unavailable, and the original strategies cannot confirm.
3. **Algo Trading is off** in the terminal (at audit time), so demo orders are refused until you enable it.
4. The **MT5 Python API exposes no session times**. Trading hours rely on the broker's trade mode, plus the optional `allowed_hours_utc` risk setting.
5. **Analytics are empty** because the demo account has no closed trades, only the initial deposit.
6. The **broker UTC offset is manual**. Update it when the broker changes clocks.

## 16. Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Quotes "invalid", "future" or "stale" | Set `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS` correctly; markets may be closed |
| Account "unavailable" | The MT5 terminal is not running or not logged in |
| "Algo Trading off in MT5" | Click **Algo Trading** in MT5 (only needed for demo orders) |
| Order refused "trade disabled" | The broker does not allow trading this symbol (e.g. USTEC on MetaQuotes-Demo) |
| Order refused "below minimum volume" | The stop is too wide for the risk percentage; this is intentional |
| 401 on writes | Enter the API key in Settings |
| 403 changing risk in DEMO_AUTO | Start the backend with `TRADEPILOT_API_KEY` set |
| Notification bell amber | The WebSocket is reconnecting; check the backend is running |

## 17. Test results (2026-12-24)

- **Backend:** `pytest` → **920 passed**.
  - This includes 90 trading-platform tests with a mocked MT5 (`tests/fake_mt5.py`).
  - Tests never connect to the real terminal.
  - The production database SHA-256 was identical before and after: `dc650af8…923378f`.
- **Frontend:**
  - `tsc --noEmit` passed.
  - `npm test` → **37 passed** (7 new tests for the notification store and platform helpers).
  - `vite build` succeeded.
- **Live read-only smoke test** against the real demo account, in SIGNAL_ONLY on a separate port:
  - The account was verified as demo, with 13,087 instruments discovered.
  - Watchlist quotes were fresh, USTEC M5 candles were in correct UTC, AMT profiles were computed, and order flow was correctly reported unavailable.
  - The WebSocket sync and ping worked, with 0 positions and empty analytics.
- **Not yet run:** a live demo order. It needs Algo Trading enabled and DEMO_AUTO. See the commands below.

**Run the tests yourself**

```powershell
cd "C:\Users\Athul T V\TradePilot-AI"
.\backend\.venv\Scripts\python.exe -m pytest -q
cd frontend-vite
npm test
npm run build
```

Stop the backend before running the tests, so that nothing writes to the database during the run.
