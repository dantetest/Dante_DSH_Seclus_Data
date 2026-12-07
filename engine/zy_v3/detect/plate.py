"""Chinese licence-plate OCR anchor (clean-room)."""
from __future__ import annotations

import re

from ..contracts import Document, Entity, Span

_PLATE_RE = re.compile(
    r"[京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼]"
    r"[A-Z][·•.\-]?[A-Z0-9]{4,6}"
)


def detect_plates(doc: Document) -> list[Entity]:
    out: list[Entity] = []
    seen: set[str] = set()
    for block in doc.blocks():
        text = block.text or ""
        if not text:
            continue
        for m in _PLATE_RE.finditer(text.upper()):
            value = m.group(0)
            norm = "".join(value.split())
            if norm in seen:
                continue
            seen.add(norm)
            out.append(Entity(
                etype="PLATE", value=value, tier="structured", confidence=0.8,
                origin="ocr_plate", status="accepted",
                spans=[Span(block_id=block.id, start=m.start(), end=m.end(),
                            page=block.page, rect=block.rect)],
            ))
    return out
