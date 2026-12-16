# -*- coding: utf-8 -*-
"""Windows: background workers must spawn without visible console windows.

Users saw two `Seclus_Data_Worker.exe --daemon` console boxes after launching the
installed app. Workers stay console executables (they exchange JSON over pipes),
but every spawn path must pass CREATE_NO_WINDOW + hidden STARTUPINFO.
"""
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
if str(APP) not in sys.path:
    sys.path.insert(0, str(APP))

import proc_util  # noqa: E402


def test_hidden_process_kwargs():
    kw = proc_util.hidden_process_kwargs()
    if os.name == "nt":
        assert kw["creationflags"] & 0x08000000  # CREATE_NO_WINDOW
        si = kw["startupinfo"]
        assert si.dwFlags & subprocess.STARTF_USESHOWWINDOW
        assert si.wShowWindow == subprocess.SW_HIDE
    else:
        assert kw == {}


def test_all_worker_spawn_sites_use_hidden_kwargs():
    for rel in ("daemon_pool.py", "watchdog_run.py", "server.py"):
        text = (APP / rel).read_text(encoding="utf-8")
        assert "hidden_process_kwargs" in text, rel
    # spec bundles the helper into the frozen app
    spec = (ROOT / "desktop" / "app.spec").read_text(encoding="utf-8")
    assert '"proc_util"' in spec


def test_daemon_pool_spawns_hidden(monkeypatch):
    import daemon_pool

    captured = {}

    class FakeProc:
        def __init__(self):
            self.stdout = iter(['{"ready": true}\n'])
            self.stdin = io.StringIO()

        def poll(self):
            return None

        def kill(self):
            pass

        def wait(self, timeout=None):
            return 0

    def fake_popen(cmd, **kwargs):
        captured["cmd"] = cmd
        captured.update(kwargs)
        return FakeProc()

    monkeypatch.setattr(daemon_pool.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(daemon_pool, "_spawn_cmd",
                        lambda: ["Seclus_Data_Worker.exe", "--daemon"])
    worker = daemon_pool.DaemonWorker(0, Path(tempfile.mkdtemp(prefix="v3_daemon_ut_")))
    assert worker.ready is True
    if os.name == "nt":
        assert captured["creationflags"] & 0x08000000
        assert captured["startupinfo"].wShowWindow == subprocess.SW_HIDE
    assert captured["stdin"] is subprocess.PIPE
    assert captured["stdout"] is subprocess.PIPE
    worker.stop()


def test_watchdog_run_merges_flags(monkeypatch, tmp_path):
    import watchdog_run

    captured = {}

    class FakeProc:
        def poll(self):
            return 0

        def wait(self, timeout=None):
            return 0

        pid = 123456

    def fake_popen(cmd, **kwargs):
        captured.update(kwargs)
        return FakeProc()

    monkeypatch.setattr(watchdog_run.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(watchdog_run, "JobObject", lambda: (_ for _ in ()).throw(RuntimeError("no job")))
    monkeypatch.setattr(sys, "argv", [
        "watchdog_run.py", "5", str(tmp_path / "r.json"), str(tmp_path / "o.log"),
        str(tmp_path / "e.log"), "--", sys.executable, "-c", "pass",
    ])
    rc = watchdog_run.main()
    assert rc == 0
    if os.name == "nt":
        flags = captured["creationflags"]
        assert flags & 0x08000000  # CREATE_NO_WINDOW
        assert flags & 0x00000200  # CREATE_NEW_PROCESS_GROUP kept
        assert captured["startupinfo"].wShowWindow == subprocess.SW_HIDE
