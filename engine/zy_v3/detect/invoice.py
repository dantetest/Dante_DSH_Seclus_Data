"""Chinese invoice/financial-document detectors.

Covers common invoice fields that generic PII rules miss because the OCR text is
spread across labels and values: buyer/seller company names, invoice number,
date, issuer, amount. Financial documents are review-required and never
auto-delivered.
"""
from __future__ import annotations

import re

from ..contracts import Document, Entity, Span

_COMPANY = re.compile(r"[\u4e00-\u9fa5A-Za-z0-9（）()]{2,50}(?:公司|厂|店|中心|集团|事务所)")
_ADDRESS = re.compile(r"[\u4e00-\u9fa5]{2,20}(?:省|市|区|县|路|街|道|号)")
_AMOUNT = re.compile(r"[¥￥]\s*\d[\d,.]*")
_DATE = re.compile(r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日")
_INVOICE_NO = re.compile(r"\b\d{12,24}\b")
_LABEL = re.compile(r"开票人|收款人|复核人|购买方|销售方|发票号码|开票日期")
_USCC = re.compile(r"(?<![0-9A-Za-z])[0-9A-HJ-NPQRTUWXY]{2}\d{6}[0-9A-HJ-NPQRTUWXY]{10}(?![0-9A-Za-z])")
_UPPER_AMOUNT = re.compile(r"[零壹贰叁肆伍陆柒捌玖拾佰仟万亿圆元角分整]{2,20}")
_ISSUER = re.compile(r"^[\u4e00-\u9fa5]{2,4}$")


def _entity(block, etype: str, value: str, start: int, rule: str) -> Entity:
    return Entity(
        etype=etype, value=value,
        spans=[Span(block_id=block.id, start=start, end=start + len(value),
                    page=block.page, rect=block.rect)],
        tier="high" if etype in ("ID_NUMBER", "AMOUNT") else "general",
        confidence=0.82, origin="rule", status="accepted", rule_id=rule,
    )


def detect_invoice(doc: Document) -> list[Entity]:
    blocks = [b for b in doc.blocks() if b.text.strip()]
    text = "\n".join(b.text for b in blocks)
    if "发票" not in text or not any(k in text for k in
                                    ("购买方", "销售方", "纳税人识别号")):
        return []
    out: list[Entity] = []
    for idx, block in enumerate(blocks):
        value = block.text.strip()
        if _COMPANY.search(value) and "公司" in value and not _LABEL.search(value):
            out.append(_entity(block, "ORG", _COMPANY.search(value).group(0),
                               _COMPANY.search(value).start(), "invoice.company"))
        if _DATE.search(value):
            match = _DATE.search(value)
            out.append(_entity(block, "DATE", match.group(0), match.start(),
                               "invoice.date"))
        if _AMOUNT.search(value):
            for match in _AMOUNT.finditer(value):
                out.append(_entity(block, "AMOUNT", match.group(0),
                                   match.start(), "invoice.amount"))
        if _INVOICE_NO.fullmatch(value) and len(value) >= 12:
            out.append(_entity(block, "ID_NUMBER", value, 0,
                               "invoice.number"))
        for match in _USCC.finditer(value):
            out.append(_entity(block, "USCC", match.group(0), match.start(),
                               "invoice.uscc"))
        for match in _UPPER_AMOUNT.finditer(value):
            out.append(_entity(block, "AMOUNT", match.group(0), match.start(),
                               "invoice.uppercase_amount"))
        # labels followed by a value in the next block (OCR order is unreliable;
        # use same-page nearest-y when possible).
        if _LABEL.search(value):
            tail = re.split(r"[：:]", value, maxsplit=1)[-1].strip()
            if tail and tail != value:
                start = value.find(tail)
                out.append(_entity(block, "PERSON" if "开票人" in value else "ORG",
                                   tail, start, "invoice.label"))
            else:
                # label and value are often separate OCR blocks
                best = None
                best_gap = 1e9
                for nxt in blocks:
                    if nxt is block or nxt.page != block.page:
                        continue
                    if block.rect is None or nxt.rect is None:
                        continue
                    if not (_ISSUER.match(nxt.text.strip()) or _COMPANY.search(nxt.text)):
                        continue
                    lx0, ly0, lx1, ly1 = (float(v) for v in block.rect)
                    nx0, ny0, nx1, ny1 = (float(v) for v in nxt.rect)
                    gap = abs(ly0 - ny1)
                    if gap > 45 or nx1 < lx0 - 40 or nx0 > lx1 + 80:
                        continue
                    if gap < best_gap:
                        best_gap, best = gap, nxt
                if best is not None:
                    etype = "PERSON" if "开票人" in value else "ORG"
                    out.append(_entity(best, etype, best.text.strip(), 0,
                                       "invoice.label"))
    # de-duplicate exact value/etype
    seen: set[tuple[str, str]] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, "".join(entity.value.split()))
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique
