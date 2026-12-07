"""PDF restore without an AGPL PDF library.

Uses only license-clean dependencies:
- pypdfium2 (PDFium; BSD-3-Clause / Apache-2.0) for rendering and text boxes;
- Pillow (MIT-CMU) for drawing;
- reportlab (BSD) for writing image-only PDF pages.

The restore output is rasterized. This removes the fake text from the visible
document and from the PDF text layer, at the cost of losing selectable text.
That trade-off is required because there is no permissive PDF text-layer editor
comparable to the AGPL editor path.
"""
from __future__ import annotations

import io
from pathlib import Path

from .ocr import ocr_image


def _font(size: int):
    from PIL import ImageFont
    for name in ("msyh.ttc", "msyhl.ttc", "simsun.ttc", "simhei.ttf"):
        path = Path(r"C:\Windows\Fonts") / name
        if path.is_file():
            try:
                return ImageFont.truetype(str(path), size)
            except Exception:
                continue
    try:
        return ImageFont.truetype("arial.ttf", size)
    except Exception:
        return ImageFont.load_default()


def _draw_text_fit(draw, box, text, page_h: float, scale: float):
    x0, y0, x1, y1 = box
    w = max(1, int((x1 - x0) * scale))
    h = max(1, int((y1 - y0) * scale))
    size = max(8, min(64, int(h * 0.82)))
    font = _font(size)
    try:
        tw = draw.textlength(text, font=font)
    except Exception:
        tw = len(text) * size * 0.6
    while size > 8 and tw > w:
        size -= 1
        font = _font(size)
        try:
            tw = draw.textlength(text, font=font)
        except Exception:
            break
    draw.text((x0 * scale, (page_h - y1) * scale + (h - size) * 0.5),
              text, fill="black", font=font)


def _text_boxes(page, fake: str) -> list[tuple[float, float, float, float]]:
    """Character boxes for occurrences of fake in the PDF text layer."""
    try:
        tp = page.get_textpage()
        raw = tp.get_text_range()
    except Exception:
        return []
    boxes = []
    start = 0
    while True:
        idx = raw.find(fake, start)
        if idx < 0:
            break
        chars = []
        end = min(idx + len(fake), tp.count_chars())
        for i in range(idx, end):
            try:
                l, b, r, t = tp.get_charbox(i)
            except Exception:
                continue
            chars.append((float(l), float(b), float(r), float(t)))
        if chars:
            boxes.append((min(c[0] for c in chars), min(c[1] for c in chars),
                          max(c[2] for c in chars), max(c[3] for c in chars)))
        start = idx + len(fake)
    return boxes


def restore_pdf_bytes(content: bytes, pairs: list[dict], label) -> tuple[bytes, list[dict], list[str]]:
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas

    doc = pdfium.PdfDocument(content)
    out = io.BytesIO()
    c = None
    replacements: list[dict] = []
    warnings: list[str] = []
    try:
        for page_index in range(len(doc)):
            page = doc[page_index]
            width, height = page.get_size()
            if c is None:
                c = canvas.Canvas(out, pagesize=(float(width), float(height)))
            else:
                c.setPageSize((float(width), float(height)))
            dpi = 150
            scale = dpi / 72.0
            image = page.render(scale=scale).to_pil().convert("RGB")
            draw = ImageDraw.Draw(image)
            page_hits = 0
            ocr_lines = None
            for rep in pairs:
                fake, orig = rep.get("fake"), rep.get("orig")
                if not fake or not orig:
                    continue
                boxes = _text_boxes(page, fake)
                if not boxes:
                    if ocr_lines is None:
                        ocr_lines = ocr_image(image, locale="zh-Hans")
                    for line in ocr_lines:
                        if fake in (line.text or ""):
                            x0, y0, x1, y1 = line.rect
                            boxes.append((x0 / scale, (image.height - y1) / scale,
                                          x1 / scale, (image.height - y0) / scale))
                for box in boxes:
                    x0, y0, x1, y1 = box
                    # page coordinates are bottom-left; raster is top-left.
                    draw.rectangle([x0 * scale, (height - y1) * scale,
                                    x1 * scale, (height - y0) * scale],
                                   fill="white")
                    _draw_text_fit(draw, (x0, y0, x1, y1), orig, height, scale)
                    page_hits += 1
                    replacements.append({"fake": fake, "orig": orig,
                                         "type": rep.get("type", "OTHER"),
                                         "label": label(rep.get("type", "OTHER")),
                                         "count": 1})
            if page_hits:
                warnings.append(f"pdf restore page {page_index + 1}: "
                                f"{page_hits} occurrence(s) rasterized")
            c.drawImage(ImageReader(image), 0, 0, width=float(width),
                        height=float(height))
            c.showPage()
    finally:
        try:
            doc.close()
        except Exception:
            pass
    if c is None:
        raise RuntimeError("empty_pdf")
    c.save()
    data = out.getvalue()
    return data, replacements, warnings
