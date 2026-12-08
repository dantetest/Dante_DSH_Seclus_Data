"""Chinese ID-card / credential template detection.

Generic text rules see ``张三`` but not that it is the value of ``姓名`` on an ID
card. This template maps common credential labels to their value cell/line and
is deliberately limited to document types where OCR/layout is available.

Scope: image/tiff/pdf documents with at least 3 credential labels. It is a
template, not a general Chinese NER model.
"""
from __future__ import annotations

import re

from ..contracts import Document, Entity, Span

_LABELS: tuple[tuple[re.Pattern, str], ...] = (
    (re.compile(r"公民身份号码|身份证号(?:码)?|证件号码"), "ID_NUMBER"),
    (re.compile(r"手机号(?:码)?|联系电话|电话"), "PHONE"),
    (re.compile(r"住址|家庭住址|地址"), "ADDRESS"),
    (re.compile(r"姓名|名字"), "PERSON"),
    (re.compile(r"出生(?:日期|年月)?"), "DATE"),
    (re.compile(r"工作单位|公司名称|公司"), "ORG"),
)
_STRIP = " \t\r\n:：.-_—–"
_LABEL_WORDS = re.compile(r"姓名|公民身份|身份证|证件号|住址|地址|手机|电话|出生|公司|性别|民族")


def _etype(text: str) -> tuple[str, re.Match] | None:
    for regex, etype in _LABELS:
        match = regex.search(text)
        if match:
            return etype, match
    return None


def _looks_value(text: str) -> bool:
    value = text.strip(_STRIP)
    if not (1 <= len(value) <= 80):
        return False
    return True


def _entity(block, etype: str, value: str, start: int) -> Entity:
    return Entity(
        etype=etype, value=value,
        spans=[Span(block_id=block.id, start=start, end=start + len(value),
                    page=block.page, rect=block.rect)],
        tier="high" if etype == "ID_NUMBER" else "general",
        confidence=0.86, origin="rule", status="accepted",
        rule_id="cn.id_template",
    )


def detect_cn_id(doc: Document) -> list[Entity]:
    fmt = (doc.fmt or "").lower()
    if fmt not in ("image", "tiff", "pdf"):
        return []
    # This is a credential-card template, not a general Chinese NER pass.
    # Long PDFs (tax guides, contracts) contain 姓名/地址/公司 words in prose.
    if len(getattr(doc, "pages", []) or []) > 2:
        return []
    blocks = [b for b in doc.blocks() if b.text.strip()]
    labels = sum(1 for b in blocks if _etype(b.text))
    if labels < 3:
        return []

    out: list[Entity] = []
    for idx, block in enumerate(blocks):
        found = _etype(block.text)
        if found is None:
            continue
        etype, match = found
        tail = block.text[match.end():].strip(_STRIP)
        if _looks_value(tail):
            start = block.text.find(tail, match.end())
            if start >= 0:
                out.append(_entity(block, etype, tail, start))
                continue
        # value in the immediately following non-label block
        for nxt in blocks[idx + 1:idx + 4]:
            if nxt.page != block.page:
                continue
            # A short block that is itself a label is not a value; a company
            # value may contain "公司" in its name.
            if _etype(nxt.text) is not None and len(nxt.text.strip()) <= 6:
                continue
            value = nxt.text.strip(_STRIP)
            if _looks_value(value):
                out.append(_entity(nxt, etype, value, 0))
            break
    # de-duplicate exact (etype,value,block,start)
    seen: set[tuple] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, entity.value,
               entity.spans[0].block_id if entity.spans else "")
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique


_PARTY_LABEL = re.compile(r"(?:委托人|委托方|甲方|乙方|代理律师|当事人|法定代表(?:人)?|负责人|联系人|签署人)")
_PARTY_VALUE = re.compile(r"^[\u4e00-\u9fa5]{2,4}(?:[、,，]\s*[\u4e00-\u9fa5]{2,4})*$")


def detect_cn_party(doc: Document) -> list[Entity]:
    """Label/colon + Chinese party names, including value on the next OCR block."""
    fmt = (doc.fmt or "").lower()
    if fmt not in ("image", "tiff", "pdf"):
        return []
    blocks = [b for b in doc.blocks() if b.text.strip()]
    out: list[Entity] = []
    for idx, block in enumerate(blocks):
        text = block.text.strip()
        if not _PARTY_LABEL.search(text) or not any(ch in text for ch in "：:"):
            continue
        tail = re.split(r"[：:]", text, maxsplit=1)[-1].strip(_STRIP)
        if _PARTY_VALUE.match(tail):
            start = block.text.rfind(tail)
            out.append(_entity(block, "PERSON", tail, start))
            continue
        # OCR block order is unreliable; find the nearest value block on the
        # same page by vertical/horizontal proximity.
        best = None
        best_gap = 1e9
        for nxt in blocks:
            if nxt is block or nxt.page != block.page:
                continue
            value = nxt.text.strip(_STRIP)
            if not _PARTY_VALUE.match(value):
                continue
            if block.rect is None or nxt.rect is None:
                continue
            lx0, ly0, lx1, ly1 = (float(v) for v in block.rect)
            nx0, ny0, nx1, ny1 = (float(v) for v in nxt.rect)
            gap = ly0 - ny1
            if not (-10 <= gap <= 45):
                continue
            if nx1 < lx0 - 40 or nx0 > lx1 + 80:
                continue
            if abs(gap) < best_gap:
                best_gap = abs(gap)
                best = nxt
        if best is not None:
            out.append(_entity(best, "PERSON", best.text.strip(_STRIP), 0))
    return out
