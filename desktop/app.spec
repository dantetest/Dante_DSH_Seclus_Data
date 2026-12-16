# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the Seclus Data desktop app (V3 engine).

    python -m PyInstaller --clean --noconfirm desktop/app.spec

产物：dist/Seclus_Data/（onedir）
    Seclus_Data.exe          GUI 启动器（窗口/浏览器回退）
    Seclus_Data_Worker.exe   console worker（daemon / watchdog / one-shot）

macOS 下 BUNDLE 额外生成 dist/Seclus Data.app（DMG 由 build_mac.sh / CI 打）。
"""
import re
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent        # V3_APP/
APP = ROOT / "app"
ENGINE = ROOT / "engine"
DESKTOP = ROOT / "desktop"
ENTRY_MAIN = DESKTOP / "main.py"
ENTRY_WORKER = DESKTOP / "worker_entry.py"
ENTRY_MCP = APP / "mcp_server.py"
IS_DARWIN = sys.platform == "darwin"

APP_VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip().splitlines()[0]
print(f"[spec] APP_VERSION = {APP_VERSION}")

# ── 前端暂存：排除运行时回滚目录与历史安装包 ───────────────────────────
WEB_SRC = APP / "web"
STAGE_PARENT = ROOT / "build" / "_web_stage"
WEB_STAGE = STAGE_PARENT / "web"


def _is_excluded_dir(parent: Path, name: str) -> bool:
    if name.startswith("_backup_") or name == "__pycache__":
        return True
    # 桌面版不分发旧安装包（web/downloads 只放下载页历史文件）
    if parent == WEB_SRC and name == "downloads":
        return True
    return False


def _stage_web() -> Path:
    if STAGE_PARENT.exists():
        shutil.rmtree(STAGE_PARENT)
    STAGE_PARENT.mkdir(parents=True, exist_ok=True)
    shutil.copytree(WEB_SRC, WEB_STAGE,
                    ignore=lambda d, names: [n for n in names
                                             if _is_excluded_dir(Path(d), n)])
    files = sum(1 for p in WEB_STAGE.rglob("*") if p.is_file())
    print(f"[spec] web staged: {files} files -> {WEB_STAGE}")
    return WEB_STAGE


WEB_DIR = _stage_web()

# ── 导入路径：collect_submodules 在 spec 求值时就执行 ──────────────────
for path in (str(ENGINE), str(APP)):
    if path not in sys.path:
        sys.path.insert(0, path)

datas = [
    (str(WEB_DIR), "app/web"),
    # 规则包（14 个 YAML + 机构词典）
    (str(ENGINE / "zy_v3" / "rules"), "zy_v3/rules"),
    # 繁体 OCR 模型（PP-OCRv3 cht mobile，Apache-2.0）；简体走 rapidocr wheel 内置模型
    (str(ENGINE / "zy_v3" / "models" / "ocr" / "chinese_cht"),
     "zy_v3/models/ocr/chinese_cht"),
    # 视觉模型：ONNX Runtime 版本（YOLOS 印章 + RF-DETR 签名，Apache-2.0）
    # 由 desktop/tools/export_visual_onnx.py 从原始权重 1:1 导出，运行时不依赖 PyTorch。
    (str(ENGINE / "zy_v3" / "models" / "visual" / "stamp" / "model.onnx"),
     "zy_v3/models/visual/stamp"),
    (str(ENGINE / "zy_v3" / "models" / "visual" / "stamp" / "manifest.json"),
     "zy_v3/models/visual/stamp"),
    (str(ENGINE / "zy_v3" / "models" / "visual" / "signature" / "model.onnx"),
     "zy_v3/models/visual/signature"),
    (str(ENGINE / "zy_v3" / "models" / "visual" / "signature" / "manifest.json"),
     "zy_v3/models/visual/signature"),
    # license 公钥（只读；私钥不进包）
    (str(APP / "license_public.pem"), "app"),
    (str(ROOT / "VERSION"), "."),
]
binaries = []
hiddenimports = collect_submodules("zy_v3")
print(f"[spec] zy_v3 submodules: {len(hiddenimports)}")
hiddenimports += ["server", "worker", "worker_daemon", "watchdog_run",
                  "daemon_pool", "win_job", "mcp_server", "updater", "proc_util"]

# 动态导入/二进制扩展：静态分析会漏，显式 collect。
for pkg in ("rapidocr", "onnxruntime", "pikepdf", "mediapipe"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
        print(f"[spec] collect_all({pkg}): {len(d)} datas, {len(b)} binaries")
    except Exception as exc:            # 开发机未装某依赖时不让 spec 崩
        print(f"[spec] skip {pkg}: {exc}")

# OpenCV Haar 级联是数据文件（人脸检测回退路径），hook 不会自动收集
try:
    cv2_datas = collect_data_files("cv2")
    datas += cv2_datas
    print(f"[spec] cv2 data files: {len(cv2_datas)}")
except Exception as exc:
    print(f"[spec] cv2 data collect failed: {exc}")

# 窗口外壳：平台自定义（Windows 用 EdgeChromium/WebView2，macOS 用 Cocoa）
hiddenimports += ["webview"]
if sys.platform == "win32":
    hiddenimports += ["webview.platforms.edgechromium", "clr_loader", "pythonnet", "clr"]
elif IS_DARWIN:
    hiddenimports += ["webview.platforms.cocoa", "objc", "Foundation", "AppKit", "WebKit"]

block_cipher = None

a = Analysis(
    [str(ENTRY_MAIN), str(ENTRY_WORKER), str(ENTRY_MCP)],
    pathex=[str(APP), str(ENGINE), str(DESKTOP)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    # 这些库本产品不分发 / 完全不用：PyTorch 视觉模型运行时（torch/transformers/
    # rfdetr 只用于开发期导出/对照；发行版走 ONNX Runtime）、PyMuPDF（V3 已去
    # AGPL 依赖）、RapidOCR 的可选重型依赖等。不排除时包体会 +1 GB。
    excludes=[
        "tkinter", "matplotlib", "pytest", "IPython", "notebook",
        "torch", "torchvision", "torchaudio", "torch.utils",
        "transformers", "rfdetr", "timm", "supervision", "pycocotools", "av",
        "jax", "jaxlib", "llvmlite", "numba",
        "scipy", "sklearn", "pandas", "sympy",
        "tensorflow", "paddle", "paddleocr", "datasets",
        "triton", "cupy", "cuda", "onnx", "onnxruntime.tools",
        "fitz", "pymupdf",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)


def _entry(name: str):
    """按源文件名取 Analysis 入口（a.scripts 为 (dest, src, typecode)）。"""
    for script in a.scripts:
        if Path(str(script[1])).name == name:
            return script
    raise SystemExit(f"missing entry script: {name}")


ICON = DESKTOP / "assets" / ("app.icns" if IS_DARWIN else "app.ico")

exe = EXE(
    pyz, [_entry("main.py")], [],
    exclude_binaries=True,
    name="Seclus_Data",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon=str(ICON),
)

worker_exe = EXE(
    pyz, [_entry("worker_entry.py")], [],
    exclude_binaries=True,
    name="Seclus_Data_Worker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon=str(ICON),
)

# MCP stdio 入口：给 Claude Desktop / Cursor / DSH 直接 spawn（console，stdout 只走 JSON-RPC）
mcp_exe = EXE(
    pyz, [_entry("mcp_server.py")], [],
    exclude_binaries=True,
    name="Seclus_Data_MCP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    icon=str(ICON),
)

coll = COLLECT(
    exe, worker_exe, mcp_exe, a.binaries, a.zipfiles, a.datas,
    strip=False, upx=False, upx_exclude=[],
    name="Seclus_Data",
)

if IS_DARWIN:
    app = BUNDLE(
        coll,
        name="Seclus Data.app",
        icon=str(ICON),
        bundle_identifier="com.blctek.seclusdata",
        info_plist={
            "CFBundleName": "Seclus Data",
            "CFBundleDisplayName": "Seclus Data",
            "CFBundleShortVersionString": APP_VERSION,
            "CFBundleVersion": APP_VERSION,
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "11.0",
            "NSRequiresAquaSystemAppearance": False,
        },
    )
