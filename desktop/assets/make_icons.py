# -*- coding: utf-8 -*-
"""Generate desktop icon assets from the Seclus brand mark.

    python desktop/assets/make_icons.py

Input : app/web/assets/brand-final/logo-256.png  (single 256x256 source)
Output: desktop/assets/app.ico   (Windows, multi-size 16..256)
        desktop/assets/app.icns  (macOS, PNG-based icns entries)

The 256px source is upscaled with LANCZOS; for store-grade artwork replace the
source with a 1024px export and re-run this script.
"""
from __future__ import annotations

import struct
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOURCE = ROOT / "app" / "web" / "assets" / "brand-final" / "logo-256.png"

ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
ICNS_ENTRIES = {
    "icp4": 16, "icp5": 32, "icp6": 64,
    "ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024,
    "ic11": 32, "ic12": 64, "ic13": 256, "ic14": 512,
}


def _resized(img: Image.Image, size: int) -> Image.Image:
    if img.size == (size, size):
        return img
    return img.resize((size, size), Image.LANCZOS)


def build_ico(img: Image.Image, out: Path) -> None:
    base = _resized(img, 256)
    base.save(out, format="ICO",
              sizes=[(s, s) for s in ICO_SIZES])


def build_icns(img: Image.Image, out: Path) -> None:
    chunks = []
    for code, size in ICNS_ENTRIES.items():
        frame = _resized(img, size)
        payload = _png_bytes(frame)
        chunks.append(code.encode("ascii") + struct.pack(">I", len(payload) + 8) + payload)
    body = b"".join(chunks)
    out.write_bytes(b"icns" + struct.pack(">I", len(body) + 8) + body)


def _png_bytes(img: Image.Image) -> bytes:
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"missing brand source: {SOURCE}")
    img = Image.open(SOURCE).convert("RGBA")
    ico = HERE / "app.ico"
    icns = HERE / "app.icns"
    build_ico(img, ico)
    build_icns(img, icns)
    png = HERE / "app.png"
    _resized(img, 512).save(png, format="PNG")
    for path in (ico, icns, png):
        print(f"{path.name:10s} {path.stat().st_size:>8d} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
