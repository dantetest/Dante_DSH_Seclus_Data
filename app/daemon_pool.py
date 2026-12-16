"""Pool of long-lived worker daemons."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path

from proc_util import hidden_process_kwargs

APP = Path(__file__).resolve().parent if not getattr(sys, "frozen", False) else Path(
    getattr(sys, "_MEIPASS", Path(sys.executable).parent))
PY = sys.executable


def _spawn_cmd() -> list[str]:
    """Worker command; PyInstaller builds ship a side-by-side console worker exe."""
    if getattr(sys, "frozen", False):
        name = "Seclus_Data_Worker.exe" if os.name == "nt" else "Seclus_Data_Worker"
        exe = Path(sys.executable).parent / name
        if exe.is_file():
            return [str(exe), "--daemon"]
    return [PY, str(Path(__file__).resolve().parent / "worker_daemon.py")]


class DaemonWorker:
    def __init__(self, idx: int, log_dir: Path):
        self.idx = idx
        self.log_dir = log_dir
        self.proc: subprocess.Popen | None = None
        self.lock = threading.Lock()
        self.ready = False
        self.job = None
        self._restart()

    def _restart(self):
        self.stop()
        log = self.log_dir / f"worker_daemon_{self.idx}.log"
        self._log = log.open("a", encoding="utf-8")
        self._q: queue.Queue = queue.Queue()
        env = dict(os.environ)
        env["PYTHONPATH"] = str(APP)
        env["ZY_V3_VISUAL_MODELS"] = "0"
        self.proc = subprocess.Popen(
            _spawn_cmd(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self._log, text=True, encoding="utf-8",
            errors="replace", bufsize=1, env=env, cwd=str(APP.parent),
            **hidden_process_kwargs())
        threading.Thread(target=self._reader, daemon=True).start()
        try:
            self.ready = bool(self._q.get(timeout=60).get("ready"))
        except Exception:
            self.ready = False

    def _reader(self):
        try:
            for line in self.proc.stdout:
                line = line.strip()
                if line:
                    self._q.put(json.loads(line))
        except Exception:
            pass

    def stop(self):
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    pass
        except Exception:
            pass
        self.ready = False

    def submit(self, req: dict, timeout: float) -> dict:
        with self.lock:
            if not self.proc or self.proc.poll() is not None or not self.ready:
                self._restart()
            if not self.ready:
                raise RuntimeError("worker_daemon_not_ready")
            self.proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            self.proc.stdin.flush()
            try:
                resp = self._q.get(timeout=timeout)
            except queue.Empty:
                self.stop()
                raise RuntimeError("worker_daemon_timeout")
            if not resp.get("done"):
                raise RuntimeError("worker_daemon_bad_response")
            return resp


class DaemonPool:
    def __init__(self, size: int, log_dir: Path):
        self._workers = queue.Queue()
        self._all = [DaemonWorker(i, log_dir) for i in range(size)]
        for w in self._all:
            self._workers.put(w)

    def run(self, req: dict, timeout: float) -> dict:
        worker = self._workers.get()
        try:
            return worker.submit(req, timeout)
        finally:
            self._workers.put(worker)

    def close(self):
        for w in self._all:
            w.stop()
