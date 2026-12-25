"""
Process-isolated, bounded MT5 access for the Elliott subsystem (Phase 1: isolation and stability).

Why a separate process
----------------------
MetaTrader5 Python calls are synchronous IPC calls into the terminal. A thread-level timeout
cannot cancel one: the call keeps running and keeps whatever lock it holds. A history request
for a symbol whose data must first be downloaded can block for many seconds. Validation on
2026-12-25 observed the shared terminal stalling the user's backend for 8–15 s.

``IsolatedMT5Gateway`` therefore runs every Elliott terminal call in one dedicated worker
process:

* **Hard bound:** a call that does not answer within ``call_timeout`` seconds is abandoned and
  the worker process is killed. Killing the process closes its IPC connection, so nothing is
  left running in the backend process.
  *Limitation:* work the terminal has already started on its own side, for example a history
  download, may continue inside the terminal and cannot be cancelled from Python. The scanner
  therefore avoids triggering such downloads; see ``ScannerConfig.hidden_symbol_history``.
* **Serialized:** one request at a time per gateway, so the terminal is never flooded.
* **Throttled:** at least ``min_interval`` seconds between request starts.
* **Circuit breaker:** after a timeout or a worker crash, no request is sent for an exponentially
  growing back-off (``backoff_initial`` doubling to ``backoff_max``). Callers get an immediate
  ``CIRCUIT_OPEN`` error instead of queueing, so there is no retry storm.
* **Bounded retries:** only transient IPC errors (not timeouts) are retried, at most
  ``max_retries`` times, with back-off.
* **Read-only twice over:** the worker refuses every name outside the Elliott read-only
  allowlist, and replaces MetaTrader5 order, position, account and history-deal functions with
  tripwires before it does anything else.

Terminal attachment
-------------------
The worker attaches to the terminal that the user has already started and logged in, by
calling ``MetaTrader5.initialize()`` **without any login, password or server argument**. It
never logs in, never changes account or terminal settings, and calls ``shutdown()`` only for
its own connection. It never starts in a pytest process unless a test injects a backend
explicitly.

With ``TRADEPILOT_ELLIOTT_MT5_PATH`` set (Elliott worker only), the worker targets EXACTLY that
terminal: it connects only if one process runs from that executable path, verifies the connection
afterwards and never falls back to a path-less connection (``terminal_locator``). In that mode the
worker first enters a Windows Job Object that allows no additional process (``process_containment``)
and exits if that cannot be verified, before MetaTrader5 is imported; and the gateway is one-shot:
one worker, one connection attempt, no re-attach.
"""

from __future__ import annotations

import importlib
import logging
import multiprocessing as mp
import os
import sys
import threading
import time as _time
from typing import Any, Callable, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

WORKER_ALLOWED = frozenset({
    "terminal_info", "version", "last_error", "symbols_total", "symbols_get", "symbol_info",
    "symbol_info_tick", "copy_rates_from_pos", "copy_rates_range", "copy_rates_from", "symbol_select",
})
TRIPWIRED = ("order_send", "order_check", "order_calc_margin", "order_calc_profit", "positions_get",
             "positions_total", "orders_get", "orders_total", "history_orders_get", "history_orders_total",
             "history_deals_get", "history_deals_total", "account_info", "login", "market_book_add",
             "market_book_get", "market_book_release")
TIMEFRAME_NAMES = ("M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN1")
REAL_BACKEND = ("services.elliott_wave.mt5_isolation", "metatrader5_backend", {})


class IsolationError(RuntimeError):
    """A call that could not be completed by the isolated worker (timeout, crash, open circuit)."""

    def __init__(self, cls: str, message: str, transient: bool = True):
        super().__init__(message)
        self.error = {"code": None, "class": cls, "transient": transient, "message": message}


# ---------------------------------------------------------------- worker side

def _plain(value: Any) -> Any:
    """Make MetaTrader5 results picklable: named-tuple records become dicts, numpy arrays pass."""
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return value
    if hasattr(value, "dtype"):          # numpy structured array (copy_rates_*)
        return value
    if hasattr(value, "_asdict"):
        return dict(value._asdict())
    if isinstance(value, (tuple, list)):
        return type(value)(_plain(v) for v in value) if isinstance(value, list) else tuple(_plain(v) for v in value)
    return value


class _MetaTrader5Backend:
    """
    ``path`` (from TRADEPILOT_ELLIOTT_MT5_PATH) selects EXACT-PATH mode: connect only to the one
    running terminal at that executable path, never fall back to a path-less connection (see
    ``terminal_locator``), and make exactly ONE connection attempt per worker (no re-attach). The
    worker process is already inside its launch-containment job when this runs (``_worker_main``).
    Without a path the legacy path-less attachment is used.
    ``mt5_module`` and ``lister`` are injection points for tests only.
    """

    def __init__(self, path: Optional[str] = None, mt5_module: Any = None,
                 lister: Optional[Callable[[], Any]] = None) -> None:
        if mt5_module is None:
            import MetaTrader5 as mt5_module  # noqa: WPS433 - only inside the worker process
        mt5 = mt5_module

        def trip(name: str) -> Callable[..., Any]:
            def refuse(*_a: Any, **_k: Any) -> Any:
                raise PermissionError(f"MetaTrader5.{name} is disabled in the Elliott read-only worker.")
            return refuse

        for name in TRIPWIRED:
            if hasattr(mt5, name):
                setattr(mt5, name, trip(name))
        self.mt5 = mt5
        self.path = path
        self.lister = lister
        self.attach_error: Optional[Dict[str, Any]] = None
        self.attach_attempts = 0
        self.attached = False
        self._attach()

    def _attach(self) -> None:
        """Attach to the already-running, already-logged-in terminal. No credentials are ever passed."""
        self.attach_attempts += 1
        if self.path is None:
            self.attached = bool(self.mt5.initialize())
            return
        from .terminal_locator import check_terminal, same_folder
        pre = check_terminal(self.path, self.lister)
        if not pre["ok"]:
            self.attached, self.attach_error = False, pre
            return
        # Safe only because the exact process is running: initialize(path) would otherwise START it.
        if not self.mt5.initialize(path=self.path):
            self.attached = False
            self.attach_error = {"class": "INITIALIZE_FAILED", "reason": str(self.mt5.last_error())[:200]}
            return
        post = check_terminal(self.path, self.lister)
        info = self.mt5.terminal_info()
        if not post["ok"] or post["pid"] != pre["pid"]:
            self._disconnect({"class": "LAUNCH_DETECTED", "reason": "The terminal process changed during "
                              "connection (it may have been started); disconnected and not used."})
            return
        if not same_folder(getattr(info, "path", None) if info is not None else None, self.path):
            self._disconnect({"class": "WRONG_TERMINAL",
                              "reason": "terminal_info().path is not the configured terminal's folder; disconnected."})
            return
        self.attached, self.attach_error = True, None

    def _disconnect(self, error: Dict[str, Any]) -> None:
        try:
            self.mt5.shutdown()      # closes this worker's own IPC connection only; never kills a terminal
        except Exception:  # pragma: no cover - best effort
            pass
        self.attached, self.attach_error = False, error

    def constants(self) -> Dict[str, int]:
        return {n: int(getattr(self.mt5, f"TIMEFRAME_{n}")) for n in TIMEFRAME_NAMES
                if hasattr(self.mt5, f"TIMEFRAME_{n}")}

    def call(self, name: str, *args: Any) -> Any:
        # No automatic re-attach in any mode: a failed attachment stays failed for this worker.
        if not self.attached:
            if name == "last_error":
                if self.attach_error is not None:
                    return (-10004, f"{self.attach_error['class']}: {self.attach_error['reason']}")
                return self.mt5.last_error()
            return None
        return getattr(self.mt5, name)(*args)

    def close(self) -> None:
        try:
            self.mt5.shutdown()      # closes this worker's own IPC connection only
        except Exception:  # pragma: no cover - best effort
            pass


def metatrader5_backend(path: Optional[str] = None) -> _MetaTrader5Backend:
    return _MetaTrader5Backend(path=path)


def real_backend_spec() -> Tuple[str, str, Dict[str, Any]]:
    """The real worker backend; EXACT-PATH mode whenever TRADEPILOT_ELLIOTT_MT5_PATH is set (even if invalid)."""
    from .terminal_locator import configured_path
    path = configured_path()
    return REAL_BACKEND if path is None else (REAL_BACKEND[0], REAL_BACKEND[1], {"path": path})


def _contain_or_exit(conn: Any, kwargs: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    EXACT-PATH mode (a ``path`` in the backend kwargs): enter and verify the launch-containment job
    BEFORE anything imports MetaTrader5. On any failure, report and terminate the worker immediately.
    """
    if kwargs.get("path") is None:
        return None
    try:
        from .process_containment import enter_launch_containment
        return enter_launch_containment()
    except Exception as error:
        try:
            conn.send(("init_error", f"CONTAINMENT_FAILED: {type(error).__name__}: {str(error)[:250]}"))
        finally:
            os._exit(3)


def _worker_main(conn: Any, backend_spec: Tuple[str, str, Dict[str, Any]]) -> None:
    module, factory, kwargs = backend_spec
    containment = _contain_or_exit(conn, kwargs)
    try:
        backend = getattr(importlib.import_module(module), factory)(**kwargs)
        consts = backend.constants() if hasattr(backend, "constants") else {}
        conn.send(("ready", consts, containment))
    except Exception as error:  # pragma: no cover - reported to the parent
        conn.send(("init_error", f"{type(error).__name__}: {error}"))
        return
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            break
        if msg is None:
            break
        req_id, name, args = msg
        if name not in WORKER_ALLOWED:
            conn.send((req_id, "forbidden", f"{name} is not permitted in the Elliott read-only worker."))
            continue
        try:
            conn.send((req_id, "ok", _plain(backend.call(name, *args))))
        except Exception as error:
            conn.send((req_id, "error", f"{type(error).__name__}: {str(error)[:300]}"))
    if hasattr(backend, "close"):
        backend.close()


# ---------------------------------------------------------------- parent side

class _Constants:
    """Exposes TIMEFRAME_* values reported by the worker (used by ReadOnlyMT5Port.resolve_timeframe)."""

    def __init__(self, values: Dict[str, int]):
        for name, value in values.items():
            setattr(self, f"TIMEFRAME_{name}", value)


TRANSIENT_ERRORS = ("IPC_SEND_FAIL", "IPC_RECEIVE_FAIL", "IPC_NO_CONNECTION", "IPC_TIMEOUT", "GENERIC_FAIL")


class IsolatedMT5Gateway:
    def __init__(self, backend_spec: Tuple[str, str, Dict[str, Any]] = REAL_BACKEND, *,
                 call_timeout: float = 10.0, start_timeout: float = 30.0, min_interval: float = 0.05,
                 backoff_initial: float = 5.0, backoff_max: float = 300.0, max_retries: int = 1,
                 offset_hours: Optional[float] = None, clock: Callable[[], float] = _time.monotonic,
                 allow_in_tests: bool = False, max_worker_starts: Optional[int] = None):
        self.backend_spec = backend_spec
        self.exact_path = bool((backend_spec[2] or {}).get("path"))
        # One-shot: in EXACT-PATH mode a gateway starts at most ONE worker, so one operator-confirmed run
        # makes at most one connection attempt. A crash or timeout is not followed by a new attempt.
        self.max_worker_starts = 1 if self.exact_path else max_worker_starts
        self.worker_start_attempts = 0
        self.containment: Optional[Dict[str, Any]] = None
        self.call_timeout = call_timeout
        self.start_timeout = start_timeout
        self.min_interval = min_interval
        self.backoff_initial = backoff_initial
        self.backoff_max = backoff_max
        self.max_retries = max_retries
        self.offset_hours = offset_hours
        self.clock = clock
        self.allow_in_tests = allow_in_tests
        self.client: Optional[_Constants] = None
        self._lock = threading.Lock()
        self._proc: Optional[mp.process.BaseProcess] = None
        self._conn: Any = None
        self._req = 0
        self._last_start = 0.0
        self._open_until = 0.0
        self._backoff = backoff_initial
        self.stats: Dict[str, int] = {"calls": 0, "ok": 0, "timeouts": 0, "worker_restarts": 0, "crashes": 0,
                                      "circuit_rejections": 0, "retries": 0, "errors": 0, "forbidden": 0}
        self.last_failure: Optional[Dict[str, Any]] = None
        self._last_status: Optional[Dict[str, Any]] = None

    # -------- lifecycle --------

    def _guard_tests(self) -> None:
        # Compared by module and factory, so an exact-path spec is guarded too.
        if tuple(self.backend_spec[:2]) == REAL_BACKEND[:2] and "pytest" in sys.modules and not self.allow_in_tests:
            raise IsolationError("TEST_GUARD", "The real MT5 worker never starts inside a test process.", False)

    def _start(self) -> None:
        self._guard_tests()
        if self.max_worker_starts is not None and self.worker_start_attempts >= self.max_worker_starts:
            raise IsolationError("ONE_SHOT_EXHAUSTED", "Exact-path mode allows one connection attempt per run; "
                                 "start a new operator-confirmed run.", transient=False)
        self.worker_start_attempts += 1
        ctx = mp.get_context("spawn")
        parent, child = ctx.Pipe()
        proc = ctx.Process(target=_worker_main, args=(child, self.backend_spec), name="elliott-mt5-worker",
                           daemon=True)
        proc.start()
        child.close()
        if not parent.poll(self.start_timeout):
            self._kill(proc)
            raise IsolationError("WORKER_START_TIMEOUT", f"MT5 worker did not start within {self.start_timeout}s.")
        msg = parent.recv()
        kind, payload = msg[0], msg[1]
        if kind != "ready":
            self._kill(proc)
            text = str(payload)[:300]
            if text.startswith("CONTAINMENT_FAILED"):
                raise IsolationError("CONTAINMENT_FAILED", text, transient=False)
            raise IsolationError("WORKER_INIT_FAILED", text)
        containment = msg[2] if len(msg) > 2 else None
        if self.exact_path and not (containment or {}).get("contained"):
            self._kill(proc)        # defence in depth: never use an uncontained exact-path worker
            raise IsolationError("CONTAINMENT_FAILED", "Worker did not report verified containment.", False)
        self.containment = containment
        self._proc, self._conn = proc, parent
        self.client = _Constants(payload or {})
        self.stats["worker_restarts"] += 1

    @staticmethod
    def _kill(proc: Any) -> None:
        try:
            proc.kill()
            proc.join(5)
        except Exception:  # pragma: no cover - best effort
            pass

    def _discard_worker(self) -> None:
        if self._proc is not None:
            self._kill(self._proc)
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:  # pragma: no cover
                pass
        self._proc, self._conn = None, None

    def _trip_circuit(self, cls: str, message: str) -> IsolationError:
        self._discard_worker()
        self._open_until = self.clock() + self._backoff
        self.last_failure = {"class": cls, "message": message, "backoff_seconds": self._backoff,
                             "at": _time.time()}
        self._backoff = min(self.backoff_max, self._backoff * 2)
        logger.warning("Elliott MT5 worker %s; circuit open for %.0fs", cls, self.last_failure["backoff_seconds"])
        return IsolationError(cls, message)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None and self._proc is not None and self._proc.is_alive():
                try:
                    self._conn.send(None)
                    self._proc.join(3)
                except Exception:  # pragma: no cover
                    pass
            self._discard_worker()

    # -------- calls --------

    def health(self) -> Dict[str, Any]:
        now = self.clock()
        state = "CIRCUIT_OPEN" if now < self._open_until else (
            "READY" if self._proc is not None and self._proc.is_alive() else "IDLE")
        return {"state": state, "circuit_open_seconds": max(0.0, round(self._open_until - now, 1)),
                "call_timeout": self.call_timeout, "min_interval": self.min_interval,
                "stats": dict(self.stats), "last_failure": self.last_failure,
                "worker_pid_running": bool(self._proc is not None and self._proc.is_alive()),
                "terminal_target": "EXACT_PATH" if self.exact_path else "AUTO",
                "containment": self.containment,
                "one_shot": None if self.max_worker_starts is None else {
                    "max_worker_starts": self.max_worker_starts, "attempts": self.worker_start_attempts}}

    def call_nowait(self, name: str, *args: Any) -> Any:
        """
        For health/status probes: never queue behind a running (possibly hung) call. If the worker
        is busy, raise ``BUSY`` immediately with the last known result attached.
        """
        if not self._lock.acquire(blocking=False):
            err = IsolationError("BUSY", "MT5 worker busy with another request; status not re-probed.")
            err.error["last_known"] = self._last_status
            raise err
        self._lock.release()
        result = self.call(name, *args)
        if name == "terminal_info":
            self._last_status = {"at": _time.time(), "connected": bool(result)}
        return result

    def call(self, name: str, *args: Any, **kwargs: Any) -> Any:
        if kwargs:
            raise TypeError("Keyword arguments are not supported by the isolated MT5 gateway.")
        attempt = 0
        while True:
            try:
                return self._call_once(name, args)
            except IsolationError as error:
                transient = error.error["class"] in ("WORKER_ERROR",) and attempt < self.max_retries
                if not transient:
                    raise
                attempt += 1
                self.stats["retries"] += 1
                _time.sleep(min(1.0, 0.2 * 2 ** attempt))

    def _call_once(self, name: str, args: Tuple[Any, ...]) -> Any:
        with self._lock:
            self.stats["calls"] += 1
            now = self.clock()
            if now < self._open_until:
                self.stats["circuit_rejections"] += 1
                raise IsolationError("CIRCUIT_OPEN", f"MT5 access paused for {self._open_until - now:.0f}s after "
                                                     f"{(self.last_failure or {}).get('class')}.")
            if self._proc is None or not self._proc.is_alive():
                if self._proc is not None:
                    self.stats["crashes"] += 1
                    raise self._trip_circuit("WORKER_CRASHED", "MT5 worker exited unexpectedly.")
                self._start()
            wait = self.min_interval - (_time.monotonic() - self._last_start)
            if wait > 0:
                _time.sleep(wait)
            self._last_start = _time.monotonic()
            self._req += 1
            req = self._req
            try:
                self._conn.send((req, name, args))
                answered = self._conn.poll(self.call_timeout)
                if not answered:
                    self.stats["timeouts"] += 1
                    raise self._trip_circuit("CALL_TIMEOUT", f"{name} did not answer within {self.call_timeout}s; "
                                                             f"worker killed.")
                rid, kind, payload = self._conn.recv()
            except (EOFError, OSError, BrokenPipeError) as error:
                self.stats["crashes"] += 1
                raise self._trip_circuit("WORKER_CRASHED", f"{type(error).__name__} talking to the MT5 worker.")
            if rid != req:  # pragma: no cover - protocol violation: never trust a stale answer
                raise self._trip_circuit("PROTOCOL_ERROR", "Out-of-order answer from the MT5 worker.")
            if kind == "ok":
                self.stats["ok"] += 1
                self._backoff = self.backoff_initial     # healthy again
                return payload
            if kind == "forbidden":
                self.stats["forbidden"] += 1
                raise PermissionError(payload)
            self.stats["errors"] += 1
            raise IsolationError("WORKER_ERROR", str(payload))


def offset_from_env() -> Optional[float]:
    raw = os.environ.get("TRADEPILOT_MT5_SERVER_UTC_OFFSET_HOURS")
    try:
        return float(raw) if raw not in (None, "") else None
    except ValueError:
        return None


_shared: Optional[IsolatedMT5Gateway] = None
_shared_lock = threading.Lock()


def shared_gateway() -> IsolatedMT5Gateway:
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = IsolatedMT5Gateway(
                real_backend_spec(),
                call_timeout=float(os.environ.get("TRADEPILOT_ELLIOTT_MT5_CALL_TIMEOUT", "10")),
                min_interval=float(os.environ.get("TRADEPILOT_ELLIOTT_MT5_MIN_INTERVAL", "0.05")),
                offset_hours=offset_from_env())
        return _shared


def close_shared_gateway() -> None:
    global _shared
    with _shared_lock:
        if _shared is not None:
            _shared.close()
        _shared = None
