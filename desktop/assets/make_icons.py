# -*- coding: utf-8 -*-
"""Generate desktop icon assets from the dark Seclus brand mark.

    python desktop/assets/make_icons.py

Input : desktop/assets/logo-source.png  (1024x1024, transparent, dark card #101012)
        -> rendered from app/web/logo.svg (the dark logo used by the workbench topbar).
        If missing, this script tries to render the SVG with headless Edge/Playwright.
Output: desktop/assets/app.ico   (Windows, multi-size 16..256)
        desktop/assets/app.icns  (macOS, PNG-based icns entries)
        desktop/assets/app.png   (512 preview / docs)
"""
from __future__ import annotations

import struct
import subprocess
import sys
from pathlib import Path

from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
SOURCE = HERE / "logo-source.png"
SVG = ROOT / "app" / "web" / "logo.svg"

ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
ICNS_ENTRIES = {
    "icp4": 16, "icp5": 32, "icp6": 64,
    "ic07": 128, "ic08": 256, "ic09": 512, "ic10": 1024,
    "ic11": 32, "ic12": 64, "ic13": 256, "ic14": 512,
}


def _render_source_with_edge() -> None:
    """Fallback: render the dark SVG at 1024px using headless Edge via Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"missing {SOURCE} and playwright unavailable: {exc}") from exc
    html = Path(sys.argv[0]).resolve().parent / "_icon_render.html"
    svg = SVG.read_text(encoding="utf-8")
    html.write_text(
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        "html,body{margin:0;background:transparent}svg{display:block;width:1024px;height:1024px}"
        f"</style></head><body>{svg}</body></html>", encoding="utf-8")
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=True)
            page = browser.new_page(viewport={"width": 1024, "height": 1024},
                                    device_scale_factor=1)
            page.goto(html.as_uri())
            page.wait_for_timeout(500)
            page.screenshot(path=str(SOURCE), omit_background=True)
            browser.close()
    finally:
        html.unlink(missing_ok=True)
    print(f"[icons] rendered {SOURCE.name} from {SVG.name}")


def _resized(img: Image.Image, size: int) -> Image.Image:
    if img.size == (size, size):
        return img
    return img.resize((size, size), Image.LANCZOS)


def build_ico(img: Image.Image, out: Path) -> None:
    base = _resized(img, 256)
    base.save(out, format="ICO", sizes=[(s, s) for s in ICO_SIZES])


def build_icns(img: Image.Image, out: Path) -> None:
    chunks = []
    for code, size in ICNS_ENTRIES.items():
        payload = _png_bytes(_resized(img, size))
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
        _render_source_with_edge()
    if not SOURCE.is_file():
        raise SystemExit(f"missing icon source: {SOURCE}")

    img = Image.open(SOURCE).convert("RGBA")
    if img.size != (1024, 1024):
        img = img.resize((1024, 1024), Image.LANCZOS)
    # sanity: the icon must be the dark card, not the light one
    r, g, b, a = img.getpixel((512, 512))
    if a < 200 or (r + g + b) > 200:
        raise SystemExit(
            f"icon source does not look like the dark brand card (center rgba={r},{g},{b},{a})")

    ico = HERE / "app.ico"
    icns = HERE / "app.icns"
    png = HERE / "app.png"
    build_ico(img, ico)
    build_icns(img, icns)
    _resized(img, 512).save(png, format="PNG")
    for path in (ico, icns, png):
        print(f"{path.name:10s} {path.stat().st_size:>8d} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
