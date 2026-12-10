"""Seclus Data desktop launcher (V3 engine).

双击后：单实例检查 → 启动本地 V3 服务 → 打开原生窗口 → 退出时回收 worker。

设计要点（与 Sanitized_Data/desktop/main.py 同构，但适配 V3_APP 的目录/端口）：

* 服务端代码一行不改核心逻辑；本文件只做「启动器 + 窗口 + 收尾」；
* 用户数据放用户目录（Windows: %LOCALAPPDATA%\\Seclus_Data\\data；
  macOS: ~/Library/Application Support/Seclus_Data/data），卸载/升级不丢；
* PyInstaller 下服务与 worker 都是打包模块；worker 走同目录 console exe
  ``Seclus_Data_Worker``（由 app/daemon_pool.py 与 app/server.py 探测）；
* 无 pywebview / WebView 不可用时自动退回系统浏览器。

命令行（自动化/排障用）：
    Seclus_Data.exe --serve-only [--port 8771]   只起服务，不开窗口
    Seclus_Data.exe --browser                    起服务并用默认浏览器打开
    Seclus_Data.exe --diagnose                   把启动环境写到 <data>/diagnose.txt
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path

PRODUCT = "Seclus Data"
WINDOW_TITLE = "Seclus Data"
BACKGROUND = "#F4EEE1"
DEFAULT_PORT = 8771
MUTEX_NAME = "Global\\SeclusData_Desktop_v1"

_STOP_REASON = "正常退出"
_mutex_handle = None


# ───────────────────────── 路径 ─────────────────────────

def _frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def _base_dir() -> Path:
    if _frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


BASE = _base_dir()


def _version() -> str:
    for candidate in (BASE / "VERSION", Path(sys.executable).parent / "VERSION"):
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if text:
            return text.splitlines()[0].strip()
    return "0.0.0"


def _default_data_dir() -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return root / "Seclus_Data" / "data"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Seclus_Data" / "data"
    return Path.home() / ".local" / "share" / "seclus-data" / "data"


_ZH_PRIMARY_LANG_IDS = {0x04, 0x7C04}   # zh / zh-Hant


def _system_ui_language() -> str:
    """'en' or 'zh' - UI language follows the OS language.

    English system -> English workbench (/en/app/); Chinese system -> Chinese
    workbench (/). Override for testing/support with V3_UI_LANG=en|zh.
    """
    override = str(os.environ.get("V3_UI_LANG") or "").strip().lower()
    if override:
        return "en" if override.startswith("en") else "zh"

    lang = ""
    if sys.platform == "win32":
        try:
            import ctypes
            langid = int(ctypes.windll.kernel32.GetUserDefaultUILanguage()) & 0x3FF
            if langid == 0x09:          # LANG_ENGLISH
                return "en"
            if langid in _ZH_PRIMARY_LANG_IDS:
                return "zh"
            return "zh"
        except Exception:
            pass
    if sys.platform == "darwin":
        try:
            from Foundation import NSUserDefaults   # pyobjc, bundled with pywebview
            langs = NSUserDefaults.standardUserDefaults().arrayForKey_("AppleLanguages")
            if langs and len(langs):
                lang = str(langs[0])
        except Exception:
            try:
                import subprocess
                out = subprocess.run(["defaults", "read", "-g", "AppleLanguages"],
                                     capture_output=True, text=True, timeout=5).stdout
                for token in out.replace("(", " ").replace(")", " ").replace(",", " ").split():
                    if token.strip('"'):
                        lang = token.strip('"')
                        break
            except Exception:
                pass
    if not lang:
        try:
            import locale
            lang = locale.getdefaultlocale()[0] or ""
        except Exception:
            lang = ""
    if not lang:
        lang = os.environ.get("LANG") or os.environ.get("LC_ALL") or ""
    lang = lang.strip().lower().replace("_", "-")
    if lang.startswith("en"):
        return "en"
    if lang.startswith("zh"):
        return "zh"
    # Only zh/en UI ships today; other system languages keep the Chinese UI.
    return "zh"


def _workbench_url(port: int, ui_lang: str) -> str:
    base = f"http://127.0.0.1:{port}"
    return base + ("/en/app/" if ui_lang == "en" else "/")


def _parse_args(argv: list[str]) -> dict:
    opts = {"serve_only": False, "browser": False, "diagnose": False,
            "version": False, "port": None, "data_dir": None,
            "selftest_webview": False, "selftest_visual": False,
            "url": None, "ui_lang": None}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--serve-only":
            opts["serve_only"] = True
        elif arg == "--browser":
            opts["browser"] = True
        elif arg == "--diagnose":
            opts["diagnose"] = True
        elif arg == "--selftest-webview":
            opts["selftest_webview"] = True
        elif arg == "--selftest-visual":
            opts["selftest_visual"] = True
        elif arg == "--ui-lang" and i + 1 < len(argv):
            i += 1
            opts["ui_lang"] = argv[i]
        elif arg.startswith("--ui-lang="):
            opts["ui_lang"] = arg.split("=", 1)[1]
        elif arg in ("--version", "-V"):
            opts["version"] = True
        elif arg == "--url" and i + 1 < len(argv):
            i += 1
            opts["url"] = argv[i]
        elif arg.startswith("--url="):
            opts["url"] = arg.split("=", 1)[1]
        elif arg in ("--port",) and i + 1 < len(argv):
            i += 1
            opts["port"] = int(argv[i])
        elif arg.startswith("--port="):
            opts["port"] = int(arg.split("=", 1)[1])
        elif arg == "--data-dir" and i + 1 < len(argv):
            i += 1
            opts["data_dir"] = argv[i]
        elif arg.startswith("--data-dir="):
            opts["data_dir"] = arg.split("=", 1)[1]
        i += 1
    return opts


def _log(data_dir: Path, message: str) -> None:
    """窗口模式没有控制台；启动/退出信息落盘。"""
    try:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (logs / "desktop.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except Exception:
        pass


def _msgbox(text: str) -> None:
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, text, WINDOW_TITLE, 0x40)
            return
        if sys.platform == "darwin":
            import subprocess
            subprocess.run(["osascript", "-e",
                            'display dialog "%s" with title "%s" buttons {"OK"}'
                            % (text.replace('"', "'"), WINDOW_TITLE)], check=False)
            return
    except Exception:
        pass
    try:
        print(text)
    except Exception:
        pass


# ───────────────────────── 单实例 ─────────────────────────

def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _single_instance(data_dir: Path) -> bool:
    """True = 我是唯一实例；False = 已有实例在跑。"""
    global _mutex_handle
    if sys.platform == "win32":
        try:
            import ctypes
            _mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
            if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
                return False
            return True
        except Exception:
            return True
    lock = data_dir / "desktop.lock"
    try:
        if lock.exists():
            old = int(lock.read_text(encoding="utf-8").strip() or 0)
            if old and _pid_alive(old):
                return False
        lock.write_text(str(os.getpid()), encoding="utf-8")
        return True
    except Exception:
        return True


def _activate_existing(data_dir: Path) -> None:
    url = _workbench_url(DEFAULT_PORT, _system_ui_language())
    try:
        runtime = json.loads((data_dir / "runtime.json").read_text(encoding="utf-8"))
        url = runtime.get("url") or url
    except Exception:
        pass
    try:
        with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=2) as resp:
            if resp.status == 200:
                webbrowser.open(url)
                return
    except Exception:
        pass
    _msgbox(f"{PRODUCT} 已经在运行，但服务没有响应。请在任务管理器里结束它后重试。")


# ───────────────────────── 服务 ─────────────────────────

def _port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("127.0.0.1", port))
            return True
        except OSError:
            return False


def _pick_port(preferred: int) -> int:
    if preferred and _port_available(preferred):
        return preferred
    for port in range((preferred or DEFAULT_PORT) + 1, (preferred or DEFAULT_PORT) + 40):
        if _port_available(port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _prepare_env(data_dir: Path, port: int) -> None:
    os.environ["V3_APP_HOST"] = "127.0.0.1"
    os.environ["V3_APP_PORT"] = str(port)
    os.environ["V3_DATA_DIR"] = str(data_dir)
    os.environ["V3_DESKTOP"] = "1"
    os.environ.setdefault("V3_WORKER_DAEMON", "1")
    os.environ.setdefault("V3_WORKER_CONCURRENCY", "2")
    os.environ.setdefault("V3_WORKER_TIMEOUT", "600")
    os.environ.setdefault("V3_PAYWALL", "1")
    # Desktop builds ship ONNX visual models (stamp YOLOS + signature RF-DETR)
    # and MediaPipe face detection. Set ZY_V3_VISUAL_MODELS=0 to disable them.
    os.environ.setdefault("ZY_V3_VISUAL_MODELS", "1")
    os.environ.setdefault("ZY_V3_OCR_PROFILE", "v6")
    os.environ.setdefault("ZY_V3_PDF_FAST_VERIFY", "1")
    # Parity with start.bat on the dev machine: long-document limits that would
    # otherwise fall back to engine defaults (visual pages 6, verify-OCR pages 40).
    os.environ.setdefault("ZY_V3_VERIFY_OCR_MAX_PAGES", "12")
    os.environ.setdefault("ZY_V3_VISUAL_MAX_PAGES_LONG", "2")
    os.environ.setdefault("ZY_V3_LEGAL_STRICT", "0")


def _import_server():
    app_dir = BASE / "app"
    if str(app_dir) not in sys.path:
        sys.path.insert(0, str(app_dir))
    engine_dir = BASE / "engine"
    if engine_dir.is_dir() and str(engine_dir) not in sys.path:
        sys.path.insert(0, str(engine_dir))
    import server  # noqa: F401  (V3_APP/app/server.py, bundled module in frozen builds)
    return server


def _start_server(data_dir: Path, port: int):
    server = _import_server()
    srv = server.create_server("127.0.0.1", port)
    thread = threading.Thread(target=srv.serve_forever, name="v3-http", daemon=True)
    thread.start()
    (data_dir / "runtime.json").write_text(
        json.dumps({"url": f"http://127.0.0.1:{port}/", "port": port,
                    "pid": os.getpid(), "version": _version()}, ensure_ascii=False),
        encoding="utf-8")
    return server, srv


def _wait_health(url: str, timeout: float = 90.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


# ───────────────────────── 窗口 ─────────────────────────

class DesktopApi:
    """暴露给页面的原生能力（只在本机窗口模式使用）。"""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    def save_export(self, source_path: str, suggested_name: str = "") -> dict:
        """弹出系统“另存为”对话框，把导出成品复制到用户选择的位置。"""
        try:
            import webview
            root = (self.data_dir / "exports").expanduser().resolve()
            src = Path(str(source_path or "")).expanduser().resolve()
            try:
                src.relative_to(root)
            except ValueError:
                return {"ok": False, "error": "文件不在本机导出目录"}
            if not src.is_file():
                return {"ok": False, "error": "导出文件不存在，请重新导出"}
            if not webview.windows:
                return {"ok": False, "error": "窗口尚未就绪"}
            safe_name = Path(str(suggested_name or src.name)).name or src.name
            dialog_type = getattr(getattr(webview, "FileDialog", None), "SAVE", None)
            if dialog_type is None:
                dialog_type = webview.SAVE_DIALOG
            result = webview.windows[0].create_file_dialog(
                dialog_type, directory=str(src.parent), allow_multiple=False,
                save_filename=safe_name, file_types=(),
            )
            if not result:
                return {"ok": False, "canceled": True}
            dest = Path(result[0] if isinstance(result, (list, tuple)) else result)
            if dest.resolve() != src:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dest)
            return {"ok": True, "path": str(dest)}
        except Exception as exc:  # noqa: BLE001 - 前端只显示简短错误
            return {"ok": False, "error": type(exc).__name__}


def _vlog(data_dir: Path, message: str) -> None:
    """Window/webview diagnostics go to their own log (windowed mode has no stderr)."""
    try:
        logs = data_dir / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (logs / "webview.log").open("a", encoding="utf-8") as fh:
            fh.write(f"[{stamp}] {message}\n")
    except Exception:
        pass


def _run_window(url: str, data_dir: Path) -> str:
    try:
        import webview
    except Exception as exc:  # noqa: BLE001
        _vlog(data_dir, f"pywebview unavailable: {exc!r}; fallback to browser")
        webbrowser.open(url)
        return "browser"

    state = {"loaded": False, "shown": False, "fallback": False}

    def _on_loaded():
        state["loaded"] = True
        _vlog(data_dir, "webview loaded")

    def _on_shown():
        state["shown"] = True
        _vlog(data_dir, "webview shown")

    window = None
    try:
        window = webview.create_window(
            WINDOW_TITLE, url,
            width=1360, height=900, min_size=(1024, 700),
            background_color=BACKGROUND,
            js_api=DesktopApi(data_dir),
        )
        try:
            window.events.loaded += _on_loaded
            window.events.shown += _on_shown
        except Exception as exc:  # noqa: BLE001
            _vlog(data_dir, f"event subscribe failed: {exc!r}")

        load_timeout = float(os.environ.get("V3_WEBVIEW_LOAD_TIMEOUT", "35"))

        def _watchdog() -> None:
            deadline = time.monotonic() + load_timeout
            while time.monotonic() < deadline:
                if state["loaded"]:
                    return
                time.sleep(0.5)
            # WebView2 / pywebview can fail asynchronously and leave a blank
            # window. Do what the browser fallback path does instead of
            # leaving the user with an empty frame.
            _vlog(data_dir, f"webview not loaded in {load_timeout:.0f}s; "
                            f"shown={state['shown']}; fallback to browser")
            state["fallback"] = True
            try:
                window.destroy()
            except Exception:
                pass
            webbrowser.open(url)

        threading.Thread(target=_watchdog, name="v3-webview-watchdog",
                         daemon=True).start()
        _vlog(data_dir, f"webview.start url={url}")
        webview.start()
        _vlog(data_dir, f"webview.start returned loaded={state['loaded']} "
                        f"fallback={state['fallback']}")
        return "browser" if state["fallback"] else "window"
    except Exception as exc:  # noqa: BLE001
        _vlog(data_dir, f"window start failed: {exc!r}\n{traceback.format_exc()}")
        webbrowser.open(url)
        return "browser"


def _selftest_webview(data_dir: Path, url: str = "") -> int:
    """Headless-ish check that the frozen WebView2/Cocoa stack can render a page."""
    _vlog(data_dir, "selftest begin")
    try:
        import webview
    except Exception as exc:  # noqa: BLE001
        _vlog(data_dir, f"selftest: pywebview unavailable: {exc!r}")
        return 2
    html = data_dir / "selftest.html"
    html.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><title>selftest</title></head>"
        "<body style='margin:0;background:#103;color:#0f0;font:28px sans-serif'>"
        "<h1>WEBVIEW RENDER OK</h1></body></html>", encoding="utf-8")
    target = url or html.as_uri()
    state = {"loaded": False, "shown": False, "error": None}

    def _on_loaded():
        state["loaded"] = True
        _vlog(data_dir, "selftest: loaded event")

    def _on_shown():
        state["shown"] = True
        _vlog(data_dir, "selftest: shown event")

    try:
        window = webview.create_window("Seclus selftest", target, width=640, height=420)
        window.events.loaded += _on_loaded
        window.events.shown += _on_shown

        def _closer():
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline and not state["loaded"]:
                time.sleep(0.3)
            _vlog(data_dir, f"selftest close loaded={state['loaded']} shown={state['shown']}")
            try:
                window.destroy()
            except Exception:
                pass

        threading.Thread(target=_closer, daemon=True).start()
        webview.start()
    except Exception:  # noqa: BLE001
        state["error"] = traceback.format_exc()
        _vlog(data_dir, "selftest failed:\n" + state["error"])
    ok = bool(state["loaded"] or state["shown"])
    _vlog(data_dir, f"selftest done ok={ok}")
    try:
        print("SELFTEST", "OK" if ok else "FAIL")
    except Exception:
        pass
    return 0 if ok else 1


# ───────────────────────── 诊断 ─────────────────────────

def _selftest_visual(data_dir: Path) -> int:
    """Verify the bundled visual models (stamp/signature/faces) load and detect."""
    import json as _json
    result = {"ok": False, "backend": "", "stamps": 0, "signatures": 0,
              "mediapipe": False, "error": ""}
    try:
        import numpy as np
        from PIL import Image, ImageDraw
        os.environ.setdefault("ZY_V3_VISUAL_MODELS", "1")
        engine_dir = BASE / "engine"
        if engine_dir.is_dir() and str(engine_dir) not in sys.path:
            sys.path.insert(0, str(engine_dir))
        from zy_v3 import visual_models
        result["backend"] = visual_models.backend()
        visual_models.warmup()
        img = Image.new("RGB", (640, 480), "white")
        draw = ImageDraw.Draw(img)
        draw.rectangle([100, 100, 300, 260], fill=(220, 30, 30))
        draw.line([40, 400, 600, 420], fill=(20, 20, 20), width=6)
        arr = np.asarray(img)
        stamps = visual_models.detect_stamps(arr)
        signatures = visual_models.detect_signatures(arr)
        result["stamps"] = len(stamps)
        result["signatures"] = len(signatures)
        result["stamp_boxes"] = [[round(float(v), 1) for v in b] for b in stamps]
        try:
            from zy_v3 import visual
            visual._faces_mediapipe(arr)          # loads the MediaPipe graph
            result["mediapipe"] = True
        except Exception:
            result["mediapipe"] = False
        # OCR: default profile (v6) plus the bundled v5 server models if present
        try:
            from zy_v3.ocr import ocr_image
            ocr = ocr_image(img, locale="zh-Hans")
            result["ocr_lines"] = len(getattr(ocr, "lines", []) or [])
        except Exception as exc:  # noqa: BLE001
            result["ocr_error"] = f"{type(exc).__name__}: {exc}"
        result["ok"] = bool(result["stamps"] and result["mediapipe"]
                            and result["backend"] == "onnxruntime")
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"{type(exc).__name__}: {exc}"
    out = data_dir / "visual-selftest.json"
    try:
        out.write_text(_json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    try:
        print(_json.dumps(result, ensure_ascii=False))
    except Exception:
        pass
    return 0 if result["ok"] else 1


def _diagnose(data_dir: Path) -> int:
    ui_lang = _system_ui_language()
    lines = [
        f"product     = {PRODUCT}",
        f"version     = {_version()}",
        f"ui_lang     = {ui_lang}",
        f"workbench   = {_workbench_url(DEFAULT_PORT, ui_lang)}",
        f"frozen      = {_frozen()}",
        f"_MEIPASS    = {getattr(sys, '_MEIPASS', '-')}",
        f"executable  = {sys.executable}",
        f"base        = {BASE}",
        f"data_dir    = {data_dir}",
        f"visual_onnx = stamp={BASE / 'zy_v3' / 'models' / 'visual' / 'stamp' / 'model.onnx'} "
        f"sig={(BASE / 'zy_v3' / 'models' / 'visual' / 'signature' / 'model.onnx')}",
        f"ocr_v5      = {(BASE / 'zy_v3' / 'models' / 'ocr' / 'ppocrv5_server').is_dir()}",
        f"web_dir     = {BASE / 'app' / 'web'}  exists={(BASE / 'app' / 'web').is_dir()}",
        f"engine_dir  = {BASE / 'engine'}  exists={(BASE / 'engine').is_dir()}",
        f"ocr_dir     = {BASE / 'zy_v3' / 'models' / 'ocr'}",
        f"python      = {sys.version}",
    ]
    try:
        server = _import_server()
        lines.append(f"server      = {server.__file__}")
        from zy_v3.ocr import available as ocr_available
        lines.append(f"ocr         = {ocr_available()}")
    except Exception:
        lines.append("server import failed:\n" + traceback.format_exc())
    try:
        import webview
        lines.append(f"pywebview   = {getattr(webview, '__version__', '?')}")
    except Exception as exc:
        lines.append(f"pywebview   = MISSING ({exc!r})")
    out = data_dir / "diagnose.txt"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    try:
        print(out)
    except Exception:
        pass
    return 0


# ───────────────────────── 主流程 ─────────────────────────

def main(argv: list[str] | None = None) -> int:
    global _STOP_REASON
    opts = _parse_args(list(argv if argv is not None else sys.argv[1:]))
    if opts["version"]:
        try:
            print(_version())
        except Exception:
            pass
        return 0

    if opts["data_dir"]:
        data_dir = Path(opts["data_dir"]).expanduser().resolve()
    else:
        data_dir = Path(os.environ.get("V3_DATA_DIR") or _default_data_dir()).expanduser()
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        # 受限环境（只读 profile / 沙箱）兜底：退到系统临时目录并记日志
        import tempfile
        fallback = Path(tempfile.gettempdir()) / "Seclus_Data" / "data"
        fallback.mkdir(parents=True, exist_ok=True)
        _log(fallback, f"数据目录不可写 {data_dir!r}（{exc!r}），改用 {fallback}")
        data_dir = fallback

    if opts["diagnose"]:
        return _diagnose(data_dir)

    if opts["selftest_webview"]:
        return _selftest_webview(data_dir, opts["url"] or "")

    if opts["selftest_visual"]:
        return _selftest_visual(data_dir)

    if not _single_instance(data_dir):
        _activate_existing(data_dir)
        return 0

    port = _pick_port(opts["port"] or int(os.environ.get("V3_APP_PORT") or DEFAULT_PORT))
    if opts["ui_lang"]:
        os.environ["V3_UI_LANG"] = str(opts["ui_lang"]).strip().lower()
    ui_lang = _system_ui_language()
    os.environ["V3_UI_LANG"] = ui_lang
    _prepare_env(data_dir, port)
    _log(data_dir, f"启动 {PRODUCT} {_version()} frozen={_frozen()} port={port} "
                   f"ui_lang={ui_lang} data={data_dir}")

    server = None
    srv = None
    try:
        server, srv = _start_server(data_dir, port)
        url = _workbench_url(port, ui_lang)
        if not _wait_health(f"http://127.0.0.1:{port}"):
            raise RuntimeError("本地服务启动超时（/api/health 无响应）")
        _log(data_dir, f"服务就绪 {url}")

        if opts["serve_only"]:
            while True:
                time.sleep(0.5)
        if opts["browser"]:
            webbrowser.open(url)
            while True:
                time.sleep(0.5)

        mode = _run_window(url, data_dir)
        _log(data_dir, f"窗口模式结束 mode={mode}")
        if mode == "browser":
            while True:
                time.sleep(0.5)
        return 0
    except KeyboardInterrupt:
        _STOP_REASON = "Ctrl+C"
        return 0
    except Exception as exc:  # noqa: BLE001
        _log(data_dir, "启动失败\n" + traceback.format_exc())
        try:
            _msgbox(f"启动失败：\n\n{exc}\n\n日志：{data_dir / 'logs' / 'desktop.log'}")
        except Exception:
            pass
        return 1
    finally:
        _log(data_dir, f"退出：{_STOP_REASON}")
        if server is not None:
            pool = getattr(server, "WORKER_POOL", None)
            if pool is not None:
                try:
                    pool.close()
                except Exception:
                    pass
        if srv is not None:
            try:
                srv.shutdown()
                srv.server_close()
            except Exception:
                pass
        if sys.platform != "win32":
            for leftover in (data_dir / "desktop.lock",):
                try:
                    leftover.unlink(missing_ok=True)
                except Exception:
                    pass
        try:
            (data_dir / "runtime.json").unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
