"""覆盖度：判断"能否证明干净"。

规则（与 docs/SECURITY.md §3 一致）：
- 无文本层且 OCR 未产出字符 → 无法证明 → coverage_insufficient；
- 有文本层、字符数 >= 40、实体数 = 0 → 不能证明干净 → no_entities_but_text；
- 短文本（<40 字）且实体数 = 0 → 允许，但记 warning（签名/空表等）。
- OCR 文档：`ocr_used=True` 只表示"做了 OCR"，不表示"干净"；仍需 residual/visual 复检。
"""
from __future__ import annotations

from ..contracts import Document, Entity

MIN_CHARS = 40
MIN_OCR_CHARS = 10


def assess(doc: Document, entities: list[Entity]) -> tuple[list[str], dict]:
    pages = doc.pages or []
    has_text = any(p.has_text for p in pages) or doc.char_count() > 0
    char_count = doc.char_count()
    image_ratio = max([float(p.image_area_ratio or 0.0) for p in pages] or [0.0])
    ocr_used = bool(doc.meta.get("ocr_used"))
    ocr_chars = char_count if ocr_used else 0
    coverage = {
        "has_text": has_text,
        "char_count": char_count,
        "image_area_ratio": round(image_ratio, 4),
        "entity_count": len(entities),
        "ocr_used": ocr_used,
        "ocr_chars": ocr_chars,
        "pages": len(pages),
    }
    reasons: list[str] = []
    # 无任何可检测文本（扫描页 OCR 失败 / 字体无 ToUnicode）：一律拒绝。
    if pages and not has_text:
        reasons.append("coverage_insufficient")
    elif ocr_used and ocr_chars < MIN_OCR_CHARS:
        reasons.append("coverage_insufficient")
    if has_text and not entities and (ocr_used or char_count >= MIN_CHARS):
        reasons.append("no_entities_but_text")
    if doc.meta.get("ocr_failed_frames"):
        reasons.append("coverage_insufficient")
    return reasons, coverage
