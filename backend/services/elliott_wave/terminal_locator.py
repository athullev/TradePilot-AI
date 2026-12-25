"""
Exact-path targeting of ONE MetaTrader 5 terminal for the Elliott isolated worker.

``TRADEPILOT_ELLIOTT_MT5_PATH`` (Elliott worker only; nothing else reads it) names the full path of
the analysis terminal's ``terminal64.exe``, for example a portable Alpari install at
``C:\\MT5\\Alpari-Analysis\\terminal64.exe``. When it is set:

* The path must be absolute, name ``terminal64.exe`` and exist; otherwise ``PATH_INVALID``.
* Before connecting, exactly one running process must have that exact executable path (compared
  after ``realpath`` + ``normcase``). None -> ``TERMINAL_NOT_RUNNING``; several ->
  ``MULTIPLE_INSTANCES``. Terminals at OTHER paths (for example the shared terminal used by the
  :8000 backend) are counted but never touched.
* ``MetaTrader5.initialize(path=...)`` would START a terminal that is not running, so it is called
  only after the check passes. After connecting, the worker re-checks that the same process is
  still the only match and that ``terminal_info().path`` is the configured folder; otherwise it
  disconnects (``LAUNCH_DETECTED`` / ``WRONG_TERMINAL``).
* It never falls back to a path-less connection: an invalid setting fails closed.

Residual race (documented, not eliminable from Python): if the terminal exits in the milliseconds
between the check and ``initialize``, MetaTrader5 may start it. The post-connect check detects
that and disconnects; it never kills a terminal process.

Process listing uses the Windows API (``EnumProcesses`` + ``QueryFullProcessImageNameW``) read-only.
It does not contact any terminal.
"""

from __future__ import annotations

import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

PATH_ENV = "TRADEPILOT_ELLIOTT_MT5_PATH"
TERMINAL_IMAGE = "terminal64.exe"

Process = Tuple[int, str]
Lister = Callable[[], List[Process]]


def normalize(path: str) -> str:
    return os.path.normcase(os.path.realpath(os.path.abspath(path)))


def configured_path() -> Optional[str]:
    raw = (os.environ.get(PATH_ENV) or "").strip().strip('"')
    return raw or None


def _windows_terminal_processes() -> List[Process]:
    import ctypes
    from ctypes import wintypes

    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.QueryFullProcessImageNameW.argtypes = (wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD))
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    size = 4096
    while True:
        pids = (wintypes.DWORD * size)()
        needed = wintypes.DWORD()
        if not psapi.EnumProcesses(ctypes.byref(pids), ctypes.sizeof(pids), ctypes.byref(needed)):
            return []
        if needed.value < ctypes.sizeof(pids):
            break
        size *= 2
    out: List[Process] = []
    for pid in pids[: needed.value // ctypes.sizeof(wintypes.DWORD)]:
        if not pid:
            continue
        handle = k32.OpenProcess(0x1000, False, pid)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            continue
        try:
            buf = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(32768)
            if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(length)) and \
                    os.path.basename(buf.value).lower() == TERMINAL_IMAGE:
                out.append((int(pid), buf.value))
        finally:
            k32.CloseHandle(handle)
    return out


def terminal_processes() -> List[Process]:
    """(pid, executable path) of every running terminal64.exe. Empty when not determinable."""
    if not sys.platform.startswith("win"):
        return []
    try:
        return _windows_terminal_processes()
    except Exception:
        return []


def validate_path(path: Optional[str]) -> Optional[str]:
    """Reason the configured path is unusable, or None if it is acceptable."""
    if not path:
        return f"{PATH_ENV} is empty."
    if not os.path.isabs(path):
        return f"{PATH_ENV} must be an absolute path."
    if os.path.basename(path).lower() != TERMINAL_IMAGE:
        return f"{PATH_ENV} must name {TERMINAL_IMAGE} itself, not a folder or another program."
    if not os.path.isfile(path):
        return f"{PATH_ENV} does not exist: no file at the configured path."
    return None


def check_terminal(path: Optional[str], lister: Optional[Lister] = None) -> Dict[str, object]:
    """Exact-path gate. Never contacts a terminal."""
    invalid = validate_path(path)
    if invalid:
        return {"ok": False, "class": "PATH_INVALID", "reason": invalid, "pid": None, "other_terminals": None}
    target = normalize(path)
    procs = (lister or terminal_processes)()
    matches = sorted(pid for pid, exe in procs if normalize(exe) == target)
    others = sum(1 for pid, exe in procs if normalize(exe) != target)
    if not matches:
        return {"ok": False, "class": "TERMINAL_NOT_RUNNING", "pid": None, "other_terminals": others,
                "reason": "The configured terminal is not running. The Elliott worker never starts a terminal; "
                          "start it manually."}
    if len(matches) > 1:
        return {"ok": False, "class": "MULTIPLE_INSTANCES", "pid": None, "other_terminals": others,
                "reason": f"{len(matches)} processes run from the configured path; refusing to choose."}
    return {"ok": True, "class": "OK", "pid": matches[0], "other_terminals": others, "reason": None}


def same_folder(terminal_info_path: Optional[str], exe_path: str) -> bool:
    """terminal_info().path is the terminal's folder; compare with the configured executable's folder."""
    return bool(terminal_info_path) and normalize(terminal_info_path) == normalize(os.path.dirname(exe_path))
