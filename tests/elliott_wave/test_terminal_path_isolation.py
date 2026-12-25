"""
Exact-path isolation of the Elliott MT5 worker (TRADEPILOT_ELLIOTT_MT5_PATH).

Wrong path, missing terminal, multiple terminals and a disconnected terminal, with a FAKE
MetaTrader5 module and a FAKE process list. No terminal is started or contacted.
"""
import os
from types import SimpleNamespace

import pytest

from services.elliott_wave import live_probe, mt5_isolation, terminal_locator
from services.elliott_wave.mt5_isolation import (REAL_BACKEND, IsolatedMT5Gateway, IsolationError,
                                                 _MetaTrader5Backend, real_backend_spec)
from services.elliott_wave.mt5_port import ReadOnlyMT5Port
from services.elliott_wave.terminal_locator import PATH_ENV, check_terminal

SHARED = r"C:\Program Files\MetaTrader 5\terminal64.exe"


@pytest.fixture
def analysis_exe(tmp_path):
    folder = tmp_path / "Alpari-Analysis"
    folder.mkdir()
    exe = folder / "terminal64.exe"
    exe.write_bytes(b"")                  # placeholder file; never executed
    return str(exe)


@pytest.fixture(autouse=True)
def no_path_env(monkeypatch):
    monkeypatch.delenv(PATH_ENV, raising=False)
    monkeypatch.delenv("TRADEPILOT_ELLIOTT_MT5_ISOLATION", raising=False)
    mt5_isolation.close_shared_gateway()
    yield
    mt5_isolation.close_shared_gateway()


class FakeMT5:
    TIMEFRAME_H1 = 16385

    def __init__(self, info_path=None, init_ok=True):
        self.info_path, self.init_ok = info_path, init_ok
        self.calls = []

    def initialize(self, *args, **kwargs):
        self.calls.append(("initialize", args, kwargs))
        return self.init_ok

    def terminal_info(self):
        self.calls.append(("terminal_info", (), {}))
        return SimpleNamespace(path=self.info_path, connected=True, trade_allowed=False, tradeapi_disabled=False,
                               build=5000)

    def shutdown(self):
        self.calls.append(("shutdown", (), {}))

    def last_error(self):
        return (-10003, "IPC initialize failed")

    def order_send(self, *a):           # must be replaced by a tripwire
        raise AssertionError("order_send reached the fake terminal")

    def initialize_calls(self):
        return [c for c in self.calls if c[0] == "initialize"]


def lister_of(*procs):
    return lambda: list(procs)


class SeqLister:
    """Returns successive process lists (pre-check, post-check, ...), repeating the last."""

    def __init__(self, *lists):
        self.lists, self.i = list(lists), 0

    def __call__(self):
        out = self.lists[min(self.i, len(self.lists) - 1)]
        self.i += 1
        return list(out)


# ================================================================ locator

def test_path_validation_rejects_relative_folder_other_program_and_missing_file(analysis_exe, tmp_path):
    for bad in (None, "terminal64.exe", os.path.dirname(analysis_exe),
                str(tmp_path / "Alpari-Analysis" / "metaeditor64.exe"), str(tmp_path / "missing" / "terminal64.exe")):
        result = check_terminal(bad, lister_of())
        assert result["ok"] is False and result["class"] == "PATH_INVALID", bad


def test_missing_terminal_while_the_shared_terminal_runs(analysis_exe):
    result = check_terminal(analysis_exe, lister_of((17992, SHARED)))
    assert result["class"] == "TERMINAL_NOT_RUNNING" and result["other_terminals"] == 1 and result["pid"] is None


def test_wrong_path_does_not_match_a_similarly_named_folder(analysis_exe):
    near = analysis_exe.replace("Alpari-Analysis", "Alpari-Analysis2")
    assert check_terminal(analysis_exe, lister_of((5, near)))["class"] == "TERMINAL_NOT_RUNNING"


def test_multiple_instances_at_the_configured_path_are_refused(analysis_exe):
    result = check_terminal(analysis_exe, lister_of((1, analysis_exe), (2, analysis_exe), (17992, SHARED)))
    assert result["class"] == "MULTIPLE_INSTANCES" and result["ok"] is False


def test_exact_match_is_case_and_separator_insensitive_and_ignores_other_terminals(analysis_exe):
    variant = analysis_exe.upper().replace("\\", "/")
    result = check_terminal(analysis_exe, lister_of((4242, variant), (17992, SHARED)))
    assert result == {"ok": True, "class": "OK", "pid": 4242, "other_terminals": 1, "reason": None}


def test_configured_path_reads_only_the_elliott_variable(monkeypatch, analysis_exe):
    assert terminal_locator.configured_path() is None
    monkeypatch.setenv(PATH_ENV, f'"{analysis_exe}"')
    assert terminal_locator.configured_path() == analysis_exe
    monkeypatch.setenv(PATH_ENV, "   ")
    assert terminal_locator.configured_path() is None


def test_process_listing_is_read_only_and_well_formed():
    procs = terminal_locator.terminal_processes()          # OS process list only; no terminal contact
    assert isinstance(procs, list)
    assert all(isinstance(pid, int) and os.path.basename(exe).lower() == "terminal64.exe" for pid, exe in procs)


# ================================================================ worker backend

def backend(path, lister, **fake):
    mt5 = FakeMT5(**fake)
    return _MetaTrader5Backend(path=path, mt5_module=mt5, lister=lister), mt5


@pytest.mark.parametrize("procs, cls", [
    ([(17992, SHARED)], "TERMINAL_NOT_RUNNING"),                         # missing terminal
    ([], "TERMINAL_NOT_RUNNING"),
    ([(7, r"C:\Other\MT5\terminal64.exe")], "TERMINAL_NOT_RUNNING"),     # wrong path
    ("multi", "MULTIPLE_INSTANCES"),
])
def test_worker_never_initializes_unless_exactly_the_configured_terminal_runs(analysis_exe, procs, cls):
    if procs == "multi":
        procs = [(1, analysis_exe), (2, analysis_exe)]
    b, mt5 = backend(analysis_exe, lister_of(*procs), info_path=os.path.dirname(analysis_exe))
    assert b.attached is False and mt5.initialize_calls() == []
    assert b.call("terminal_info") is None and b.call("copy_rates_from_pos", "BITCOIN", 16385, 0, 10) is None
    code, message = b.call("last_error")
    assert code == -10004 and message.startswith(cls)


def test_invalid_configured_path_fails_closed_without_any_connection(tmp_path):
    b, mt5 = backend(str(tmp_path / "nope" / "terminal64.exe"), lister_of((17992, SHARED)))
    assert b.attached is False and mt5.initialize_calls() == []
    assert b.call("last_error")[1].startswith("PATH_INVALID")


def test_worker_attaches_with_the_exact_path_and_verifies_the_terminal_folder(analysis_exe):
    b, mt5 = backend(analysis_exe, lister_of((4242, analysis_exe), (17992, SHARED)),
                     info_path=os.path.dirname(analysis_exe))
    assert b.attached is True and b.attach_error is None
    assert mt5.initialize_calls() == [("initialize", (), {"path": analysis_exe})]   # no login/password/server
    assert b.call("terminal_info").path == os.path.dirname(analysis_exe)


def test_connection_to_a_different_terminal_folder_is_dropped(analysis_exe):
    b, mt5 = backend(analysis_exe, lister_of((4242, analysis_exe)), info_path=os.path.dirname(SHARED))
    assert b.attached is False and b.attach_error["class"] == "WRONG_TERMINAL"
    assert ("shutdown", (), {}) in mt5.calls and b.call("terminal_info") is None


def test_a_terminal_started_during_connection_is_detected_and_not_used(analysis_exe):
    # Pre-check sees PID 10; after initialize the only match is PID 11 (a new process).
    lister = SeqLister([(10, analysis_exe)], [(11, analysis_exe)])
    b, mt5 = backend(analysis_exe, lister, info_path=os.path.dirname(analysis_exe))
    assert b.attached is False and b.attach_error["class"] == "LAUNCH_DETECTED"
    assert ("shutdown", (), {}) in mt5.calls


def test_disconnected_terminal_reports_disconnected_through_the_port(analysis_exe):
    b, _ = backend(analysis_exe, lister_of((4242, analysis_exe)), init_ok=False)
    assert b.attach_error["class"] == "INITIALIZE_FAILED"
    gw = SimpleNamespace(call=lambda name, *a: b.call(name, *a), client=None, offset_hours=None)
    status = ReadOnlyMT5Port(gw, allow_symbol_select=False).status()
    assert status["state"] == "DISCONNECTED" and status["error"]["message"].startswith("INITIALIZE_FAILED")


def test_reattach_happens_only_once_the_configured_terminal_is_running(analysis_exe):
    lister = SeqLister([], [], [(4242, analysis_exe)])
    b, mt5 = backend(analysis_exe, lister, info_path=os.path.dirname(analysis_exe))
    b.REATTACH_INTERVAL = 0.0
    assert b.call("terminal_info") is None and mt5.initialize_calls() == []          # still not running
    assert b.call("terminal_info") is not None and b.attached
    assert all(c[2] == {"path": analysis_exe} for c in mt5.initialize_calls())       # never a path-less call


def test_tripwires_still_apply_in_exact_path_mode(analysis_exe):
    b, mt5 = backend(analysis_exe, lister_of((4242, analysis_exe)), info_path=os.path.dirname(analysis_exe))
    with pytest.raises(PermissionError):
        mt5.order_send({})


def test_legacy_mode_without_a_path_is_unchanged():
    b, mt5 = backend(None, lister_of())
    assert mt5.initialize_calls() == [("initialize", (), {})] and b.attached is True


# ================================================================ gateway wiring

def test_backend_spec_carries_the_path_and_fails_closed_when_invalid(monkeypatch, analysis_exe):
    assert real_backend_spec() == REAL_BACKEND
    monkeypatch.setenv(PATH_ENV, analysis_exe)
    assert real_backend_spec() == (REAL_BACKEND[0], REAL_BACKEND[1], {"path": analysis_exe})
    monkeypatch.setenv(PATH_ENV, "not-a-terminal")
    assert real_backend_spec()[2] == {"path": "not-a-terminal"}       # never falls back to path-less


def test_exact_path_worker_is_still_blocked_inside_tests(monkeypatch, analysis_exe):
    monkeypatch.setenv(PATH_ENV, analysis_exe)
    gw = IsolatedMT5Gateway(real_backend_spec())
    with pytest.raises(IsolationError) as info:
        gw.call("terminal_info")
    assert info.value.error["class"] == "TEST_GUARD" and gw._proc is None
    assert gw.health()["terminal_target"] == "EXACT_PATH"


def test_configured_path_overrides_the_shared_host_gateway(monkeypatch, analysis_exe):
    monkeypatch.setenv(PATH_ENV, analysis_exe)
    monkeypatch.setenv("TRADEPILOT_ELLIOTT_MT5_ISOLATION", "shared")
    gw = ReadOnlyMT5Port(allow_symbol_select=False).gateway
    assert isinstance(gw, IsolatedMT5Gateway) and gw.backend_spec[2] == {"path": analysis_exe}


# ================================================================ live probe gate

def test_probe_gate_exact_path_ignores_the_shared_terminal(analysis_exe):
    ok = live_probe.terminal_gate(analysis_exe, lister_of((4242, analysis_exe), (17992, SHARED)))
    assert ok["ok"] and ok["mode"] == "EXACT_PATH" and ok["pid"] == 4242 and ok["other_terminals"] == 1
    missing = live_probe.terminal_gate(analysis_exe, lister_of((17992, SHARED)))
    assert not missing["ok"] and missing["class"] == "TERMINAL_NOT_RUNNING"


def test_probe_gate_without_a_path_refuses_two_terminals():
    two = live_probe.terminal_gate(None, lister_of((1, SHARED), (2, r"C:\MT5\Alpari\terminal64.exe")))
    assert not two["ok"] and PATH_ENV in two["reason"]


def test_probe_main_refuses_when_the_configured_terminal_is_not_running(monkeypatch, analysis_exe, capsys):
    monkeypatch.setenv(PATH_ENV, analysis_exe)          # real process list: nothing runs from a temp folder
    monkeypatch.setattr(mt5_isolation, "IsolatedMT5Gateway", lambda *a, **k: pytest.fail("worker must not start"))
    assert live_probe.main(["--symbol", "BITCOIN", "--i-confirm-read-only-probe"]) == 2
    assert "EXACT_PATH/TERMINAL_NOT_RUNNING" in capsys.readouterr().err


# ================================================================ regression: no path-less initialize in EXACT_PATH mode

class StrictFakeMT5(FakeMT5):
    """Fails the test at the moment of any initialize() that is not exactly initialize(path=<configured>)."""

    def __init__(self, configured, **kw):
        super().__init__(**kw)
        self.configured = configured

    def initialize(self, *args, **kwargs):
        self.calls.append(("initialize", args, kwargs))
        if self.configured is not None and (args or kwargs != {"path": self.configured}):
            raise AssertionError(f"forbidden initialize call in EXACT_PATH mode: args={args} kwargs={kwargs}")
        return self.init_ok


def test_exact_path_mode_never_calls_initialize_without_the_path_across_failures_and_retries(analysis_exe):
    other = r"C:\Other\MT5\terminal64.exe"
    folder = os.path.dirname(analysis_exe)
    # Constructor + retries walk through every failure class, then succeed.
    lister = SeqLister(
        [],                                            # construct: not running
        [(17992, SHARED)],                             # retry 1: only the shared terminal
        [(7, other)],                                  # retry 2: wrong path
        [(1, analysis_exe), (2, analysis_exe)],        # retry 3: multiple instances
        [(10, analysis_exe)], [(11, analysis_exe)],    # retry 4: pre PID 10, post PID 11 -> LAUNCH_DETECTED
        [(12, analysis_exe)], [(12, analysis_exe)],    # retry 5: attaches
    )
    mt5 = StrictFakeMT5(analysis_exe, info_path=folder)
    b = _MetaTrader5Backend(path=analysis_exe, mt5_module=mt5, lister=lister)
    b.REATTACH_INTERVAL = 0.0
    seen = [b.attach_error["class"]]
    for _ in range(5):
        b.call("terminal_info")
        seen.append("OK" if b.attached else b.attach_error["class"])
    assert seen == ["TERMINAL_NOT_RUNNING", "TERMINAL_NOT_RUNNING", "TERMINAL_NOT_RUNNING", "MULTIPLE_INSTANCES",
                    "LAUNCH_DETECTED", "OK"]
    inits = mt5.initialize_calls()
    assert len(inits) == 2 and all(c == ("initialize", (), {"path": analysis_exe}) for c in inits)


def test_exact_path_mode_with_failed_initialize_and_wrong_folder_retries_never_drops_the_path(analysis_exe):
    for fake_kw, cls in (({"init_ok": False}, "INITIALIZE_FAILED"),
                         ({"info_path": os.path.dirname(SHARED)}, "WRONG_TERMINAL")):
        mt5 = StrictFakeMT5(analysis_exe, **fake_kw)
        b = _MetaTrader5Backend(path=analysis_exe, mt5_module=mt5, lister=lister_of((4242, analysis_exe)))
        b.REATTACH_INTERVAL = 0.0
        for _ in range(3):
            b.call("symbol_info_tick", "BITCOIN")
            b.call("last_error")
        assert b.attach_error["class"] == cls
        assert mt5.initialize_calls() and all(c[1] == () and c[2] == {"path": analysis_exe}
                                              for c in mt5.initialize_calls())


def test_invalid_path_value_never_reaches_initialize_even_after_retries(tmp_path):
    bad = str(tmp_path / "nope" / "terminal64.exe")
    mt5 = StrictFakeMT5(bad)
    b = _MetaTrader5Backend(path=bad, mt5_module=mt5, lister=lister_of((17992, SHARED)))
    b.REATTACH_INTERVAL = 0.0
    for _ in range(5):
        b.call("terminal_info")
    assert mt5.initialize_calls() == []


def test_backend_built_from_the_environment_uses_only_the_exact_path(monkeypatch, analysis_exe):
    monkeypatch.setenv(PATH_ENV, analysis_exe)
    mt5 = StrictFakeMT5(analysis_exe, info_path=os.path.dirname(analysis_exe))
    b = _MetaTrader5Backend(**real_backend_spec()[2], mt5_module=mt5, lister=lister_of((4242, analysis_exe)))
    assert b.attached and mt5.initialize_calls() == [("initialize", (), {"path": analysis_exe})]


def test_legacy_mode_from_an_unset_environment_calls_initialize_without_a_path():
    assert real_backend_spec() == REAL_BACKEND and REAL_BACKEND[2] == {}
    mt5 = FakeMT5()
    b = _MetaTrader5Backend(**real_backend_spec()[2], mt5_module=mt5, lister=lister_of())
    assert b.attached and mt5.initialize_calls() == [("initialize", (), {})]


def test_static_every_pathless_initialize_is_inside_the_legacy_branch():
    """Structural guard: any initialize() call lacking path= must sit under ``if self.path is None:``."""
    import ast
    import pathlib
    src = pathlib.Path(mt5_isolation.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    legacy_ids = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.unparse(node.test).replace(" ", "") == "self.pathisNone":
            for inner in node.body:
                legacy_ids.update(id(n) for n in ast.walk(inner))
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "initialize"]
    assert calls, "expected initialize calls in the worker"
    for call in calls:
        has_path = any(k.arg == "path" for k in call.keywords)
        assert has_path or id(call) in legacy_ids, f"path-less initialize outside legacy branch at line {call.lineno}"
