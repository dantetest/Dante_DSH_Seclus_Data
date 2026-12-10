# -*- coding: utf-8 -*-
"""Check that the desktop runtime dependencies are importable.

    python desktop/check_deps.py

Exit code 0 = all present; 1 = missing (names printed as MISSING:...).
"""
from __future__ import annotations

import importlib.util
import sys

MODULES = [
    "PyInstaller", "webview", "rapidocr", "onnxruntime", "cv2", "pikepdf",
    "pypdfium2", "reportlab", "docx", "openpyxl", "pptx", "pypdf", "PIL",
    "tifffile", "yaml", "extract_msg", "cryptography", "numpy", "lxml",
    "mediapipe",
]


def main() -> int:
    missing = [name for name in MODULES if importlib.util.find_spec(name) is None]
    if missing:
        print("MISSING:" + ",".join(missing))
        return 1
    print("OK: all desktop dependencies importable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
