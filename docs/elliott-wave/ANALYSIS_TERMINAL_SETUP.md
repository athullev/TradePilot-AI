# Dedicated Alpari Analysis Terminal: Path Isolation and Manual Setup

**Status:** code implemented and tested. The terminal has **not** been installed, started or contacted by Claude. The live probe has **not** been run.

## 1. What the code does (`TRADEPILOT_ELLIOTT_MT5_PATH`)

- Read **only** by the Elliott isolated worker and the live probe (`terminal_locator.py`). The :8000 backend, master code, the platform poller and the execution service do not read it and were not changed.
- Before connecting, the Windows process list (read-only) must show **exactly one** process whose executable is that exact `terminal64.exe`. Otherwise the result is one of:
  - `PATH_INVALID`: not absolute, not `terminal64.exe`, or missing;
  - `TERMINAL_NOT_RUNNING`: no process at that path;
  - `MULTIPLE_INSTANCES`: several processes at that path.
- `initialize(path=…)` is called only after that check, because it would otherwise start the terminal. After connecting, the worker re-checks:
  - that the same process is still the only match; otherwise `LAUNCH_DETECTED`, and it disconnects;
  - that `terminal_info().path` is the configured folder; otherwise `WRONG_TERMINAL`, and it disconnects.
- It never kills a terminal process.
- Fail closed: an invalid value never falls back to a path-less connection, and the value overrides `TRADEPILOT_ELLIOTT_MT5_ISOLATION=shared`.
- **Residual race (remaining blocker, see 1a):** if the terminal exits in the milliseconds between the check and `initialize`, MetaTrader5 may start it. The post-connect check detects this and disconnects. This cannot be guaranteed away.
- Without the variable, the previous behaviour is unchanged.

## 1a. Review of 2026-12-25: reported path-less initialize, and the process-exit race

**Reported defect: not present.** The report said the constructor calls `mt5.initialize()` without a path before exact-path isolation applies. In commit `16af975` that line is a *removed* line (`-`) of the diff. The constructor sets `path`, `lister` and all state, then calls `_attach()` once. The only path-less call sits under `if self.path is None:` (legacy mode). The production code was not changed. Regression tests were added:

- a strict fake that fails on any `initialize()` other than `initialize(path=<configured>)`, run through the constructor and retries covering every failure class: not running, wrong path, multiple instances, launch detected, failed initialize, wrong folder, invalid path;
- legacy mode from an unset environment still calls `initialize()` with no arguments;
- a static AST check: any `initialize()` without `path=` must sit under `if self.path is None:`.

Both guards were mutation-tested in a scratch copy with the reported defect injected, and both catch it.

**Process-exit race: REMAINING BLOCKER (cannot be eliminated from Python).**

- `MetaTrader5.initialize(path)` opens the given executable when that terminal is not running, and the package has no attach-only mode.
- If the analysis terminal exits between the pre-check and `initialize(path)` (a window of milliseconds), the call can start it.
- Exposure exists only at attach attempts: one when the worker starts, plus re-attach attempts every 5 s while detached. Each attempt calls `initialize` only after the pre-check has seen the exact process running. While attached, no `initialize` is called.
- If it happens, the post-connect check reports `LAUNCH_DETECTED` and disconnects. The started terminal is left running (it is never killed) and must be closed by the operator.
- Started this way, without `/portable`, it would use a separate data folder and would not be logged in.
- The same race is inherent in every MetaTrader5 Python client, including the :8000 backend's path-less `initialize()`.

Possible mitigations (not implemented; operator decision):
1. Accept the residual risk, with the rule "never close the analysis terminal while the probe runs". The probe is short-lived and attaches once.
2. Disable automatic re-attach, so there is one attempt per worker start.
3. Pass `portable=True` with the path, so an accidental start would at least use the portable folder.

Per the operator's rule, **the live probe must not run until this blocker is explicitly accepted or otherwise resolved.**

## 1b. Launch containment and one-shot mode (implemented; replaces the race blocker's mitigation options)

**Deployment decision: Option A.** A separate Windows PC or cloud Windows VPS runs both the analysis terminal and the Elliott worker. Nothing runs on the PC that hosts the :8000 backend.

In exact-path mode (`TRADEPILOT_ELLIOTT_MT5_PATH` set) the worker, **before importing MetaTrader5**:

1. Refuses if MetaTrader5 is already imported.
2. Refuses a **packaged (MSIX / Microsoft Store) Python**, detected by `GetCurrentPackageFullName` returning anything other than 15700.
3. Creates an anonymous job with `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`: `LimitFlags = 0x8` (`JOB_OBJECT_LIMIT_ACTIVE_PROCESS` only; no `BREAKAWAY_OK` 0x800, no `SILENT_BREAKAWAY_OK` 0x1000) and `ActiveProcessLimit = 1`. It then assigns itself to the job.
4. Verifies the job by reading it back from Windows: `IsProcessInJob` is true, the flags are exactly 0x8, the limit is 1, and `ActiveProcesses` is 1.
5. Runs the **launch canary**: `%SystemRoot%\System32\cmd.exe /c exit 0` must be refused by CreateProcess with WinError 1816. A created canary is killed and the worker refuses to continue.
6. On any failure it sends `CONTAINMENT_FAILED` and calls `os._exit(3)`. As a second check, the parent refuses any exact-path worker that does not report verified containment.

**One-shot:** an exact-path gateway starts at most **one** worker (later starts give `ONE_SHOT_EXHAUSTED`), and the backend never re-attaches. One `live_probe` run therefore makes at most one connection attempt. In exact-path mode the probe also refuses unless the isolation health reports verified containment. Legacy mode (variable unset) is unchanged: no containment and unlimited worker starts.

### Empirical results (this PC, Windows 11 build 26300, 2026-12-25; harmless marker children, no MT5)

| Interpreter | Mode | Normal child | Breakaway child | Canary |
|---|---|---|---|---|
| python.org 3.12.10 (not packaged) | control | created, exit 0, **marker written** | created, exit 0, **marker written** | — |
| python.org 3.12.10 | job only | **CreateProcess failed, WinError 1816**; no marker | **WinError 5**; no marker | — |
| python.org 3.12.10 | full (production) | WinError 1816; no marker | WinError 5; no marker | BLOCKED (1816) |
| Store Python 3.12 (packaged, the venv here) | job only | **created, exit 0, marker written** (not counted in the job) | WinError 5; no marker | — |
| Store Python 3.12 | full (production) | refused before any job or child: "Packaged (MSIX / Microsoft Store) Python…" | — | — |

What this establishes:
- With a standard interpreter, Windows refused to create the over-limit child at all. Microsoft documents the outcome only as "the process is terminated". The observed behaviour was stronger, and the canary re-checks it on every worker start.
- Children of a packaged Python that live outside the package escaped the job. Exact-path mode therefore **cannot run on this PC's venv**, by design, and the deployment machine must use python.org Python.

### Remaining limitations
1. These results are from one machine and one Windows build. On the deployment machine they are re-checked at every worker start by the canary, but MetaTrader5's own launch path has not been observed. That would need a deliberate, approved test there: terminal not running, contained worker calls `initialize(path)`, expect `False` and no new terminal process.
2. Job objects cover processes created by the contained process. A launch done on its behalf by another process (a broker or service) would not be covered. The static strings of `_core.pyd` show `CreateProcessW` and no ShellExecute, but this cannot be proven from a closed binary.
3. If the terminal exits at the instant of attachment, the expected outcome is a failed connection (no launch). The run ends, and the operator starts a new confirmed run.
4. The parent's second check, rejecting an exact-path worker that reports no containment, is verified by code review only; a real worker cannot be made to skip containment.
5. Exact-path mode on a shared, long-running gateway (API or scanner) is also one-shot for the life of that process.

### Recommended deployment (Option A)

| Item | Minimum | Recommended |
|---|---|---|
| OS | Windows 10/11 Pro or Windows Server 2019+ (64-bit), fully patched | Windows Server 2022 or 2025 |
| CPU / RAM | 2 vCPU / 4 GB | 2–4 vCPU / 8 GB (if the full scanner or backend also runs there) |
| Disk | 60 GB SSD | 80 GB SSD |
| Python | **python.org 3.12 x64, not the Microsoft Store build**, with a venv created from it | Same; MetaTrader5 package pinned to 5.0.6231 |
| MT5 | One portable Alpari install at `C:\MT5\Alpari-Analysis`, investor login, Algo Trading off, Market Watch = BITCOIN | No other MT5 installs on the machine |
| Clock | Windows Time service syncing (the offset measurement assumes an accurate host UTC clock) | — |
| Access | RDP restricted by IP allowlist or VPN, strong password and MFA; outbound internet only; no inbound TradePilot API | A dedicated non-admin Windows user runs the terminal and the worker |
| Software | A clone of this branch at a reviewed commit; only `live_probe` and later the scanner; **no execution service, no master password, no production database** | — |
| Data flow | Probe writes `live_probe_report.json`, copied back manually | — |

## 2. Manual installation (operator only)

Do not type any password into chat, files or scripts. Claude never reads, prints or stores credentials.

1. **Download** the MetaTrader 5 installer for Windows from Alpari's official website only. Before running it, right-click the file, open Properties > Digital Signatures, and confirm the publisher is a valid MetaQuotes or Alpari signature.
2. **Install into a new folder:** in the installer, click **Settings** and set the folder to `C:\MT5\Alpari-Analysis`.
   - Never choose `C:\Program Files\MetaTrader 5`. If the installer offers to update an existing installation, cancel.
   - A folder outside Program Files lets portable mode write its data next to the program.
3. **If the installer starts the terminal automatically at the end, close it** without logging in. That first start creates a separate data folder for the new path under `%APPDATA%\MetaQuotes\Terminal`. It does not affect the existing folder `D0E8209F…`.
4. **Create a shortcut** with target `"C:\MT5\Alpari-Analysis\terminal64.exe" /portable` and start the terminal only through it.
   - Check: File > Open Data Folder must open `C:\MT5\Alpari-Analysis`.
5. **Log in read-only:** File > Login to Trade Account. Enter the demo account number, the **investor (read-only) password**, and server `Alpari-MT5-Demo`.
   - The investor password comes from Alpari's demo account confirmation or your Alpari personal area.
   - Do not use the master (trading) password in this terminal.
   - Changing the investor password (Tools > Options > Server) is an account change that only you should decide on.
6. **Confirm read-only mode:** the Toolbox > Journal should show the authorisation on `Alpari-MT5-Demo`, and trading controls should be unavailable (exact wording varies by build). Do not place, test or "try" any order.
7. **Keep Algo Trading off:** the toolbar's Algo Trading button must be disabled. Under Tools > Options > Expert Advisors, leave "Allow algorithmic trading" unchecked. Market data reads do not need it.
8. **Market Watch:** close extra charts, right-click Market Watch > Hide All, then use Symbols to show only `BITCOIN`.
9. **Leave the existing terminal (PID 17992) and the :8000 backend running.** Do not change or restart either.

## 3. Before any connection (requires approval)

1. With approval, Claude checks the process list only (no terminal contact): one process from `C:\MT5\Alpari-Analysis\terminal64.exe`, and PID 17992 unchanged.
2. Record the :8000 backend's `/health` MT5 status before and after any probe. While two terminals run, that backend's own path-less reconnects could bind to the analysis terminal. It cannot trade there (investor login), but restarting it is your decision.
3. Only with separate approval, set the variable **in the probe shell only**, never system-wide and never in the :8000 shell:

```powershell
$env:TRADEPILOT_ELLIOTT_MT5_PATH = "C:\MT5\Alpari-Analysis\terminal64.exe"
Set-Location "C:\Users\Athul T V\TradePilot-AI-worktrees\elliott-wave-intelligence\backend"
& "C:\Users\Athul T V\TradePilot-AI\backend\.venv\Scripts\python.exe" -m services.elliott_wave.live_probe `
    --symbol BITCOIN --timeframes H1,H4,D1 --i-confirm-read-only-probe --out live_probe_report.json
```

## 4. Tests

| Suite | Result |
|---|---|
| `test_terminal_path_isolation.py` (new: wrong path, missing, multiple, disconnected, launch race, wrong folder, re-attach, legacy, guard, shared override, probe gate) | 31 passed |
| `test_process_containment.py` (empirical marker children, job flags, breakaway refusal, packaged-Python refusal, canary, fail-closed steps, worker exit, one-shot, legacy) | 25 passed |
| Targeted (path, probe, isolation, read-only boundary) | 124 passed |
| Full repository | **1668 passed**, 0 failed |
