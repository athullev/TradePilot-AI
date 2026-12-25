# Frontend Release QA Report (Phase 6)

**Base:** `17dcd6e` (Phase 5). **Status:** PASS in the isolated environment. The user's frontend (:3000) and backend (:8000) were neither stopped nor changed.

## 1. Defects found and fixed

| ID | Severity | Defect | Fix |
|---|---|---|---|
| FE-1 | **High** (stale shown as current) | The scanner's Freshness column used only the boolean `stale`. A MARKET_CLOSED stream has `stale = false`, so **closed or unverified data was labelled "fresh"**. | The API row now carries the Phase 3 `freshness`, `lag_bars`, `quote_age_seconds` and `time_basis`. `freshness()` maps the backend state, and a bare `stale: false` now gives **unknown**, never fresh. Text labels, never colour only: ● Live (advancing), ○ Current (not advancing), ◐ Delayed, ✕ Stale, ■ Market closed (historical), ? Unknown, and ? Unknown (broker UTC offset not set). A tooltip shows the history lag and the quote age. |
| FE-2 | Medium | The alert centre did not know the Phase 2 states or priority. BASELINE, EXPIRED and SUPERSEDED alerts were not viewable, and actions were offered on them. | **View** selector: Active (default), Baseline (first scan, not notified), Superseded, Expired, Resolved, Full history. **Priority** filter (all, P1–P2, P1) and chips (P1 urgent, P2 important, P3 info). Each state is explained in text, and the expiry time is shown. Acknowledge, snooze and resolve appear only on active alerts. The empty active view explains where baseline conditions went. |
| FE-3 | Medium (mobile) | At 390 px the Elliott page widened to **496 px**: the six-tab control is about 480 px. Horizontal scroll appeared and the fixed bottom navigation was pushed off-screen. | The tabs scroll inside a `max-w-full overflow-x-auto` container on the Elliott page only; the shared primitive is unchanged. |

**Unit-test contract change.** `freshness({stale: false, stream_state: 'ANALYSED'})` now returns `'unknown'` instead of `'fresh'`. This is stricter and follows "never label unknown freshness as fresh."

## 2. Isolated browser QA

| Component | Setup |
|---|---|
| API | Worktree FastAPI on **127.0.0.1:8010**. All databases in the scratchpad. |
| In-process `MetaTrader5` | `initialize` and `terminal_info` stubbed: no attach. Order, position and account functions tripwired. |
| Elliott isolated worker | Pre-installed with the **synthetic** `FakeBackend`; the status shows build 9999. |
| UI | Static build on 127.0.0.1:3010. |
| Browser | Headless Chrome, scratch profile, CDP port 9333. |

**Harness defects found during QA, both fixed in the scratch harness:**
- Since Phase 1, the Elliott worker is a spawned process, so the old harness's in-process tripwires no longer reached it.
- Without a `__main__` guard, the spawned worker re-imported the QA script and tried to bind :8010 a second time.

Neither touched the real terminal: the worker's copy also ran the stubs, and it exited on the bind error.

**Data:**
- The real Scanner ran offline over the cached genuine MT5 bars: 13 symbols, 52 streams.
- All 52 streams are `UNKNOWN_OFFSET`, which is correct because no broker offset is configured.
- To exercise every display state, **synthetic states were injected into 6 rows of the scratch DB only**: LIVE, FRESH, DELAYED, STALE, MARKET_CLOSED and NO_QUOTE.
- Also injected: 3 SUPERSEDED alerts, 3 EXPIRED alerts and 1 P1 alert.

| Check | Desktop 1500×1000 | Mobile 390×844 |
|---|---|---|
| Freshness labels: each of the 6 states once; 46 × "Unknown (broker UTC offset not set)" | ✔ | ✔ |
| No stale, closed or unknown stream labelled live | ✔ | ✔ |
| Active alerts: 3 NEW, chips P1 and P3, actions on all 3 | ✔ | ✔ |
| Baseline view: 200 shown (limit), state text "not notified", **0 with actions** | ✔ | ✔ |
| Superseded view: 3; Expired view: 3; no actions | ✔ | ✔ |
| Priority P1 filter: exactly the 1 P1 alert | ✔ | ✔ |
| Horizontal overflow (scrollWidth = viewport) on Scanner, Analysis (EURUSD open), MTF, Trajectories, Alerts, Coverage | ✔ 1494 ≤ 1500 | ✔ 390 = 390 (was 496) |
| JS exceptions / console errors / failed requests | 0 / 0 / 0 | 0 / 0 / 0 |
| API response codes | all 200 | all 200 |

Screenshots are in the scratchpad `qa_shots\phase6b_*`, `phase6t_*` and `phase6m2_*`. The provisional, disputed and invalidated displays were validated in the previous phase (`FRONTEND_QA_REPORT.md`) and are unchanged.

**Observation (not changed):** the global top bar ("MT5 disconnected", from the platform's in-process connection) and the Elliott status strip ("MT5: CONNECTED", from the isolated worker) measure **different connections**. They disagreed in QA by construction. In production they should agree; a disagreement means one path is broken. Unifying them is future UX work.

## 3. Automated checks

| Check | Result |
|---|---|
| `npm run lint` (`tsc --noEmit`) | exit 0 |
| `npm test` | **45 passed**, 0 failed |
| `npm run build` | exit 0 |

New unit tests:
- freshness follows the backend state and never shows closed or unverified data as live;
- alert states and priority are explained in text, and only active alerts are actionable.

## 4. Not covered

- Real-time behaviour with an advancing market (Phase 8, BLOCKED).
- Screen-reader walkthrough. Text labels and `aria` labels exist, but no assistive-technology run was made.
- Browsers other than Chrome.
