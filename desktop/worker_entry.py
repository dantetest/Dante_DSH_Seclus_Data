"""Console entry point for the Seclus Data worker processes (PyInstaller side exe).

The GUI exe is windowed, so long-lived workers and the watchdog get their own
console binary (stdin/stdout pipes are the worker-daemon protocol):

    Seclus_Data_Worker --daemon
    Seclus_Data_Worker --watchdog TIMEOUT RESULT STDOUT STDERR -- CMD...
    Seclus_Data_Worker --once SRC OUT RESULT_LOCALE...   (see app/worker.py)

In source mode this file is not used: app/server.py and app/daemon_pool.py spawn
``python app/worker*.py`` directly.
"""
from __future__ import annotations

import sys


def _dispatch(argv: list[str]) -> int:
    if not argv:
        print("missing mode: --daemon | --watchdog | --once", file=sys.stderr)
        return 2
    mode, rest = argv[0], argv[1:]

    if mode == "--daemon":
        from worker_daemon import main as daemon_main
        sys.argv = ["worker_daemon"]
        return int(daemon_main() or 0)

    if mode == "--watchdog":
        from watchdog_run import main as watchdog_main
        sys.argv = ["watchdog_run"] + rest
        return int(watchdog_main() or 0)

    if mode == "--once":
        from worker import main as worker_main
        sys.argv = ["worker"] + rest
        return int(worker_main() or 0)

    print(f"unknown mode: {mode}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(_dispatch(sys.argv[1:]))
