# Elliott Wave Intelligence: Final Runbook (analysis only)

The Elliott feature cannot place, check, modify or copy orders. Do not set `TRADEPILOT_EXECUTION_MODE` to anything other than `SIGNAL_ONLY` for analysis work. That variable belongs to the host platform, not to Elliott.

## 1. Start the backend (PowerShell)

```
Set-Location "C:\Users\Athul T V\TradePilot-AI-worktrees\elliott-wave-intelligence\backend"
$env:TRADEPILOT_EXECUTION_MODE = 'SIGNAL_ONLY'
$env:TRADEPILOT_API_KEY = '<choose a local key>'   # enables write protection; never commit it
& "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe" -m uvicorn main:app --host 127.0.0.1 --port 8000
```

**Restart an already-running backend** after pulling these changes. A backend started before remediation reports rulebook `fd09f92d` (1.0.0) at `/api/v1/elliott-wave/status`. After a restart it should report `ecf79c04` (1.1.0-proposed).

## 2. Start the frontend

```
Set-Location "C:\Users\Athul T V\TradePilot-AI-worktrees\elliott-wave-intelligence\frontend-vite"
npm.cmd run dev
```

Open http://localhost:3000 and go to **Intelligence → Elliott Wave**. Settings must use the **live** data mode. Mock mode shows "Live backend required".

## 3. Read-only market data

- The MT5 terminal must already be running and logged in by the user. Elliott never initializes or logs in.
- Check `GET /api/v1/elliott-wave/status`. It should show `mode: ANALYSIS_ONLY`, `symbol_select_allowed: false` and `order_functions: none`.
- Set `TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS` to the broker's offset if it is known. Without it, every stream shows freshness "unknown" (`UNKNOWN_OFFSET`), by design.

## 4. Scanner

- **Background scanning is off by default.** `TRADEPILOT_ELLIOTT_SCANNER=1` enables it. Leave it off on a terminal shared with the trading app until throttling and timeouts exist (see the P1 in `FINAL_RELEASE_READINESS_REPORT.md`).
- To scan one batch manually, use "Run scan batch" in the UI or `POST /api/v1/elliott-wave/scanner/run`. Narrow the universe first with `PUT /api/v1/elliott-wave/scanner/config`, using `include` patterns or `categories` (FX, METALS, INDICES), and keep `batch_size` small.
- **Do not** set `TRADEPILOT_ELLIOTT_ALLOW_SYMBOL_SELECT=1`, because it changes Market Watch.

## 5. Alerts

- Alerts are in-app only: Alerts centre plus WebSocket. No Telegram, email or push delivery exists.
- To reduce noise, set category preferences with `PUT /api/v1/elliott-wave/alerts/preferences` before the first scan. The first scan produces about 15 alerts per stream.

## 6. Freshness and quarantine

- A stream whose previously analysed bars change is **QUARANTINED**. The scanner then skips it and raises a DATA_HEALTH alert.
- Inspect quarantined streams with `GET /api/v1/elliott-wave/scanner/quarantine`.
- Release one after checking the data with `POST /api/v1/elliott-wave/scanner/quarantine/release` and body `{"stream_key": "...", "reason": "<at least 10 characters>"}`. The release is logged. Old snapshots stay readable.

## 7. Disable Elliott

Set `TRADEPILOT_ELLIOTT_WAVE=0` and restart the backend. The Elliott API returns 503 and the scanner does not start. AMT, Order Flow and every other feature are unaffected.

## 8. Scanner-failure recovery

1. **Pause** the scanner: unset `TRADEPILOT_ELLIOTT_SCANNER` and restart. Or stop triggering batches.
2. Check `/health` and `/api/v1/elliott-wave/status` for `mt5.state`, and check the Coverage tab under "Streams needing attention".
3. **If the trading app stops responding during a scan, stop the scan first.** History requests for symbols outside Market Watch can stall a shared terminal.
4. Runs resume from the stored cursor after a restart. A run id is not lost.
5. The Elliott store is `TRADEPILOT_ELLIOTT_DB_PATH` (default `data/elliott_wave.db`). It is separate from `tradepilot.db` and `trading.db`, which Elliott refuses to open. Do not delete it without a backup.

## 9. Re-run the tests

Backend, from the worktree root:

```
& "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe" -m pytest tests/elliott_wave -q -p no:cacheprovider
& "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe" -m pytest -q -p no:cacheprovider
```

Frontend, from `frontend-vite`:

```
npm.cmd test
npm.cmd run lint
npm.cmd run build
```

Expected results: 568, 1488 and 43 passing; lint clean; build OK. The tests never touch the production database: `tests/conftest.py` fingerprints it and fails the session if it changes.
