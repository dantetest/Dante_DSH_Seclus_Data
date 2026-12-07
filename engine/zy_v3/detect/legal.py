"""Chinese legal-document domain detection.

Covers what generic PII rules miss in contracts/court notices:
- case numbers (案号)
- court names
- party-name headers (``包罗、殷莹：``)
- parties in ``你诉…一案``
- same-value propagation for detected party names
- independent sensitive-pattern scan for output verification

It is intentionally rule-based and local. Legal documents are marked
``legal_like`` and always require review; strict rejection is opt-in via
``ZY_V3_LEGAL_STRICT=1``.
"""
from __future__ import annotations

import re

from ..contracts import Block, Document, Entity, Span

_MARKERS = re.compile(
    r"人民法院|受理案件通知书|民事|委托代理|律师事务所|仲裁|合同|协议|案号|"
    r"民初|民终|执行|起诉|原告|被告|申请人|被申请人|第三人|上诉人|被上诉人")
_CASE_NO = re.compile(
    r"[（(]\s*\d{4}\s*[）)]\s*[\u4e00-\u9fa5]{1,5}\s*\d{2,6}\s*"
    r"[\u4e00-\u9fa5]{1,6}\s*\d{1,6}\s*号")
_COURT = re.compile(r"[\u4e00-\u9fa5]{2,20}(?:人民法院|法院|仲裁委员会)")
_PARTY_HEADER = re.compile(r"^([\u4e00-\u9fa5、,，]{2,40})[：:]$")
_SUIT = re.compile(r"诉([^，。；]{2,60})一案")
_NAME = re.compile(r"^[\u4e00-\u9fa5]{2,4}$")
_ROLE_LABEL = re.compile(r"^(?:原告|被告|申请人|被申请人|第三人|上诉人|被上诉人)")
_PARTY_SPLIT = re.compile(r"[、,，]|及|和")


def _entity(block: Block, etype: str, value: str, start: int,
            rule: str) -> Entity:
    return Entity(
        etype=etype, value=value,
        spans=[Span(block_id=block.id, start=start, end=start + len(value),
                    page=block.page, rect=block.rect)],
        tier="high" if etype == "ID_NUMBER" else "general",
        confidence=0.84, origin="rule", status="accepted", rule_id=rule,
    )


def _split_parties(text: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in _PARTY_SPLIT.split(text):
        part = part.strip(" 【】[]（）()")
        if not part:
            continue
        if _NAME.match(part):
            out.append(("PERSON", part))
        elif part.endswith(("公司", "银行", "中心", "集团", "事务所", "委员会")):
            out.append(("ORG", part))
    return out


def detect_legal(doc: Document) -> tuple[list[Entity], bool]:
    fmt = (doc.fmt or "").lower()
    if fmt not in ("pdf", "image", "tiff", "docx", "text"):
        return [], False
    blocks = [b for b in doc.blocks() if b.text.strip()]
    text = "\n".join(b.text for b in blocks)
    if not _MARKERS.search(text):
        return [], False

    out: list[Entity] = []
    # case number anywhere
    for block in blocks:
        for match in _CASE_NO.finditer(block.text):
            out.append(_entity(block, "ID_NUMBER", match.group(0),
                               match.start(), "legal.case_no"))
    # court names
    for block in blocks:
        match = _COURT.search(block.text)
        if match:
            out.append(_entity(block, "ORG", match.group(0),
                               match.start(), "legal.court"))
    # party headers: 包罗、殷莹：
    for block in blocks:
        text_block = block.text.strip()
        match = _PARTY_HEADER.match(text_block)
        if not match:
            continue
        for etype, value in _split_parties(match.group(1)):
            start = block.text.find(value)
            if start >= 0:
                out.append(_entity(block, etype, value, start,
                                   "legal.party_header"))
    # parties in 诉…一案
    for block in blocks:
        match = _SUIT.search(block.text)
        if not match:
            continue
        for etype, value in _split_parties(match.group(1)):
            start = block.text.find(value)
            if start >= 0:
                out.append(_entity(block, etype, value, start, "legal.suit"))
    # role-labelled parties
    for block in blocks:
        for role in _ROLE_LABEL.finditer(block.text):
            tail = block.text[role.end():].strip(" ：:")
            if not tail:
                continue
            for etype, value in _split_parties(tail.split("，")[0]):
                start = block.text.find(value)
                if start >= 0:
                    out.append(_entity(block, etype, value, start,
                                       "legal.role"))

    # Same-value propagation: keep one entity value; redaction page_targets
    # already applies the value document-wide, but verification needs the
    # canonical value present.
    seen: set[tuple[str, str]] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, "".join(entity.value.split()))
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique, True


_SENSITIVE_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("CN_ID", re.compile(r"(?<![0-9A-Za-z])\d{17}[\dXx](?![0-9A-Za-z])")),
    ("PHONE", re.compile(r"(?<![\d+])(?:\+86[\s-]?)?1[3-9]\d{9}(?!\d)")),
    ("TEL", re.compile(r"(?<!\d)0\d{2,3}[\s-]?\d{7,8}(?!\d)")),
    ("BANK_CARD", re.compile(r"(?<![+\d-])62\d(?:[ -]?\d){12,16}(?![\d-])")),
    ("EMAIL", re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.I)),
    ("CASE_NO", _CASE_NO),
)


def sensitive_residuals(text: str, target_values: set[str]) -> list[str]:
    """Return sensitive kinds present in output but not in normalized targets."""
    compact = "".join(text.split()).casefold()
    missing: list[str] = []
    for kind, regex in _SENSITIVE_PATTERNS:
        for match in regex.finditer(text):
            value = "".join(match.group(0).split()).casefold()
            if not value:
                continue
            if value in compact and not any(value in t for t in target_values):
                missing.append(kind)
                break
    return missing
