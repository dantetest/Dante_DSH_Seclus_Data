# -*- coding: utf-8 -*-
"""Seclus Data (V3) 客户端更新：latest.json → 平台/架构资产 → 校验 → 下载/安装或引导手动安装。

设计约束（与生产端 Sanitized_Data 一致）：
- 只在用户点「检查更新」/ 启动检查时联网；文件处理引擎不调用本模块。
- 不静默安装：必须由用户在界面上点「立即更新」「安装并重启」才下载/替换。
- 更新包必须大小 + SHA-256 校验通过，才允许执行。
- **平台隔离**：清单是按平台分键的资产表：
    windows_installer / windows_portable / macos_arm64 / macos_x64
  客户端只读自己平台、自己架构的键，并做扩展名/文件名/URL 交叉校验；
  Windows 绝不拿 .dmg，macOS 绝不拿 .exe/.zip。
- Windows：优先 windows_portable（绿色版 zip）自替换并重启；
  windows_installer 只作为「手动下载安装」入口，不自动执行安装器。
- macOS：只接受 macos_arm64 / macos_x64 的 .dmg，只给下载入口（不自动替换 .app）。
- latest.json 资产 URL 可为相对路径（按 manifest URL 解析）或绝对 http(s) URL。

清单地址：环境变量 V3_UPDATE_URL，缺省 https://seclus.blctek.com/updates/latest.json
关闭检查：环境变量 V3_UPDATE_DISABLED=1
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import ssl
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_MANIFEST_URL = "https://seclus.blctek.com/updates/latest.json"
_USER_AGENT = "seclus-data-updater/1"

# 清单资产键 → (kind, 允许的扩展名, 所属平台)
_ASSET_KINDS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "windows_portable": ("portable", (".zip",), "windows"),
    "windows_installer": ("installer", (".exe",), "windows"),
    "macos_arm64": ("dmg", (".dmg",), "macos"),
    "macos_x64": ("dmg", (".dmg",), "macos"),
}

# 反向黑名单：Windows 端拒绝 macOS / 磁盘映像标记；macOS 端拒绝 Windows 安装包标记。
_FORBIDDEN_TOKENS: dict[str, tuple[str, ...]] = {
    "windows": ("macos", "darwin", ".dmg", "apple"),
    "macos": ("windows", "win32", "win64", ".exe", ".zip", "setup"),
}


def _version_tuple(value: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", str(value or ""))
    return tuple(int(x) for x in nums[:4]) or (0,)


def _is_newer(remote: str, current: str) -> bool:
    return _version_tuple(remote) > _version_tuple(current)


def _asset_valid(asset: dict) -> bool:
    try:
        name = str(asset.get("name") or "")
        url = str(asset.get("url") or "")
        size = int(asset.get("size") or 0)
        digest = str(asset.get("sha256") or "").strip().upper()
        return (bool(name) and bool(url) and size > 0
                and re.fullmatch(r"[0-9A-F]{64}", digest) is not None)
    except Exception:
        return False


def _resolve_asset_url(manifest_url: str, raw_url: str) -> str:
    """解析资产 URL：相对路径按 manifest 地址补全；只允许 http(s)。"""
    url = str(raw_url or "").strip()
    if not url:
        raise ValueError("资产缺少 url")
    absolute = urllib.parse.urljoin(str(manifest_url or ""), url)
    parsed = urllib.parse.urlparse(absolute)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"资产 URL 必须是 http(s)：{url!r}")
    return absolute


# ── 平台识别与资产选择（平台隔离的核心） ──
def _platform_id() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "other"


def _arch_id() -> str:
    machine = (platform.machine() or "").strip().lower()
    if machine in ("arm64", "aarch64"):
        return "arm64"
    if machine in ("x86_64", "amd64", "x64"):
        return "x64"
    return machine or "unknown"


def _platform_label(platform_id: str, arch: str) -> str:
    if platform_id == "windows":
        return "Windows x64"
    if platform_id == "macos":
        if arch == "arm64":
            return "macOS Apple Silicon（arm64）"
        if arch == "x64":
            return "macOS Intel（x64）"
        return f"macOS（{arch}）"
    return platform_id


def _platform_asset_keys(platform_id: str, arch: str) -> list[tuple[str, str]]:
    """当前平台允许的资产键顺序：(asset_key, mode)。auto=应用内自动替换，manual=手动下载安装。"""
    if platform_id == "windows":
        return [("windows_portable", "auto"), ("windows_installer", "manual")]
    if platform_id == "macos":
        if arch == "arm64":
            return [("macos_arm64", "manual")]
        if arch == "x64":
            return [("macos_x64", "manual")]
        return []
    return []


def _asset_matches(key: str, asset: dict, platform_id: str, arch: str) -> bool:
    """交叉校验：键的平台归属、扩展名、反平台标记、macOS 架构标记。"""
    meta = _ASSET_KINDS.get(key)
    if not meta:
        return False
    _kind, suffixes, expected_platform = meta
    if expected_platform != platform_id:
        return False
    name = str(asset.get("name") or "")
    url = str(asset.get("url") or "")
    if not name.lower().endswith(suffixes):
        return False
    haystack = (name + " " + url).lower()
    for token in _FORBIDDEN_TOKENS[platform_id]:
        if token in haystack:
            return False
    if platform_id == "macos":
        opposite = "x64" if arch == "arm64" else ("arm64" if arch == "x64" else "")
        if opposite and opposite in name.lower():
            return False
    return True


def _select_update_asset(assets: dict, platform_id: str, arch: str):
    """返回 (asset_key, kind, mode)；没有本平台可用资产时返回 None。"""
    for key, mode in _platform_asset_keys(platform_id, arch):
        asset = assets.get(key)
        if not isinstance(asset, dict) or not _asset_valid(asset):
            continue
        if not _asset_matches(key, asset, platform_id, arch):
            continue
        return key, _ASSET_KINDS[key][0], mode
    return None


def _manual_hint(platform_id: str) -> str:
    if platform_id == "macos":
        return ("macOS: download the DMG, open it and drag Seclus Data.app into Applications "
                "to replace the current version. This app does not replace itself on macOS. / "
                "macOS 请下载 DMG，打开后把 Seclus Data.app 拖入「应用程序」覆盖安装；"
                "本程序不会自动替换 macOS 应用。")
    if platform_id == "windows":
        return ("Only the Windows installer is available: download and run it manually "
                "(the app never runs an installer silently). / "
                "当前清单只有 Windows 安装包，请下载后手动安装（程序不会静默执行安装器）。")
    return ("Please download the installer manually for this platform. / "
            "当前平台请手动下载安装包。")


def _ssl_context() -> ssl.SSLContext:
    return ssl.create_default_context()


def _http_get_json(url: str, timeout: float) -> dict:
    req = urllib.request.Request(url, headers={
        "Accept": "application/json",
        "User-Agent": _USER_AGENT,
    })
    kwargs: dict = {"timeout": timeout}
    if url.lower().startswith("https://"):
        kwargs["context"] = _ssl_context()
    with urllib.request.urlopen(req, **kwargs) as resp:
        raw = resp.read(2 * 1024 * 1024)
    data = json.loads(raw.decode("utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest 不是对象")
    return data


class UpdateManager:
    def __init__(self, data_dir: Path | str, current_version: str,
                 manifest_url: str | None = None, timeout: float | None = None,
                 platform_id: str | None = None, arch: str | None = None,
                 frozen: bool | None = None) -> None:
        self._data_dir = Path(data_dir)
        self._current_version = str(current_version or "")
        env_url = str(os.environ.get("V3_UPDATE_URL") or "").strip()
        self._manifest_url = (manifest_url or env_url or DEFAULT_MANIFEST_URL).strip()
        env_timeout = str(os.environ.get("V3_UPDATE_TIMEOUT") or "").strip()
        try:
            self._timeout = float(timeout if timeout is not None else (env_timeout or "8"))
        except ValueError:
            self._timeout = 8.0
        self._platform_override = platform_id
        self._arch_override = arch
        self._frozen_override = frozen
        self._lock = threading.RLock()
        self._state: dict = {
            "phase": "idle",  # idle|checking|available|downloading|ready|installing|error|no_update
            "available": False,
            "version": "",
            "current_version": self._current_version,
            "notes": "",
            "asset": None,
            "progress": 0,
            "downloaded": 0,
            "total": 0,
            "error": "",
            "checked_at": "",
            "platform": "",
            "arch": "",
            "platform_label": "",
            "mode": "none",  # auto | manual | none
            "manual": False,
            "release_url": "",
        }
        self._download_thread: threading.Thread | None = None

    # ── 平台 / 环境 ──
    def _platform(self) -> str:
        return self._platform_override or _platform_id()

    def _arch(self) -> str:
        return self._arch_override or _arch_id()

    def _is_frozen(self) -> bool:
        if self._frozen_override is not None:
            return self._frozen_override
        return bool(getattr(sys, "frozen", False))

    # ── 状态 ──
    def _set(self, **fields) -> None:
        with self._lock:
            self._state.update(fields)

    def status(self) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._state, ensure_ascii=False))

    # ── 检查 ──
    def check(self) -> dict:
        platform_id = self._platform()
        arch = self._arch()
        label = _platform_label(platform_id, arch)
        base = {"platform": platform_id, "arch": arch, "platform_label": label,
                "current_version": self._current_version}
        disabled = str(os.environ.get("V3_UPDATE_DISABLED") or "").strip().lower()
        if disabled in ("1", "true", "yes", "on"):
            self._set(phase="error", available=False, error="更新检查已关闭 / Update checks are disabled.",
                      **base)
            return self.status()
        url = self._manifest_url
        if not url:
            self._set(phase="error", available=False,
                      error="未配置更新源 / No update source configured.", **base)
            return self.status()
        self._set(phase="checking", error="", **base)
        try:
            manifest = _http_get_json(url, self._timeout)
            remote = str(manifest.get("version") or "").strip()
            if not remote:
                raise ValueError("manifest 缺少 version")
            if not re.fullmatch(r"[0-9A-Za-z._-]+", remote):
                raise ValueError(f"manifest version 非法：{remote!r}")
            assets = manifest.get("assets") or {}
            if not isinstance(assets, dict):
                raise ValueError("manifest assets 格式错误")
            release_url = str(manifest.get("release_url") or "")
            notes = str(manifest.get("notes") or "")
            if not _is_newer(remote, self._current_version):
                self._set(phase="no_update", available=False, version=remote,
                          notes=notes, asset=None,
                          progress=0, downloaded=0, total=0, error="",
                          release_url=release_url, mode="none", manual=False,
                          checked_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **base)
                return self.status()

            if platform_id == "other":
                raise ValueError(
                    f"当前平台（{sys.platform}）不在自动更新支持范围，请到下载页手动下载。 / "
                    f"Platform {sys.platform} is not supported for in-app updates; please download manually.")

            selected = _select_update_asset(assets, platform_id, arch)
            if selected is None:
                # 关键：绝不回退到其它平台的资产（Windows 不拿 dmg，macOS 不拿 exe/zip）。
                raise ValueError(
                    f"更新清单暂未提供适用于 {label} 的安装包，请稍后重试或到下载页手动下载。 / "
                    f"The update manifest has no package for {label}; try again later or download manually.")

            asset_key, kind, mode = selected
            raw = assets[asset_key]
            asset_state = {
                "name": str(raw.get("name")),
                "size": int(raw.get("size") or 0),
                "sha256": str(raw.get("sha256") or "").upper(),
                "url": _resolve_asset_url(url, str(raw.get("url") or "")),
                "kind": kind,               # portable | installer | dmg
                "asset_key": asset_key,
                "manual": mode == "manual",
            }
            self._set(
                phase="available", available=True, version=remote, notes=notes,
                asset=asset_state,
                progress=0, total=int(raw.get("size") or 0),
                error=(_manual_hint(platform_id) if mode == "manual" else ""),
                release_url=release_url,
                mode=mode, manual=(mode == "manual"),
                checked_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"), **base,
            )
            return self.status()
        except Exception as exc:  # noqa: BLE001
            self._set(phase="error", available=False, asset=None,
                      progress=0, downloaded=0, total=0,
                      error=f"检查更新失败：{exc} / Update check failed: {exc}", **base)
            return self.status()

    # ── 下载 ──
    def start_download(self) -> dict:
        with self._lock:
            if self._state.get("phase") not in ("available", "error", "ready"):
                return self.status()
            asset = self._state.get("asset")
            if not asset or asset.get("kind") != "portable":
                self._set(phase="available",
                          error=("当前平台/该更新包不支持应用内自动下载，请按提示手动下载安装包。 / "
                                 "This package cannot be downloaded in-app; use the manual download link."))
                return self.status()
            if self._download_thread and self._download_thread.is_alive():
                return self.status()
            self._set(phase="downloading", progress=0, downloaded=0,
                      total=int(asset.get("size") or 0), error="")
            self._download_thread = threading.Thread(target=self._download, daemon=True,
                                                     name="v3-update-download")
            self._download_thread.start()
            return self.status()

    def _download_path(self) -> Path:
        version = re.sub(r"[^0-9A-Za-z._-]", "_", str(self._state.get("version") or "update"))
        name = re.sub(r"[^0-9A-Za-z._-]", "_", str((self._state.get("asset") or {}).get("name") or "update.zip"))
        return self._data_dir / "updates" / version / name

    def _download(self) -> None:
        tmp = None
        try:
            asset = dict(self._state.get("asset") or {})
            dest = self._download_path()
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.is_file():
                if dest.stat().st_size == int(asset.get("size") or 0) and \
                        self._sha256(dest) == str(asset.get("sha256") or "").upper():
                    self._set(phase="ready", progress=100,
                              downloaded=dest.stat().st_size, total=dest.stat().st_size)
                    return
            tmp = dest.with_suffix(dest.suffix + ".part")
            req = urllib.request.Request(str(asset.get("url") or ""),
                                         headers={"User-Agent": _USER_AGENT})
            kwargs: dict = {"timeout": 300}
            if str(asset.get("url") or "").lower().startswith("https://"):
                kwargs["context"] = _ssl_context()
            total = 0
            with urllib.request.urlopen(req, **kwargs) as resp, tmp.open("wb") as fh:
                while True:
                    chunk = resp.read(4 * 1024 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
                    total += len(chunk)
                    total_hint = int(asset.get("size") or 0) or total
                    self._set(downloaded=total, total=total_hint,
                              progress=min(99, int(total * 100 / total_hint)) if total_hint else 0)
            if tmp.stat().st_size != int(asset.get("size") or 0):
                raise ValueError(f"更新包大小不符：{tmp.stat().st_size} != {asset.get('size')}")
            digest = self._sha256(tmp)
            if digest != str(asset.get("sha256") or "").upper():
                raise ValueError("更新包 SHA-256 校验失败")
            tmp.replace(dest)
            self._set(phase="ready", progress=100, downloaded=dest.stat().st_size,
                      total=dest.stat().st_size)
        except Exception as exc:  # noqa: BLE001
            try:
                if tmp is not None and Path(tmp).exists():
                    Path(tmp).unlink()
            except Exception:
                pass
            self._set(phase="error",
                      error=f"下载更新包失败：{exc} / Update download failed: {exc}")

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
                h.update(chunk)
        return h.hexdigest().upper()

    # ── 安装（仅 Windows 绿色版 / 自替换） ──
    def install(self) -> dict:
        with self._lock:
            if self._state.get("phase") != "ready":
                self._set(error=("更新包尚未下载完成 / The update package is not downloaded yet."))
                return self.status()
            if self._platform() != "windows":
                self._set(phase="error",
                          error=("当前平台不支持自动替换安装，请手动下载并安装更新包。 / "
                                 "In-place update is not supported on this platform; download and install manually."))
                return self.status()
            asset = dict(self._state.get("asset") or {})
            if asset.get("kind") != "portable":
                self._set(phase="error",
                          error=("当前更新包不支持自动安装，请手动下载安装包。 / "
                                 "This package cannot be installed in-app; download it manually."))
                return self.status()
            if not self._is_frozen():
                self._set(phase="error",
                          error="源码模式不支持自动替换，请使用打包版 / Auto-replace requires a packaged build.")
                return self.status()
            zip_path = self._download_path()
            if not zip_path.is_file():
                self._set(phase="error",
                          error="更新包文件不存在，请重新下载 / Update package missing; download again.")
                return self.status()
            exe = Path(sys.executable).resolve()
            app_dir = exe.parent
            helper = self._data_dir / "updates" / "apply_update.ps1"
            helper.parent.mkdir(parents=True, exist_ok=True)
            helper.write_text(_HELPER, encoding="utf-8-sig")
            log = self._data_dir / "updates" / "update.log"
            flags = 0
            if os.name == "nt":
                # NEW_GROUP | NO_WINDOW（DETACHED_PROCESS 会让 PowerShell helper 异常退出）
                flags = 0x00000200 | 0x08000000
            try:
                subprocess.Popen(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-WindowStyle", "Hidden", "-File", str(helper),
                     str(os.getpid()), str(zip_path), str(app_dir), str(exe), str(log)],
                    close_fds=True, creationflags=flags,
                )
            except Exception as exc:  # noqa: BLE001
                self._set(phase="error",
                          error=f"无法启动更新进程：{exc} / Could not start the update helper: {exc}")
                return self.status()
            self._set(phase="installing", error="")
            return self.status()


# 自替换 helper（Windows PowerShell）。ASCII-only，避免编码问题；日志写 update.log。
_HELPER = r"""
param(
  [int]$TargetPid,
  [string]$ZipPath,
  [string]$AppDir,
  [string]$ExePath,
  [string]$LogPath
)
$ErrorActionPreference = "Stop"
function Log([string]$Text) {
  try { Add-Content -LiteralPath $LogPath -Value ("[{0}] {1}" -f (Get-Date -Format o), $Text) -Encoding UTF8 } catch {}
}
function Start-App {
  try {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ExePath
    $psi.WorkingDirectory = $AppDir
    $psi.UseShellExecute = $false
    [System.Diagnostics.Process]::Start($psi) | Out-Null
    Log "restarted app"
  } catch { Log ("restart failed: " + $_.Exception.Message) }
}
try {
  Log "update start pid=$TargetPid app=$AppDir zip=$ZipPath"
  # 1) wait for the running app to exit, then force-stop if needed
  Start-Sleep -Seconds 1
  for ($i = 0; $i -lt 14; $i++) {
    if (-not (Get-Process -Id $TargetPid -ErrorAction SilentlyContinue)) { break }
    Start-Sleep -Milliseconds 500
  }
  try { Stop-Process -Id $TargetPid -Force -ErrorAction SilentlyContinue } catch {}
  Start-Sleep -Seconds 1
  # 2) stop helper/worker/MCP processes launched from the same app directory
  try {
    $appFull = [IO.Path]::GetFullPath($AppDir).TrimEnd('\') + '\'
    Get-CimInstance Win32_Process -ErrorAction Stop | Where-Object {
      $_.ExecutablePath -and $_.ExecutablePath.StartsWith($appFull, [StringComparison]::OrdinalIgnoreCase)
    } | ForEach-Object {
      Log ("stop leftover pid=" + $_.ProcessId + " " + $_.ExecutablePath)
      try { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } catch {}
    }
  } catch { Log ("leftover scan skipped: " + $_.Exception.Message) }
  Start-Sleep -Seconds 2
  # 3) extract the package into a temp directory
  $tmp = Join-Path ([IO.Path]::GetTempPath()) ("seclus_update_" + [guid]::NewGuid().ToString("N"))
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  Log "extracting -> $tmp"
  Add-Type -AssemblyName System.IO.Compression.FileSystem
  [System.IO.Compression.ZipFile]::ExtractToDirectory($ZipPath, $tmp)
  $src = $tmp
  if (Test-Path (Join-Path $tmp "Seclus_Data\Seclus_Data.exe")) { $src = Join-Path $tmp "Seclus_Data" }
  if (-not (Test-Path (Join-Path $src "Seclus_Data.exe"))) { throw "update package missing Seclus_Data.exe" }
  # 4) copy over the app directory (robocopy merge; fallback Copy-Item); retry on locked files
  $ok = $false
  for ($attempt = 1; $attempt -le 4; $attempt++) {
    try {
      $rc = 1
      if (Get-Command robocopy.exe -ErrorAction SilentlyContinue) {
        & robocopy.exe $src $AppDir /E /IS /IT /NFL /NDL /NJH /NJS /NP /R:2 /W:1 | Out-Null
        $rc = $LASTEXITCODE
      }
      if ((Get-Command robocopy.exe -ErrorAction SilentlyContinue) -and ($rc -ge 0)) {
        if ($rc -le 7) { $ok = $true; break }
        throw "robocopy exit code $rc"
      }
      Copy-Item (Join-Path $src "*") $AppDir -Recurse -Force
      $ok = $true
      break
    } catch {
      Log ("copy attempt $attempt failed: " + $_.Exception.Message)
      Start-Sleep -Seconds 3
    }
  }
  if (-not $ok) { throw "failed to copy update files (files may be locked)" }
  Log "files copied; preparing restart"
  # 5) restart the updated app
  Start-App
  Start-Sleep -Seconds 2
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
  Remove-Item $ZipPath -Force -ErrorAction SilentlyContinue
  Log "done"
} catch {
  Log ("ERROR: " + $_.Exception.Message)
  Start-App
}
"""
