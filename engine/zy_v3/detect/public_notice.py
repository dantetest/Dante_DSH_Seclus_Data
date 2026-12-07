"""Public-notice address extraction (clean-room, no production rules copied)."""
from __future__ import annotations

import re

from ..contracts import Document, Entity, Span

# Parenthesised Chinese addresses are common in public notices, e.g.
# (江岸区泰宁街 2 号), (东湖风景区邮科院路 88 号).
_ADDRESS_RE = re.compile(
    r"[（(]([^（）()]{2,80}?(?:区|县|市)[^（）()]{0,40}?"
    r"(?:号|路|街|街道|大道|巷|里|社区|村|镇|乡|区))[）)]"
)
_STREET_RE = re.compile(
    r"[（(]([^（）()]{2,80}?(?:区|县|市)[^（）()]{0,40}?街道)[^（）()]{0,20}[）)]"
)
_SKIP = ("人民政府", "人民法院", "检察院", "管理委员会", "办公室")


def detect_public_addresses(doc: Document) -> list[Entity]:
    out: list[Entity] = []
    seen: set[str] = set()
    for block in doc.blocks():
        text = block.text or ""
        if len(text) > 400:
            # long paragraphs are allowed; regex is bounded
            pass
        matches = list(_ADDRESS_RE.finditer(text))
        matches += [m for m in _STREET_RE.finditer(text)
                    if not any(m.start() >= a.start() and m.end() <= a.end()
                               for a in matches)]
        block_values = []
        for match in matches:
            value = match.group(1).strip()
            if any(s in value for s in _SKIP):
                continue
            if len(value) < 4 or len(value) > 80:
                continue
            norm = "".join(value.split())
            if norm in seen:
                continue
            block_values.append((norm, value, match))
        norms = {n for n, _, _ in block_values}
        for norm, value, match in block_values:
            if any(other != norm and other.startswith(norm) for other in norms):
                continue  # keep the longer address in the same parenthetical
            seen.add(norm)
            out.append(Entity(
                etype="ADDRESS", value=value, tier="structured",
                confidence=0.72, origin="public_notice", status="accepted",
                spans=[Span(block_id=block.id, start=match.start(1),
                            end=match.end(1), page=block.page, rect=block.rect)],
            ))
    return out
