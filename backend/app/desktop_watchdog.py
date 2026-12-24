"""Desktop-only watchdog that exits child processes when Electron dies.

The Electron main process normally terminates uvicorn and the Skill worker
during ``before-quit``.  This watchdog is a best-effort fallback for abnormal
Electron termination (crash, SIGKILL, test harness timeout).  It is enabled
only when ``DESKTOP_PARENT_PID`` is explicitly set by the desktop shell.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time

_WINDOWS_STILL_ACTIVE = 259
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


def _parent_process_alive(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == _WINDOWS_STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)

    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        # The process exists but this user cannot signal it.
        return True
    except OSError:
        return False
    return True


def start_parent_watchdog() -> None:
    raw_pid = os.getenv("DESKTOP_PARENT_PID", "").strip()
    if not raw_pid or os.getenv("DESKTOP_PARENT_WATCHDOG_DISABLED") == "1":
        return

    try:
        parent_pid = int(raw_pid)
    except ValueError:
        return
    if parent_pid <= 0:
        return

    def watch() -> None:
        while True:
            time.sleep(2)
            if not _parent_process_alive(parent_pid):
                os._exit(0)

    thread = threading.Thread(
        target=watch,
        name="desktop-parent-watchdog",
        daemon=True,
    )
    thread.start()
