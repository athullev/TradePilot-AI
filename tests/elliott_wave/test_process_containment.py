"""
Windows Job Object launch containment and one-shot connection mode for the Elliott worker.

The empirical tests run ``containment_child.py`` in SEPARATE processes (the pytest process never
enters a job). Each child attempt would write a marker file the moment it executes; "control" runs
prove the marker would appear. No MetaTrader5 terminal is involved anywhere.
"""
import glob
import json
import os
import pathlib
import subprocess
import sys
from types import SimpleNamespace

import pytest

from services.elliott_wave import live_probe, mt5_isolation, process_containment as pc
from services.elliott_wave.mt5_isolation import IsolatedMT5Gateway, IsolationError, real_backend_spec
from services.elliott_wave.mt5_port import ReadOnlyMT5Port
from services.elliott_wave.terminal_locator import PATH_ENV

windows_only = pytest.mark.skipif(not sys.platform.startswith("win"), reason="Windows job objects")
HERE = pathlib.Path(__file__).resolve().parent
BACKEND = str(HERE.parents[1] / "backend")
CHILD = str(HERE / "containment_child.py")


def _packaged(exe):
    code = "import ctypes;n=ctypes.c_uint32(0);print(ctypes.WinDLL('kernel32').GetCurrentPackageFullName(ctypes.byref(n),None))"
    out = subprocess.run([exe, "-I", "-c", code], capture_output=True, text=True, timeout=60)
    return out.stdout.strip() != str(pc.APPMODEL_ERROR_NO_PACKAGE)


def _standard_python():
    """A non-packaged (python.org) interpreter, if one is installed."""
    pattern = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs", "Python", "Python3*", "python.exe")
    for exe in sorted(glob.glob(pattern)) + sorted(glob.glob(r"C:\Program Files\Python3*\python.exe")):
        if not _packaged(exe):
            return exe
    return None


def run_child(exe, mode, tmp_path):
    out = tmp_path / f"{mode}-{abs(hash(exe))}"
    out.mkdir()
    proc = subprocess.run([exe, "-I", CHILD, BACKEND, str(out), mode], capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, f"child exit {proc.returncode}\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}"
    result = json.loads(proc.stdout.strip().splitlines()[-1])
    print(f"\n[{mode} | {exe}] {json.dumps(result)}")        # actual Windows results, visible with -s
    return result


STANDARD = _standard_python() if sys.platform.startswith("win") else None
needs_standard = pytest.mark.skipif(STANDARD is None, reason="no standard (python.org) interpreter installed")


# ================================================================ empirical: harmless marker children

@windows_only
@needs_standard
def test_control_run_proves_the_marker_detects_a_child_that_executes(tmp_path):
    r = run_child(STANDARD, "control", tmp_path)
    assert r["normal"]["marker_exists"] is True and r["normal"]["exit_code"] == 0


@windows_only
@needs_standard
def test_job_blocks_a_marker_child_with_quota_error_and_refuses_breakaway(tmp_path):
    r = run_child(STANDARD, "raw", tmp_path)
    c = r["containment"]
    assert (c["limit_flags"], c["active_process_limit"], c["breakaway_ok"], c["silent_breakaway_ok"]) == \
        ("0x8", 1, False, False)
    assert c["in_job"] is True and c["active_processes"] == 1
    assert r["normal"]["create_process_returned"] is False and "winerror=1816" in r["normal"]["error"]
    assert r["normal"]["marker_exists"] is False
    assert r["breakaway"]["create_process_returned"] is False and "winerror=5" in r["breakaway"]["error"]
    assert r["breakaway"]["marker_exists"] is False


@windows_only
@needs_standard
def test_production_containment_passes_its_canary_and_blocks_marker_children(tmp_path):
    r = run_child(STANDARD, "full", tmp_path)
    detail = json.dumps(r, indent=1)                 # full Windows result in any failure message
    assert "refused" not in r and r["packaged_python"] is False, detail
    assert r["containment"]["canary"] == {"canary": "BLOCKED", "winerror": 1816}, detail
    assert r["normal"]["marker_exists"] is False and r["breakaway"]["marker_exists"] is False, detail


@windows_only
@pytest.mark.skipif(not sys.platform.startswith("win") or not _packaged(sys.executable),
                    reason="this interpreter is not a packaged (Store) Python")
def test_packaged_python_is_refused_because_its_children_escape_the_job(tmp_path):
    raw = run_child(sys.executable, "raw", tmp_path)
    # Observed hazard: the job reads back correctly, yet an out-of-package child still runs.
    assert raw["containment"]["limit_flags"] == "0x8" and raw["normal"]["marker_exists"] is True
    full = run_child(sys.executable, "full", tmp_path)
    assert "Packaged" in full["refused"] and "normal" not in full     # refused before any job or child


# ================================================================ unit: fail closed at every step

@pytest.fixture(autouse=True)
def mt5_not_imported(monkeypatch):
    """The conftest imports MetaTrader5 (to block it); hide it so each unit test reaches its target step."""
    monkeypatch.delitem(sys.modules, "MetaTrader5", raising=False)


class FakeK32:
    def __init__(self, fail=None, packaged=False, flags=pc.REQUIRED_FLAGS, limit=1, active=1, in_job=True):
        self.fail, self.packaged, self.flags, self.limit, self.active, self.in_job = \
            fail, packaged, flags, limit, active, in_job
        self.calls = []

    def GetCurrentProcess(self):
        return -1

    def GetCurrentPackageFullName(self, length, buf):
        self.calls.append("GetCurrentPackageFullName")
        return 122 if self.packaged else pc.APPMODEL_ERROR_NO_PACKAGE

    def IsProcessInJob(self, proc, job, result):
        self.calls.append("IsProcessInJob")
        result._obj.value = bool(job) and self.in_job
        return 0 if self.fail == "IsProcessInJob" else 1

    def CreateJobObjectW(self, sa, name):
        self.calls.append("CreateJobObjectW")
        return 0 if self.fail == "CreateJobObjectW" else 1234

    def SetInformationJobObject(self, job, cls, info, size):
        self.calls.append("SetInformationJobObject")
        return 0 if self.fail == "SetInformationJobObject" else 1

    def AssignProcessToJobObject(self, job, proc):
        self.calls.append("AssignProcessToJobObject")
        return 0 if self.fail == "AssignProcessToJobObject" else 1

    def QueryInformationJobObject(self, job, cls, info, size, ret):
        self.calls.append(f"Query{cls}")
        if self.fail == f"Query{cls}":
            return 0
        obj = info._obj
        if cls == pc.JOB_OBJECT_EXTENDED_LIMIT_INFORMATION:
            obj.BasicLimitInformation.LimitFlags = self.flags
            obj.BasicLimitInformation.ActiveProcessLimit = self.limit
        else:
            obj.ActiveProcesses = self.active
        return 1


def blocked_spawn(argv):
    err = OSError(1816, "Not enough quota")
    err.winerror = 1816
    raise err


@pytest.mark.parametrize("fail", ["CreateJobObjectW", "SetInformationJobObject", "AssignProcessToJobObject",
                                  "Query9", "Query1"])
def test_any_failing_job_step_raises(fail):
    with pytest.raises(pc.ContainmentError):
        pc.enter_launch_containment(kernel32=FakeK32(fail=fail), spawn=blocked_spawn)


@pytest.mark.parametrize("kw, text", [
    ({"in_job": False}, "not in its job"),
    ({"flags": pc.REQUIRED_FLAGS | pc.JOB_OBJECT_LIMIT_BREAKAWAY_OK}, "LimitFlags=0x808"),
    ({"flags": pc.REQUIRED_FLAGS | pc.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK}, "LimitFlags=0x1008"),
    ({"limit": 2}, "ActiveProcessLimit=2"),
    ({"active": 2}, "2 active processes"),
])
def test_verification_rejects_wrong_membership_breakaway_flags_limit_or_count(kw, text):
    with pytest.raises(pc.ContainmentError, match=text):
        pc.enter_launch_containment(kernel32=FakeK32(**kw), spawn=blocked_spawn)


def test_packaged_python_is_refused_before_any_job_call():
    k = FakeK32(packaged=True)
    with pytest.raises(pc.ContainmentError, match="Packaged"):
        pc.enter_launch_containment(kernel32=k, spawn=blocked_spawn)
    assert k.calls == ["GetCurrentPackageFullName"]


def test_metatrader5_already_imported_is_refused_first(monkeypatch):
    monkeypatch.setitem(sys.modules, "MetaTrader5", SimpleNamespace())
    k = FakeK32()
    with pytest.raises(pc.ContainmentError, match="already imported"):
        pc.enter_launch_containment(kernel32=k, spawn=blocked_spawn)
    assert k.calls == []


def test_canary_created_is_killed_and_refused():
    killed = []
    proc = SimpleNamespace(kill=lambda: killed.append(True), wait=lambda t: 0)
    with pytest.raises(pc.ContainmentError, match="CREATED"):
        pc.enter_launch_containment(kernel32=FakeK32(), spawn=lambda argv: proc)
    assert killed == [True]


def test_canary_unexpected_error_is_refused_and_blocked_canary_is_reported():
    def denied(argv):
        err = OSError(5, "denied")
        err.winerror = 5
        raise err
    with pytest.raises(pc.ContainmentError, match="unexpectedly"):
        pc.enter_launch_containment(kernel32=FakeK32(), spawn=denied)
    report = pc.enter_launch_containment(kernel32=FakeK32(), spawn=blocked_spawn)
    assert report["canary"] == {"canary": "BLOCKED", "winerror": 1816} and report["limit_flags"] == "0x8"
    assert report["packaged_python"] is False and report["breakaway_ok"] is False


# ================================================================ worker: contain before import, or exit

def test_worker_exits_before_importing_the_backend_when_containment_fails(monkeypatch):
    sent, exited = [], []
    monkeypatch.setattr(pc, "enter_launch_containment", lambda: (_ for _ in ()).throw(pc.ContainmentError("nope")))
    monkeypatch.setattr(mt5_isolation.importlib, "import_module", lambda m: pytest.fail("backend imported"))
    monkeypatch.setattr(mt5_isolation.os, "_exit", lambda code: (exited.append(code), (_ for _ in ()).throw(SystemExit)))
    conn = SimpleNamespace(send=sent.append)
    with pytest.raises(SystemExit):
        mt5_isolation._worker_main(conn, ("x", "y", {"path": r"C:\MT5\terminal64.exe"}))
    assert exited == [3] and sent[0][0] == "init_error" and sent[0][1].startswith("CONTAINMENT_FAILED")


def test_legacy_worker_does_not_enter_containment(monkeypatch):
    monkeypatch.setattr(pc, "enter_launch_containment", lambda: pytest.fail("legacy mode must not be contained"))
    assert mt5_isolation._contain_or_exit(SimpleNamespace(send=lambda m: None), {}) is None


def test_real_exact_path_worker_on_this_interpreter_fails_closed_or_reports_containment():
    """A REAL spawned worker (fake backend that accepts ``path``)."""
    gw = IsolatedMT5Gateway(("fake_contained_backend", "make", {"path": r"C:\MT5\Alpari-Analysis\terminal64.exe"}),
                            call_timeout=20, start_timeout=90, backoff_initial=0.2)
    try:
        if _packaged(sys.executable):
            with pytest.raises(IsolationError) as info:
                gw.call("version")
            assert info.value.error["class"] == "CONTAINMENT_FAILED" and "Packaged" in info.value.error["message"]
            assert gw._proc is None
        else:  # pragma: no cover - depends on the interpreter running the suite
            assert gw.call("version")["mt5_imported"] is False
            assert gw.health()["containment"]["canary"]["canary"] == "BLOCKED"
    finally:
        gw.close()


# ================================================================ one-shot mode

def test_exact_path_gateway_allows_exactly_one_worker_start():
    gw = IsolatedMT5Gateway(("fake_contained_backend", "make", {"path": r"C:\MT5\Alpari-Analysis\terminal64.exe",
                                                                "crash_on": ["symbol_info"]}),
                            call_timeout=20, start_timeout=90, backoff_initial=0.1, backoff_max=0.2)
    try:
        assert gw.max_worker_starts == 1
        with pytest.raises(IsolationError):
            gw.call("version")            # first (and only) start: contained, or refused on packaged Python
        import time
        time.sleep(0.5)
        with pytest.raises(IsolationError) as info:
            gw.call("version")
        assert info.value.error["class"] in ("ONE_SHOT_EXHAUSTED", "CIRCUIT_OPEN")
        time.sleep(0.5)
        with pytest.raises(IsolationError) as info:
            gw.call("version")
        assert info.value.error["class"] == "ONE_SHOT_EXHAUSTED"
        assert gw.worker_start_attempts == 1 and gw.health()["one_shot"] == {"max_worker_starts": 1, "attempts": 1}
    finally:
        gw.close()


def test_real_backend_spec_with_path_is_one_shot_and_legacy_is_unlimited(monkeypatch, tmp_path):
    monkeypatch.delenv(PATH_ENV, raising=False)
    legacy = IsolatedMT5Gateway(real_backend_spec())
    assert legacy.max_worker_starts is None and legacy.health()["one_shot"] is None
    assert legacy.health()["containment"] is None and legacy.exact_path is False
    monkeypatch.setenv(PATH_ENV, str(tmp_path / "terminal64.exe"))
    exact = IsolatedMT5Gateway(real_backend_spec())
    assert exact.max_worker_starts == 1 and exact.exact_path is True


def test_legacy_fake_gateway_still_restarts_after_a_crash():
    gw = IsolatedMT5Gateway(("fake_mt5_backend", "make", {"crash_on": ["EURUSD"]}), call_timeout=20,
                            start_timeout=90, backoff_initial=0.1, backoff_max=0.2)
    try:
        with pytest.raises(IsolationError):
            gw.call("symbol_info", "EURUSD")
        import time
        time.sleep(0.4)
        gw.call("terminal_info")                                  # a new worker starts
        assert gw.worker_start_attempts == 2
    finally:
        gw.close()


# ================================================================ probe requires containment in exact-path mode

def test_probe_refuses_exact_path_without_verified_containment():
    class Gw:
        offset_hours, client = None, None

        def call(self, name, *a):
            return {"connected": True, "trade_allowed": False} if name == "terminal_info" else None

        def health(self):
            return {"containment": None}
    port = ReadOnlyMT5Port(Gw(), allow_symbol_select=False)
    gate = {"ok": True, "mode": "EXACT_PATH", "class": "OK", "pid": 1, "other_terminals": 1}
    with pytest.raises(live_probe.Refused, match="verified launch containment"):
        live_probe.check_attached_terminal(port, gate, "BITCOIN")
