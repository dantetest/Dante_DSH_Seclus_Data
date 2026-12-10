# -*- coding: utf-8 -*-
"""Print the CGWindow number of the Seclus Data app window (macOS CI helper).

Used by .github/workflows/build-macos.yml:
    WIN_ID=$(python desktop/macos_window_id.py) && screencapture -x -l "$WIN_ID" shot.png

Why: the CI desktop may show system permission dialogs in front of the app
(macOS 15 local-network prompt). Capturing by window id grabs the app window
itself instead of whatever is frontmost.
"""
from __future__ import annotations

import sys

APP_NAMES = {"Seclus Data", "Seclus_Data", "Seclus Data.app"}


def main() -> int:
    try:
        import Quartz  # pyobjc, installed as a pywebview dependency on macOS
    except Exception as exc:  # noqa: BLE001
        print(f"quartz unavailable: {exc}", file=sys.stderr)
        return 1

    windows = Quartz.CGWindowListCopyWindowInfo(
        Quartz.kCGWindowListOptionAll, Quartz.kCGNullWindowID) or []
    candidates = []
    for win in windows:
        if win.get("kCGWindowOwnerName") not in APP_NAMES:
            continue
        if int(win.get("kCGWindowLayer") or 0) != 0:
            continue
        bounds = win.get("kCGWindowBounds") or {}
        width = float(bounds.get("Width") or 0)
        height = float(bounds.get("Height") or 0)
        if width < 300 or height < 200:
            continue
        candidates.append((width * height, int(win.get("kCGWindowNumber"))))
    if not candidates:
        print("no Seclus Data window found", file=sys.stderr)
        return 1
    candidates.sort(reverse=True)
    print(candidates[0][1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
