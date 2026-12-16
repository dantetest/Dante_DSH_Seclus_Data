"""Independent watchdog process: owns a Job Object and runs one worker.

The parent waits only for this watchdog. Worker stdout/stderr go to files, never
to a pipe, so a hung grandchild cannot keep the parent blocked on EOF.

Usage:
  python watchdog_run.py TIMEOUT RESULT_JSON STDOUT_LOG STDERR_LOG -- CMD...
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from win_job import JobObject

from proc_util import hidden_process_kwargs


def main() -> int:
    timeout = float(sys.argv[1])
    result_path = Path(sys.argv[2])
    stdout_path = Path(sys.argv[3])
    stderr_path = Path(sys.argv[4])
    try:
        sep = sys.argv.index("--")
    except ValueError:
        sep = 5
    cmd = sys.argv[sep + 1:]
    stdout_path.parent.mkdir(parents=True, exist_ok=True)
    stderr_path.parent.mkdir(parents=True, exist_ok=True)
    result = {"started": time.time(), "timed_out": False}
    with stdout_path.open("w", encoding="utf-8", errors="replace") as out_fh, \
            stderr_path.open("w", encoding="utf-8", errors="replace") as err_fh:
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if os.name == "nt" else 0
        spawn_kwargs = hidden_process_kwargs()
        if os.name == "nt":
            # Keep the dedicated process group flag (used for cleanup) and add
            # CREATE_NO_WINDOW so the one-shot worker does not flash/open a console.
            flags |= int(spawn_kwargs.get("creationflags", 0))
            spawn_kwargs["creationflags"] = flags
        proc = subprocess.Popen(cmd, stdout=out_fh, stderr=err_fh,
                                stdin=subprocess.DEVNULL, **spawn_kwargs)
        job = None
        if os.name == "nt":
            try:
                job = JobObject()
                job.assign(proc)
            except Exception as exc:  # noqa: BLE001
                result["job_error"] = f"{type(exc).__name__}: {exc}"
        deadline = time.monotonic() + timeout
        rc = None
        while True:
            rc = proc.poll()
            if rc is not None:
                break
            if time.monotonic() >= deadline:
                result["timed_out"] = True
                if job is not None:
                    # Close handle first: KILL_ON_JOB_CLOSE terminates the tree
                    # without blocking in TerminateJobObject.
                    try:
                        job.close()
                    except Exception:
                        pass
                    job = None
                else:
                    proc.kill()
                # Poll rather than wait: on Windows wait/communicate can block
                # on inherited pipe handles.
                give_up = time.monotonic() + 10
                while proc.poll() is None and time.monotonic() < give_up:
                    time.sleep(0.1)
                try:
                    proc.kill()
                except Exception:
                    pass
                break
            time.sleep(0.2)
        result["returncode"] = proc.poll() if proc.poll() is not None else rc
        if job is not None:
            job.close()
    result["sec"] = round(time.time() - result["started"], 2)
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                           encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
