"""
Windows Job Object containment for the Elliott MT5 worker in EXACT-PATH mode.

``MetaTrader5.initialize(path)`` launches the terminal "if required" (MetaQuotes documentation), and
the package has no attach-only mode. To stop the worker from ever starting a terminal, the worker
places ITSELF in a job object, before MetaTrader5 is imported, configured as:

* ``JOBOBJECT_EXTENDED_LIMIT_INFORMATION.BasicLimitInformation.LimitFlags`` =
  ``JOB_OBJECT_LIMIT_ACTIVE_PROCESS`` (0x8) only. In particular, neither
  ``JOB_OBJECT_LIMIT_BREAKAWAY_OK`` (0x800) nor ``JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK`` (0x1000)
  is set, so a child cannot leave the job.
* ``ActiveProcessLimit`` = 1. The worker is that one process.

Microsoft documentation: child processes "are also associated with the job" by default; if an
association "causes the active process count to exceed this limit, the process is terminated and
the association fails"; and "If the immediate job object does not allow breakaway, the child process
does not break away even if jobs in its parent job chain allow it". The documentation says the
child is TERMINATED; it does not state that the child never executes any code. The empirical test
(``tests/elliott_wave/test_process_containment.py``) checks that a marker-writing child does not run.

Verification after assignment, read back from Windows: the process is in the job, the flags are
exactly as above, the limit is 1, and the job has exactly one active process. Any failure raises
``ContainmentError``. The worker then exits before importing MetaTrader5. The job handle is kept
open for the life of the process.

Two further fail-closed checks come from the empirical test on 2026-12-25 (Windows 11, build 26300):

* **Packaged (MSIX / Microsoft Store) Python is refused.** Under it, a child inside the package (the
  Store Python alias) was refused by CreateProcess with WinError 1816 (ERROR_NOT_ENOUGH_QUOTA), as the
  job requires. But children OUTSIDE the package (the venv ``python.exe`` launcher, ``cmd.exe``) were
  created, ran, and were never counted in the job. ``terminal64.exe`` would be such a child. Use a
  standard (python.org) interpreter. Detection: ``GetCurrentPackageFullName`` returns anything other
  than APPMODEL_ERROR_NO_PACKAGE (15700).
* **Launch canary.** After verification the worker tries to start ``%SystemRoot%/System32/cmd.exe
  /c exit 0``. Containment holds only if CreateProcess fails with WinError 1816. If the canary is
  created, it is killed and the worker refuses to continue. This checks the actual environment on
  every worker start instead of assuming it.
"""

from __future__ import annotations

import sys
from typing import Any, Dict, Optional

JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x00001000
JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION = 1
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
APPMODEL_ERROR_NO_PACKAGE = 15700
ERROR_NOT_ENOUGH_QUOTA = 1816
REQUIRED_FLAGS = JOB_OBJECT_LIMIT_ACTIVE_PROCESS
ACTIVE_PROCESS_LIMIT = 1

_JOB_HANDLE: Optional[int] = None          # kept open for the life of the worker


class ContainmentError(RuntimeError):
    pass


def _structures():
    import ctypes
    from ctypes import wintypes

    class IO_COUNTERS(ctypes.Structure):
        _fields_ = [(n, ctypes.c_ulonglong) for n in ("ReadOperationCount", "WriteOperationCount",
                                                      "OtherOperationCount", "ReadTransferCount",
                                                      "WriteTransferCount", "OtherTransferCount")]

    class BASIC_LIMIT(ctypes.Structure):
        _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD)]

    class EXTENDED_LIMIT(ctypes.Structure):
        _fields_ = [("BasicLimitInformation", BASIC_LIMIT), ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]

    class ACCOUNTING(ctypes.Structure):
        _fields_ = [("TotalUserTime", ctypes.c_int64), ("TotalKernelTime", ctypes.c_int64),
                    ("ThisPeriodTotalUserTime", ctypes.c_int64), ("ThisPeriodTotalKernelTime", ctypes.c_int64),
                    ("TotalPageFaultCount", wintypes.DWORD), ("TotalProcesses", wintypes.DWORD),
                    ("ActiveProcesses", wintypes.DWORD), ("TotalTerminatedProcesses", wintypes.DWORD)]

    return ctypes, wintypes, EXTENDED_LIMIT, ACCOUNTING


def _kernel32():
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k32.SetInformationJobObject.restype = wintypes.BOOL
    k32.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k32.QueryInformationJobObject.restype = wintypes.BOOL
    k32.QueryInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                              ctypes.POINTER(wintypes.DWORD))
    k32.AssignProcessToJobObject.restype = wintypes.BOOL
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k32.IsProcessInJob.restype = wintypes.BOOL
    k32.IsProcessInJob.argtypes = (wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.BOOL))
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetCurrentPackageFullName.restype = ctypes.c_long
    k32.GetCurrentPackageFullName.argtypes = (ctypes.POINTER(ctypes.c_uint32), ctypes.c_wchar_p)
    return k32


def packaged_process(kernel32: Any = None) -> bool:
    """True if the current process runs as a packaged (MSIX / Microsoft Store) app."""
    import ctypes
    k32 = kernel32 or _kernel32()
    length = ctypes.c_uint32(0)
    return int(k32.GetCurrentPackageFullName(ctypes.byref(length), None)) != APPMODEL_ERROR_NO_PACKAGE


def launch_canary(spawn: Any = None) -> Dict[str, Any]:
    """
    Try to start a harmless system program. Inside a holding job, CreateProcess must fail with
    WinError 1816. Raises ContainmentError otherwise (a created canary is killed first).
    """
    import os
    import subprocess
    exe = os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "cmd.exe")
    spawn = spawn or (lambda argv: subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                                    stderr=subprocess.DEVNULL))
    try:
        proc = spawn([exe, "/c", "exit", "0"])
    except OSError as error:
        code = getattr(error, "winerror", None)
        if code == ERROR_NOT_ENOUGH_QUOTA:
            return {"canary": "BLOCKED", "winerror": code}
        raise ContainmentError(f"Launch canary failed unexpectedly (winerror={code}): {error}") from error
    try:
        proc.kill()
        proc.wait(5)
    except Exception:  # pragma: no cover - best effort
        pass
    raise ContainmentError("Launch canary was CREATED: this environment lets child processes escape the job.")


def enter_launch_containment(kernel32: Any = None, spawn: Any = None) -> Dict[str, Any]:
    """
    Put the CURRENT process in a new job that forbids any additional active process, verify it, and
    prove it with the launch canary. Returns the verified configuration; raises ``ContainmentError``
    on any failure (fail closed). ``kernel32`` and ``spawn`` are injection points for tests only.
    """
    if "MetaTrader5" in sys.modules:
        raise ContainmentError("MetaTrader5 is already imported; containment must precede it.")
    if kernel32 is None and not sys.platform.startswith("win"):
        raise ContainmentError("Job Object containment requires Windows.")
    try:
        k32 = kernel32 or _kernel32()
        packaged = packaged_process(k32)
    except Exception as error:
        raise ContainmentError(f"Windows API unavailable: {type(error).__name__}: {error}") from error
    if packaged:
        raise ContainmentError("Packaged (MSIX / Microsoft Store) Python: its out-of-package child processes "
                               "escape job objects. Use a standard python.org interpreter.")
    report = enter_job(k32)
    report["canary"] = launch_canary(spawn)
    report["packaged_python"] = False
    return report


def enter_job(kernel32: Any = None) -> Dict[str, Any]:
    """Create, configure, assign and verify the job only (no packaging check, no canary)."""
    global _JOB_HANDLE
    try:
        ctypes, wintypes, EXTENDED_LIMIT, ACCOUNTING = _structures()
        k32 = kernel32 or _kernel32()
    except Exception as error:
        raise ContainmentError(f"Windows job API unavailable: {type(error).__name__}: {error}") from error

    def last_error() -> int:
        return ctypes.get_last_error()

    me = k32.GetCurrentProcess()
    prior = wintypes.BOOL(False)
    if not k32.IsProcessInJob(me, None, ctypes.byref(prior)):
        raise ContainmentError(f"IsProcessInJob (prior membership) failed: error {last_error()}.")
    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise ContainmentError(f"CreateJobObjectW failed: error {last_error()}.")
    limits = EXTENDED_LIMIT()
    limits.BasicLimitInformation.LimitFlags = REQUIRED_FLAGS
    limits.BasicLimitInformation.ActiveProcessLimit = ACTIVE_PROCESS_LIMIT
    if not k32.SetInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits),
                                       ctypes.sizeof(limits)):
        raise ContainmentError(f"SetInformationJobObject failed: error {last_error()}.")
    if not k32.AssignProcessToJobObject(job, me):
        raise ContainmentError(f"AssignProcessToJobObject failed: error {last_error()} "
                               "(a parent job may forbid nesting).")
    # ---- verification, read back from Windows ----
    in_job = wintypes.BOOL(False)
    if not k32.IsProcessInJob(me, job, ctypes.byref(in_job)) or not in_job.value:
        raise ContainmentError("Verification failed: the worker is not in its job.")
    got = EXTENDED_LIMIT()
    if not k32.QueryInformationJobObject(job, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(got),
                                         ctypes.sizeof(got), None):
        raise ContainmentError(f"QueryInformationJobObject (limits) failed: error {last_error()}.")
    flags = int(got.BasicLimitInformation.LimitFlags)
    limit = int(got.BasicLimitInformation.ActiveProcessLimit)
    if flags != REQUIRED_FLAGS or limit != ACTIVE_PROCESS_LIMIT:
        raise ContainmentError(f"Verification failed: LimitFlags=0x{flags:x}, ActiveProcessLimit={limit}.")
    acct = ACCOUNTING()
    if not k32.QueryInformationJobObject(job, JOB_OBJECT_BASIC_ACCOUNTING_INFORMATION, ctypes.byref(acct),
                                         ctypes.sizeof(acct), None):
        raise ContainmentError(f"QueryInformationJobObject (accounting) failed: error {last_error()}.")
    if int(acct.ActiveProcesses) != 1:
        raise ContainmentError(f"Verification failed: {acct.ActiveProcesses} active processes in the job.")
    _JOB_HANDLE = job
    return {"contained": True, "limit_flags": f"0x{flags:x}", "active_process_limit": limit,
            "breakaway_ok": bool(flags & JOB_OBJECT_LIMIT_BREAKAWAY_OK),
            "silent_breakaway_ok": bool(flags & JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK),
            "in_job": True, "active_processes": int(acct.ActiveProcesses), "nested": bool(prior.value),
            "metatrader5_imported_before": False}
