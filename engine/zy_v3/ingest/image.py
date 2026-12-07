"""图片输入（PNG/JPG/BMP/WEBP）：OCR → Block。

坐标约定（契约 §1）：图片使用像素坐标，原点左上。
`Page.width/height` 为图片像素尺寸；`image_area_ratio=1.0`。
"""
from __future__ import annotations

import os

from zy_v3.contracts import Block, Document, Page
from zy_v3.errors import CorruptDocument

__all__ = ["parse"]


def parse(path: str, locale: str = "en-US") -> Document:
    source = os.fspath(path)
    try:
        from PIL import Image, ImageOps
        with Image.open(source) as img:
            img = ImageOps.exif_transpose(img)
            width, height = img.size
            pil = img.convert("RGB")
    except Exception as exc:
        raise CorruptDocument(
            "image could not be opened",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc

    blocks: list[Block] = []
    ocr_used = False
    try:
        from zy_v3 import ocr
        if ocr.available(locale):
            lines = ocr.ocr_image(pil, locale=locale)
            ocr_used = bool(lines)
            for idx, line in enumerate(lines):
                blocks.append(
                    Block(
                        id=f"i0:o{idx}",
                        text=line.text,
                        page=0,
                        kind="image_text",
                        rect=tuple(float(v) for v in line.rect),
                        meta={"ocr": True, "score": line.score, "line": idx},
                    )
                )
    except Exception:
        # OCR 失败不阻断解析：coverage 会因无文本而拒绝
        blocks = []
        ocr_used = False

    page = Page(
        index=0,
        width=float(width),
        height=float(height),
        blocks=blocks,
        has_text=any(b.text.strip() for b in blocks),
        image_area_ratio=1.0,
    )
    meta = {
        "parser": "pillow+rapidocr",
        "ocr_used": ocr_used,
        "ocr_pages": [0] if ocr_used else [],
        "review_required": True,
        "image_size": [width, height],
        "handle": None,
    }
    return Document(source=source, fmt="image", pages=[page], meta=meta, handle=None)
