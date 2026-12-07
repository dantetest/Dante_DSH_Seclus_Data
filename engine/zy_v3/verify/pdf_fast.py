"""Low-DPI pixel verification for rasterized PDFs (human black mode)."""
from __future__ import annotations

import os
from pathlib import Path


def enabled() -> bool:
    return (os.environ.get("ZY_V3_PDF_FAST_VERIFY", "0").strip().lower()
            not in ("", "0", "false", "no", "off"))


def black_rects_ok(doc, output: str, entities, value_map,
                   dpi: int = 96, min_black: float | None = None) -> tuple[bool, dict]:
    if min_black is None:
        min_black = float(os.environ.get("ZY_V3_PDF_FAST_BLACK_MIN", "0.93"))
    """Return (verified, details). Only black decisions are considered safe."""
    try:
        import numpy as np
        import pypdfium2 as pdfium
    except Exception as exc:  # noqa: BLE001
        return False, {"error": f"{type(exc).__name__}: {exc}"}
    targets = []
    for entity in entities or []:
        if getattr(entity, "status", "accepted") == "rejected":
            continue
        value = getattr(entity, "value", "") or ""
        dec = (value_map or {}).get(value)
        strategy = getattr(dec, "strategy", "black") if dec is not None else "black"
        if strategy != "black":
            return False, {"unverifiable_strategy": strategy, "value": value}
        for span in getattr(entity, "spans", []) or []:
            if span.rect and span.page is not None:
                targets.append((int(span.page), tuple(float(v) for v in span.rect)))
    if not targets:
        return False, {"reason": "no_rect_targets"}
    try:
        pdf = pdfium.PdfDocument(str(output))
    except Exception as exc:  # noqa: BLE001
        return False, {"error": f"{type(exc).__name__}: {exc}"}
    checked = 0
    try:
        for page_no, rect in targets:
            if page_no < 0 or page_no >= len(pdf):
                return False, {"reason": "page_out_of_range"}
            page = pdf[page_no]
            try:
                w, h = page.get_size()
                x0, y0, x1, y1 = rect
                # PDF bottom-left -> rendered top-left pixels.
                scale = dpi / 72.0
                left = max(0, int(x0 * scale))
                right = min(int(w * scale), int(x1 * scale))
                top = max(0, int((h - y1) * scale))
                bottom = min(int(h * scale), int((h - y0) * scale))
                if right <= left or bottom <= top:
                    return False, {"reason": "empty_rect"}
                bitmap = page.render(scale=scale)
                arr = np.asarray(bitmap.to_pil().convert("RGB"))
                crop = arr[top:bottom, left:right]
                if crop.size == 0:
                    return False, {"reason": "empty_crop"}
                black = float((crop.max(axis=2) <= 45).mean())
                if black < min_black:
                    return False, {"reason": "not_black", "page": page_no,
                                   "ratio": round(black, 4)}
                checked += 1
            finally:
                page.close()
    finally:
        pdf.close()
    return True, {"checked": checked, "dpi": dpi, "min_black": min_black}
