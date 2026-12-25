# Frontend / Browser QA Report (Gate 12)

## Method and limitation

The Claude-in-Chrome extension was not connected. It failed twice with "Browser extension is not connected", so interactive QA through it was **not** possible.

Instead I used **headless Google Chrome**, driven over the DevTools protocol by `qa_browser.mjs` in the scratchpad, with a scratch profile. It renders the real built frontend, clicks navigation and tabs, and records:
- page text;
- screenshots;
- console errors;
- uncaught exceptions;
- network status codes.

It is real browser rendering, but it is scripted, not exploratory. Visual review covered the screenshots I inspected, not every pixel.

### Environments

1. **Isolated QA stack.** Worktree frontend built with `VITE_API_BASE_URL=http://127.0.0.1:8010` and served statically on 127.0.0.1:3010. A second Vite dev server was refused by Vite's command lock, because the user's dev server is running from the same folder. The backend was `qa_server.py` on 127.0.0.1:8010:
   - all databases redirected to the scratchpad;
   - host poller and platform runtime disabled;
   - SIGNAL_ONLY mode;
   - MetaTrader5 order, position and account functions tripwired.

   Its Elliott store was filled by the real Scanner from genuine MT5 bars.
2. **The user's running app** (127.0.0.1:3000 → 8000). I did a read-only page walk: navigation and tabs only. Order and scan buttons were never clicked. This backend serves pre-remediation code, as noted in the safety report.

## Results: Elliott Wave page (isolated stack)

| View | Result |
|---|---|
| Header | "Analysis only · No orders · Evidence scores are not probabilities"; Mode ANALYSIS_ONLY; background scanner off (opt-in); Discovered 13; Coverage 100% |
| Scanner | Table of all streams with status, freshness ("unknown": no broker offset), last bar (UTC), count, stage, direction, alternates, zone, invalidation, score. Filters rendered. |
| Analysis, empty state | "Choose an instrument. Open a symbol from the Scanner tab." |
| Analysis, EURUSD D1 | Chart rendered ("Price chart for EURUSD D1 with 1 wave labels"). Classic VIABLE, primary C12 with rule findings, children, relative degree ("absolute Elliott degree not inferred"). Disputed interpretations listed as "unranked; not valid counts". |
| Modern profile | M02 primary; pending rule CBEYOND shown as PENDING with its reason; research setup labelled "simulation only" |
| MTF Matrix | All 9 frames. Missing frames NOT_AVAILABLE. Links UNKNOWN. **Defect found:** frames labelled fresh/stale on broker-clock times. Fixed (DEF-V3); after the fix every frame reads "unknown". |
| Trajectories | Primary and alternates with zones, bar windows ("closures not modelled"), confirm and invalidate conditions, expiry state |
| Alerts centre | Category filter, unread and preview toggles, 757 unread (see `ALERT_VALIDATION_REPORT.md`), acknowledge/snooze/resolve controls |
| Coverage | Counters, by category and timeframe, mapping conflicts "None detected", universe events, known limitations |
| **Offline** (QA backend stopped) | Every view showed "Could not load data. Cannot reach the TradePilot backend at http://127.0.0.1:8010. Is it running? Retry". 0 exceptions. |
| Console | 0 uncaught exceptions and 0 console errors in the online, offline and live-app runs |

**Stale state:** shown per stream as freshness "unknown" (offset not configured). A UTC-basis stale render was not exercised, because no UTC-basis feed exists.

## Results: existing pages (AMT / Fabio Order Flow and others)

| Page | User's app (3000 → 8000) | Isolated stack |
|---|---|---|
| Order Flow | Renders: "CFD order flow unavailable · quote-derived Time-at-Price Profile", provenance table | Same |
| Strategy Centre | Renders: AMT live state, catalog, Elliott card | AMT panel shows "Could not load data". **Caused by my tripwire**: `account_info` is blocked inside `amt_service`/`candle_service` on the QA server, which produced a 500 without CORS headers. Not an app defect. |
| Charts / Market Watch | Render. Quotes show "error"/"—" because markets are closed and the host `/health` is degraded (no ticks). | Same, plus tripwire 500s |
| Overview | Renders, verified DEMO account banner, "SIGNAL_ONLY: no orders" | Account panel blocked by my tripwire |

The masked account identifier shown on the live Overview was redacted from the saved QA report, and those screenshots were deleted.

## Frontend gates (worktree `frontend-vite`)

| Command | Result | Exit |
|---|---|---|
| `npm.cmd test` | 43 tests, 43 pass, 0 fail, 0 skipped | 0 |
| `npm.cmd run lint` (`tsc --noEmit`) | clean | 0 |
| `npx.cmd vite build --outDir <scratch>` | built | 0 |

No frontend source was changed in this phase.
