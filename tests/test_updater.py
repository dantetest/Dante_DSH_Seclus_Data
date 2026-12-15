# -*- coding: utf-8 -*-
"""客户端更新（app/updater.py）单元测试：版本比较、平台隔离、URL 解析、下载校验、安装门禁。"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))
import updater  # noqa: E402


class _State:
    def __init__(self) -> None:
        self.manifest: bytes = b"{}"
        self.files: dict[str, bytes] = {}


def _make_server():
    state = _State()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # noqa: A003
            return

        def do_GET(self):  # noqa: N802
            path = self.path.split("?")[0]
            if path == "/latest.json":
                body, ctype = state.manifest, "application/json"
            elif path.startswith("/files/"):
                data = state.files.get(path[len("/files/"):])
                if data is None:
                    self.send_error(404)
                    return
                body, ctype = data, "application/octet-stream"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    port = httpd.server_address[1]
    return state, httpd, f"http://127.0.0.1:{port}/latest.json"


@pytest.fixture()
def manifest_server():
    state, httpd, url = _make_server()
    try:
        yield state, url
    finally:
        httpd.shutdown()
        httpd.server_close()


def _names(version: str) -> dict[str, str]:
    return {
        "windows_installer": f"Seclus_Data_Setup_{version}_x64.exe",
        "windows_portable": f"Seclus_Data-{version}-win64-portable.zip",
        "macos_arm64": f"Seclus_Data-{version}-arm64.dmg",
        "macos_x64": f"Seclus_Data-{version}-x64.dmg",
    }


def _manifest(version: str, port_url: str, keys: list[str] | None = None, **asset_over) -> dict:
    base = port_url.rsplit("/latest.json", 1)[0]
    names = _names(version)
    assets = {}
    for key in (keys if keys is not None else list(names)):
        assets[key] = {
            "name": names[key],
            "url": f"{base}/files/{key}",
            "size": 1234,
            "sha256": "A" * 64,
        }
        if key in asset_over:
            assets[key].update(asset_over[key])
    return {
        "version": version,
        "tag": f"v{version}",
        "published_at": "2026-12-14T23:00:00+08:00",
        "release_url": "https://seclus.blctek.com/en/download",
        "notes": "test notes",
        "assets": assets,
    }


def _put(state: _State, manifest: dict) -> None:
    state.manifest = json.dumps(manifest, ensure_ascii=False).encode("utf-8")


def _mgr(tmp_path: Path, url: str, **kw) -> updater.UpdateManager:
    kw.setdefault("current_version", "3.1.2")
    return updater.UpdateManager(tmp_path, manifest_url=url, timeout=5, **kw)


# ── 版本 / 资产选择 / URL ──
def test_version_compare():
    assert updater._is_newer("3.1.3", "3.1.2")
    assert updater._is_newer("3.10.0", "3.9.9")
    assert updater._is_newer("v3.1.10", "3.1.9")
    assert not updater._is_newer("3.1.2", "3.1.2")
    assert not updater._is_newer("3.1.2", "3.1.3")


def test_platform_isolation_selection():
    assets = {
        "windows_portable": {"name": "Seclus_Data-3.1.3-win64-portable.zip",
                             "url": "/updates/Seclus_Data-3.1.3-win64-portable.zip", "size": 10, "sha256": "A" * 64},
        "windows_installer": {"name": "Seclus_Data_Setup_3.1.3_x64.exe",
                              "url": "/updates/Seclus_Data_Setup_3.1.3_x64.exe", "size": 10, "sha256": "A" * 64},
        "macos_arm64": {"name": "Seclus_Data-3.1.3-arm64.dmg",
                        "url": "/updates/Seclus_Data-3.1.3-arm64.dmg", "size": 10, "sha256": "A" * 64},
        "macos_x64": {"name": "Seclus_Data-3.1.3-x64.dmg",
                      "url": "/updates/Seclus_Data-3.1.3-x64.dmg", "size": 10, "sha256": "A" * 64},
    }
    assert updater._select_update_asset(assets, "windows", "x64")[:2] == ("windows_portable", "portable")
    assert updater._select_update_asset(assets, "macos", "arm64")[:2] == ("macos_arm64", "dmg")
    assert updater._select_update_asset(assets, "macos", "x64")[:2] == ("macos_x64", "dmg")
    # 只有 installer：Windows 回退手动安装包
    only_inst = {"windows_installer": assets["windows_installer"]}
    assert updater._select_update_asset(only_inst, "windows", "x64") == (
        "windows_installer", "installer", "manual")
    # 跨平台：Windows 不拿 dmg，macOS 不拿 zip/exe
    assert updater._select_update_asset({"macos_arm64": assets["macos_arm64"]}, "windows", "x64") is None
    assert updater._select_update_asset({"windows_portable": assets["windows_portable"]}, "macos", "arm64") is None
    assert updater._select_update_asset({"windows_installer": assets["windows_installer"]}, "macos", "x64") is None
    # 架构错配：arm64 机不拿 x64 DMG；文件名带错平台标记也拒绝
    assert updater._select_update_asset({"macos_x64": assets["macos_x64"]}, "macos", "arm64") is None
    bad = {"windows_portable": {"name": "Seclus_Data-3.1.3-macos-arm64.zip", "url": "/updates/Seclus_Data-3.1.3-win64-portable.zip",
                                "size": 10, "sha256": "A" * 64}}
    assert updater._select_update_asset(bad, "windows", "x64") is None
    bad_mac = {"macos_arm64": {"name": "Seclus_Data-3.1.3-x64.dmg", "url": "/updates/Seclus_Data-3.1.3-x64.dmg",
                               "size": 10, "sha256": "A" * 64}}
    assert updater._select_update_asset(bad_mac, "macos", "arm64") is None


def test_relative_url_resolution():
    assert updater._resolve_asset_url("https://seclus.blctek.com/updates/latest.json",
                                      "/updates/Seclus_Data-3.1.3-win64-portable.zip") == \
        "https://seclus.blctek.com/updates/Seclus_Data-3.1.3-win64-portable.zip"
    assert updater._resolve_asset_url("http://127.0.0.1:9000/updates/latest.json",
                                      "/updates/Seclus_Data-3.1.3-arm64.dmg") == \
        "http://127.0.0.1:9000/updates/Seclus_Data-3.1.3-arm64.dmg"
    assert updater._resolve_asset_url("https://seclus.blctek.com/updates/latest.json",
                                      "https://cdn.example.com/a.zip") == "https://cdn.example.com/a.zip"
    for bad in ("file:///etc/passwd", "javascript:alert(1)", "ftp://x/y"):
        with pytest.raises(ValueError):
            updater._resolve_asset_url("https://seclus.blctek.com/updates/latest.json", bad)


# ── check ──
def test_check_available_and_platform_asset(manifest_server, tmp_path):
    state, url = manifest_server
    _put(state, _manifest("3.1.3", url))
    m = _mgr(tmp_path, url, platform_id="windows", arch="x64")
    st = m.check()
    assert st["phase"] == "available" and st["available"] is True
    assert st["version"] == "3.1.3" and st["current_version"] == "3.1.2"
    assert st["asset"]["asset_key"] == "windows_portable"
    assert st["asset"]["kind"] == "portable" and st["manual"] is False
    assert st["asset"]["url"].startswith("http://127.0.0.1:")
    assert st["asset"]["sha256"] == "A" * 64
    assert st["mode"] == "auto" and st["platform_label"]

    # macOS 选 DMG 且为手动
    m2 = _mgr(tmp_path, url, platform_id="macos", arch="arm64")
    st2 = m2.check()
    assert st2["phase"] == "available" and st2["asset"]["asset_key"] == "macos_arm64"
    assert st2["asset"]["kind"] == "dmg" and st2["manual"] is True and st2["mode"] == "manual"
    assert "DMG" in st2["error"]


def test_check_no_update_and_missing_platform(manifest_server, tmp_path):
    state, url = manifest_server
    _put(state, _manifest("3.1.2", url))
    st = _mgr(tmp_path, url, platform_id="windows", arch="x64").check()
    assert st["phase"] == "no_update" and st["available"] is False
    assert st["version"] == "3.1.2" and st["error"] == ""

    # 只有 macOS 资产，Windows 检查必须报错且不选中任何资产
    _put(state, _manifest("3.1.3", url, ["macos_arm64", "macos_x64"]))
    st = _mgr(tmp_path, url, platform_id="windows", arch="x64").check()
    assert st["phase"] == "error" and st["available"] is False and st["asset"] is None
    assert "没有" in st["error"] or "no package" in st["error"].lower()

    # 非支持平台
    st = _mgr(tmp_path, url, platform_id="other", arch="x64").check()
    assert st["phase"] == "error" and st["available"] is False


def test_check_bad_manifest(manifest_server, tmp_path):
    state, url = manifest_server
    state.manifest = b"not-json"
    st = _mgr(tmp_path, url).check()
    assert st["phase"] == "error" and st["available"] is False and "检查更新失败" in st["error"]

    _put(state, {"version": "", "assets": {}})
    st = _mgr(tmp_path, url).check()
    assert st["phase"] == "error" and "version" in st["error"]


def test_check_disabled_env(manifest_server, tmp_path, monkeypatch):
    state, url = manifest_server
    _put(state, _manifest("3.1.3", url))
    monkeypatch.setenv("V3_UPDATE_DISABLED", "1")
    st = _mgr(tmp_path, url, platform_id="windows", arch="x64").check()
    assert st["phase"] == "error" and "关闭" in st["error"]


# ── 下载校验 ──
def _wait_phase(m: updater.UpdateManager, timeout: float = 20.0) -> dict:
    deadline = time.monotonic() + timeout
    st = m.status()
    while time.monotonic() < deadline:
        st = m.status()
        if st["phase"] in ("ready", "error"):
            return st
        time.sleep(0.2)
    return st


def test_download_verifies_and_rejects_bad_hash(manifest_server, tmp_path):
    state, url = manifest_server
    payload = b"PK\x03\x04" + b"seclus-test-update-" * 200
    good_sha = hashlib.sha256(payload).hexdigest().upper()
    rel = "windows_portable"
    _put(state, _manifest("3.1.3", url, [rel], **{rel: {
        "size": len(payload), "sha256": good_sha,
        "url": f"{url.rsplit('/latest.json', 1)[0]}/files/{rel}"}}))
    state.files[rel] = payload

    m = _mgr(tmp_path / "good", url, platform_id="windows", arch="x64")
    assert m.check()["phase"] == "available"
    st = m.start_download()
    assert st["phase"] == "downloading"
    st = _wait_phase(m)
    assert st["phase"] == "ready" and st["progress"] == 100
    expected = tmp_path / "good" / "updates" / "3.1.3" / "Seclus_Data-3.1.3-win64-portable.zip"
    assert expected.is_file() and expected.read_bytes() == payload

    # 错误 SHA：必须报错且不落成正式文件
    _put(state, _manifest("3.1.3", url, [rel], **{rel: {"size": len(payload), "sha256": "B" * 64}}))
    m2 = _mgr(tmp_path / "badsha", url, platform_id="windows", arch="x64")
    m2.check()
    m2.start_download()
    st = _wait_phase(m2)
    assert st["phase"] == "error" and "SHA-256" in st["error"]
    assert not (tmp_path / "badsha" / "updates" / "3.1.3" / "Seclus_Data-3.1.3-win64-portable.zip").exists()

    # 错误体积：必须报错
    _put(state, _manifest("3.1.3", url, [rel], **{rel: {"size": len(payload) + 10, "sha256": good_sha}}))
    m3 = _mgr(tmp_path / "badsize", url, platform_id="windows", arch="x64")
    m3.check()
    m3.start_download()
    st = _wait_phase(m3)
    assert st["phase"] == "error" and "大小不符" in st["error"]


def test_manual_package_download_refused(manifest_server, tmp_path):
    state, url = manifest_server
    _put(state, _manifest("3.1.3", url))
    # Windows 只有安装包 -> manual，不允许应用内下载
    _put(state, _manifest("3.1.3", url, ["windows_installer"]))
    m = _mgr(tmp_path, url, platform_id="windows", arch="x64")
    assert m.check()["phase"] == "available"
    st = m.start_download()
    assert st["phase"] == "available" and "手动" in st["error"]
    # macOS DMG -> 同样拒绝应用内下载
    _put(state, _manifest("3.1.3", url))
    m2 = _mgr(tmp_path / "mac", url, platform_id="macos", arch="x64")
    assert m2.check()["phase"] == "available"
    st = m2.start_download()
    assert st["phase"] == "available" and "手动" in st["error"]


# ── 安装门禁 ──
def test_install_gates(manifest_server, tmp_path):
    state, url = manifest_server
    _put(state, _manifest("3.1.3", url))
    m = _mgr(tmp_path, url, platform_id="windows", arch="x64", frozen=True)
    st = m.install()
    assert st["phase"] != "installing" and "尚未下载" in st["error"]

    # 非 Windows：拒绝
    m2 = _mgr(tmp_path / "mac", url, platform_id="macos", arch="arm64", frozen=True)
    m2.check()
    m2._set(phase="ready", asset={"kind": "portable", "name": "x.zip", "size": 1,
                                  "sha256": "A" * 64, "url": "http://x/y", "asset_key": "windows_portable",
                                  "manual": False})
    st = m2.install()
    assert st["phase"] == "error" and "不支持" in st["error"]

    # 源码模式：拒绝自动替换
    m3 = _mgr(tmp_path / "src", url, platform_id="windows", arch="x64", frozen=False)
    m3.check()
    m3._set(phase="ready", asset={"kind": "portable", "name": "x.zip", "size": 1,
                                  "sha256": "A" * 64, "url": "http://x/y", "asset_key": "windows_portable",
                                  "manual": False})
    st = m3.install()
    assert st["phase"] == "error" and "打包版" in st["error"]

    # ready 但不是 portable（installer）-> 拒绝
    m4 = _mgr(tmp_path / "inst", url, platform_id="windows", arch="x64", frozen=True)
    m4.check()
    m4._set(phase="ready", asset={"kind": "installer", "name": "x.exe", "size": 1,
                                  "sha256": "A" * 64, "url": "http://x/y", "asset_key": "windows_installer",
                                  "manual": True})
    st = m4.install()
    assert st["phase"] == "error" and "手动" in st["error"]


def test_helper_script_is_ascii_and_safe():
    helper = updater._HELPER
    helper.encode("ascii")  # helper 写成 utf-8-sig；纯 ASCII 避免任何编码意外
    assert "robocopy" in helper and "Seclus_Data.exe" in helper
    assert "Stop-Process" in helper and "ExtractToDirectory" in helper
    assert "Seclus_Data\\Seclus_Data.exe" in helper
