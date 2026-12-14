# -*- coding: utf-8 -*-
"""客户端更新自检（跨平台，CI 与本地发布前都可跑）。

用法：
    python desktop/update_selftest.py "dist/Seclus Data.app"     # macOS（.app 或可执行文件）
    python desktop/update_selftest.py "dist\\Seclus_Data"         # Windows onedir
    python desktop/update_selftest.py --expect-version 3.1.3 ...

做什么：
1. 启动被测 app（--serve-only）并让它指向本地 HTTP 的 latest.json；
2. POST /api/update/check → 断言按当前平台/架构选中正确资产（Windows 优先 portable；macOS 对应 arm64/x64 DMG）；
3. 跨平台清单（只有对方平台资产）→ 断言拒绝，绝不回退到其它平台包；
4. macOS：/api/update/download 与 /api/update/install 均拒绝自动下载/安装（只走手动 DMG）；
   Windows：portable 下载会校验 SHA-256（错误哈希被拒），install 在未 ready 时被拒；只有安装包时走 manual；
5. 清单版本 == 当前版本 → no_update；GET /api/update/status 契约字段齐全。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SLUGS = {
    "windows_installer": "/dl/installer",
    "windows_portable": "/dl/portable",
    "macos_arm64": "/dl/mac-arm64",
    "macos_x64": "/dl/mac-x64",
}

MANIFEST_STATE: dict = {"manifest": {}}
FILE_STATE: dict = {"files": {}}


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A003
        return

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/latest.json":
            body = json.dumps(MANIFEST_STATE["manifest"], ensure_ascii=False).encode("utf-8")
            ctype = "application/json; charset=utf-8"
        elif path.startswith("/files/"):
            key = path[len("/files/"):]
            data = FILE_STATE["files"].get(key)
            if data is None:
                self.send_error(404)
                return
            body = data
            ctype = "application/octet-stream"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _resolve_exe(target: str) -> Path:
    p = Path(target)
    candidates = [
        p / "Contents" / "MacOS" / "Seclus_Data",
        p / "Seclus_Data.app" / "Contents" / "MacOS" / "Seclus_Data",
        p / "Seclus_Data.exe",
        p / "Seclus_Data",
    ]
    for c in candidates:
        if c.is_file():
            return c.resolve()
    if p.is_file():
        return p.resolve()
    raise FileNotFoundError(f"找不到 Seclus_Data 可执行文件：{target}")


def _http(method: str, url: str, body: bytes | None = None, timeout: float = 30.0):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = body
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = {"raw": raw.decode("utf-8", "replace")}
        return exc.code, payload


def _platform_expect() -> tuple[str, str, str, str, bool]:
    """返回 (platform_id, arch, expected_asset_key, expected_kind, expected_manual)。"""
    if sys.platform.startswith("win"):
        return "windows", "x64", "windows_portable", "portable", False
    if sys.platform == "darwin":
        machine = (platform.machine() or "").lower()
        arch = "arm64" if machine in ("arm64", "aarch64") else "x64"
        key = "macos_arm64" if arch == "arm64" else "macos_x64"
        return "macos", arch, key, "dmg", True
    return "other", (platform.machine() or "").lower(), "", "", False


def _names(version: str) -> dict[str, str]:
    return {
        "windows_installer": f"Seclus_Data_Setup_{version}_x64.exe",
        "windows_portable": f"Seclus_Data-{version}-win64-portable.zip",
        "macos_arm64": f"Seclus_Data-{version}-arm64.dmg",
        "macos_x64": f"Seclus_Data-{version}-x64.dmg",
    }


def _assets(version: str, port: int, keys: list[str] | None = None) -> dict:
    names = _names(version)
    out = {}
    for key in (keys if keys is not None else list(names)):
        out[key] = {
            "name": names[key],
            "url": f"http://127.0.0.1:{port}/files/{key}",
            "size": 1234,
            "sha256": "A" * 64,
        }
    return out


def _manifest(version: str, port: int, keys: list[str] | None = None) -> dict:
    return {
        "version": version,
        "tag": f"v{version}",
        "published_at": "2026-12-14T23:00:00+08:00",
        "release_url": "https://seclus.blctek.com/en/download",
        "notes": "update selftest",
        "assets": _assets(version, port, keys),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="客户端更新自检")
    ap.add_argument("target", nargs="?", default="", help=".app / onedir / 可执行文件")
    ap.add_argument("--exe", default="", help="直接指定 Seclus_Data 可执行文件")
    ap.add_argument("--expect-version", default="")
    ap.add_argument("--dev-server", action="store_true",
                    help="开发模式：直接起 app/server.py（不打包也能自检 /api/update/* 契约）")
    ap.add_argument("--work-dir", default="",
                    help="临时数据目录的父目录（默认系统临时目录；受限环境可指向可写目录）")
    args = ap.parse_args(argv)

    target = args.exe or args.target
    if not target and not args.dev_server:
        print("用法: python desktop/update_selftest.py <dist/Seclus Data.app | dist\\Seclus_Data>", file=sys.stderr)
        return 2
    if args.dev_server:
        exe = (ROOT / "app" / "server.py").resolve()
        print(f"[update-selftest] dev server={exe}")
    else:
        exe = _resolve_exe(target)
        print(f"[update-selftest] exe={exe}")

    # 本地 latest.json 服务器
    mport = _free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", mport), _Handler)
    mthread = threading.Thread(target=httpd.serve_forever, daemon=True, name="manifest-http")
    mthread.start()
    manifest_url = f"http://127.0.0.1:{mport}/latest.json"

    port = _free_port()
    work_parent = str(args.work_dir) if args.work_dir else None
    if work_parent:
        Path(work_parent).mkdir(parents=True, exist_ok=True)
    data_dir = Path(tempfile.mkdtemp(prefix="seclus_update_selftest_", dir=work_parent))
    log_path = data_dir / "app.log"
    env = os.environ.copy()
    env.update({
        "V3_APP_PORT": str(port), "V3_APP_HOST": "127.0.0.1",
        "V3_DATA_DIR": str(data_dir), "V3_DESKTOP": "1",
        "V3_UPDATE_URL": manifest_url,
        "V3_PAYWALL": "0", "V3_WORKER_DAEMON": "0", "ZY_V3_VISUAL_MODELS": "0",
        "PYTHONUTF8": "1",
    })
    log_fh = log_path.open("wb")
    popen_kwargs: dict = {}
    if os.name == "nt":
        popen_kwargs["creationflags"] = 0x00000200  # CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True
    if args.dev_server:
        cmd = [sys.executable, str(ROOT / "app" / "server.py")]
        cwd = str(ROOT)
    else:
        cmd = [str(exe), "--serve-only", "--port", str(port), "--data-dir", str(data_dir)]
        cwd = str(exe.parent)
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log_fh, stderr=subprocess.STDOUT,
                            **popen_kwargs)
    base = f"http://127.0.0.1:{port}"
    results: list[tuple[bool, str]] = []

    def ok(cond: bool, label: str, detail: str = "") -> bool:
        results.append((bool(cond), label + (f" :: {detail}" if detail else "")))
        print(("PASS " if cond else "FAIL ") + label + (f" :: {detail}" if detail else ""))
        return bool(cond)

    try:
        health = None
        deadline = time.monotonic() + 240
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                print(f"[update-selftest] app exited early rc={proc.poll()}")
                break
            try:
                status, data = _http("GET", base + "/api/health", timeout=3)
                if status == 200 and isinstance(data, dict) and data.get("v3"):
                    health = data
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not health:
            print("[update-selftest] app did not become healthy; log tail:")
            print(log_path.read_text(encoding="utf-8", errors="replace")[-3000:])
            for cand in (data_dir / "logs" / "desktop.log", data_dir / "data" / "logs" / "desktop.log"):
                if cand.is_file():
                    print(f"[update-selftest] {cand}:")
                    print(cand.read_text(encoding="utf-8", errors="replace")[-3000:])
            print(f"[update-selftest] port={port} mport={mport} proc_rc={proc.poll()}")
            return 1
        current = str(health.get("version") or "")
        print(f"[update-selftest] app up: version={current} port={port} platform={sys.platform}/{platform.machine()}")
        if args.expect_version:
            ok(current == args.expect_version, "health version == --expect-version", f"{current} vs {args.expect_version}")

        plat, arch, exp_key, exp_kind, exp_manual = _platform_expect()
        print(f"[update-selftest] expected: platform={plat} arch={arch} key={exp_key} kind={exp_kind} manual={exp_manual}")

        # 1) 未来版本：按平台/架构选中正确资产
        future = "9.9.9"
        MANIFEST_STATE["manifest"] = _manifest(future, mport)
        st, data = _http("POST", base + "/api/update/check", b"{}")
        ok(st == 200 and data.get("phase") == "available" and data.get("available") is True,
           "future manifest -> available", f"http={st} phase={data.get('phase')} err={data.get('error')}")
        ok(data.get("version") == future and data.get("current_version") == current,
           "version/current_version reported", f"{data.get('version')} / {data.get('current_version')}")
        asset = data.get("asset") or {}
        if plat == "other":
            ok(data.get("phase") == "error", "unsupported platform -> error", str(data.get("error")))
        else:
            ok(asset.get("asset_key") == exp_key, "platform/arch asset selected", f"{asset.get('asset_key')} vs {exp_key}")
            ok(asset.get("kind") == exp_kind, "asset kind", f"{asset.get('kind')} vs {exp_kind}")
            ok(bool(asset.get("manual")) == exp_manual, "manual flag", f"{asset.get('manual')} vs {exp_manual}")
            ok(bool(data.get("platform_label")), "platform_label set", str(data.get("platform_label")))
            ok(str(asset.get("url") or "").startswith(f"http://127.0.0.1:{mport}/files/"),
               "asset url resolved absolute", str(asset.get("url")))

            # 2) 跨平台清单：只有对方平台的资产 -> 必须拒绝（绝不回退）
            other_keys = [k for k in SLUGS if (k.startswith("macos") if plat == "windows" else k.startswith("windows"))]
            MANIFEST_STATE["manifest"] = _manifest(future, mport, other_keys)
            st, data = _http("POST", base + "/api/update/check", b"{}")
            ok(data.get("phase") == "error" and data.get("available") is False and not data.get("asset"),
               "cross-platform manifest rejected (no fallback)", f"phase={data.get('phase')} err={str(data.get('error'))[:80]}")

            # 3) 平台行为
            MANIFEST_STATE["manifest"] = _manifest(future, mport)
            if plat == "macos":
                st, data = _http("POST", base + "/api/update/download", b"{}")
                ok(data.get("phase") != "downloading" and not data.get("progress") and bool(data.get("error")),
                   "macOS download refused (manual DMG only)", f"phase={data.get('phase')} err={str(data.get('error'))[:80]}")
                st, data = _http("POST", base + "/api/update/install", b"{}")
                ok(data.get("phase") != "installing" and bool(data.get("error")),
                   "macOS install refused (manual DMG only)", f"phase={data.get('phase')} err={str(data.get('error'))[:80]}")
            elif plat == "windows":
                # portable：下载 -> 本地文件 1234B 但 SHA 不符 -> 必须报错
                FILE_STATE["files"] = {k: b"x" * 1234 for k in SLUGS}
                _http("POST", base + "/api/update/check", b"{}")
                st, data = _http("POST", base + "/api/update/download", b"{}")
                ok(data.get("phase") == "downloading", "Windows portable download starts", f"phase={data.get('phase')}")
                phase = data.get("phase")
                for _ in range(60):
                    _, data = _http("GET", base + "/api/update/status")
                    phase = data.get("phase")
                    if phase in ("ready", "error"):
                        break
                    time.sleep(0.5)
                ok(phase == "error" and ("SHA-256" in str(data.get("error")) or "下载更新包失败" in str(data.get("error"))),
                   "Windows bad SHA-256 rejected", f"phase={phase} err={str(data.get('error'))[:100]}")
                st, data = _http("POST", base + "/api/update/install", b"{}")
                ok(data.get("phase") != "installing" and bool(data.get("error")),
                   "Windows install refused when not ready", f"phase={data.get('phase')} err={str(data.get('error'))[:80]}")
                # 只有安装包时：manual fallback
                MANIFEST_STATE["manifest"] = _manifest(future, mport, ["windows_installer"])
                st, data = _http("POST", base + "/api/update/check", b"{}")
                a2 = data.get("asset") or {}
                ok(data.get("phase") == "available" and a2.get("kind") == "installer" and data.get("manual") is True,
                   "Windows installer-only -> manual", f"phase={data.get('phase')} kind={a2.get('kind')} manual={data.get('manual')}")
                st, data = _http("POST", base + "/api/update/download", b"{}")
                ok(data.get("phase") == "available" and bool(data.get("error")),
                   "Windows installer download refused", f"phase={data.get('phase')} err={str(data.get('error'))[:80]}")

        # 4) 无更新 + status 契约
        MANIFEST_STATE["manifest"] = _manifest(current, mport)
        st, data = _http("POST", base + "/api/update/check", b"{}")
        ok(data.get("phase") == "no_update" and data.get("available") is False and data.get("current_version") == current,
           "same version -> no_update", f"phase={data.get('phase')} ver={data.get('version')}")
        st, data = _http("GET", base + "/api/update/status")
        keys = ("phase", "available", "current_version", "platform", "arch", "platform_label", "mode", "manual")
        ok(st == 200 and all(k in data for k in keys), "GET /api/update/status contract", f"missing={[k for k in keys if k not in data]}")
    finally:
        # cleanup: app process tree + manifest server + temp dir
        try:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
            else:
                import signal
                try:
                    os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
                except Exception:
                    proc.kill()
        except Exception:
            pass
        try:
            httpd.shutdown()
            httpd.server_close()
        except Exception:
            pass
        try:
            log_fh.close()
        except Exception:
            pass
        failed = [r for r in results if not r[0]]
        if failed:
            print("[update-selftest] app log tail:")
            try:
                print(log_path.read_text(encoding="utf-8", errors="replace")[-2500:])
            except Exception:
                pass
        shutil.rmtree(data_dir, ignore_errors=True)

    failed = [r for r in results if not r[0]]
    print(f"[update-selftest] {len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
