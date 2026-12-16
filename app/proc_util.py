"""Process-spawn helpers.

On Windows the desktop app starts background worker processes
(``Seclus_Data_Worker.exe --daemon`` for the job pool, and
``Seclus_Data_Worker.exe --watchdog ... --once ...`` for single jobs).
Those workers are console executables because they exchange JSON over
stdin/stdout pipes, so spawning them normally opens one black console window
per worker — end users see two extra "Seclus_Data_Worker.exe" command boxes
and are afraid to close them.

``CREATE_NO_WINDOW`` + a hidden ``STARTUPINFO`` keeps the console subsystem
(and therefore the pipes) working while creating no visible window. The
spawned process keeps its stdout/stderr handles; only the window is suppressed.
"""
from __future__ import annotations

import os
import subprocess


def hidden_process_kwargs() -> dict:
    """Extra ``subprocess`` kwargs that suppress the console window on Windows.

    Safe no-op on macOS/Linux. Use with Popen/run for every background worker
    spawn. Do not merge into calls that already pass ``creationflags`` unless you
    OR the flags yourself (see ``watchdog_run.py``).
    """
    if os.name != "nt":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = subprocess.SW_HIDE
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    return {"creationflags": flags, "startupinfo": si}
