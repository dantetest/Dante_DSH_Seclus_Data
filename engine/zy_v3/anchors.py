"""Label-anchor extraction for document types.

Production style: an OCR/label anchor plus the value on the same line or the
next text block. This complements generic rules on IDs, invoices and forms.
"""
from __future__ import annotations

from .contracts import Block, Document, Entity, Span

_LABELS = {
    "姓名": "PERSON", "名字": "PERSON", "联系人": "PERSON", "开票人": "PERSON",
    "名称": "ORG", "单位名称": "ORG", "公司名称": "ORG", "购买方名称": "ORG",
    "销售方名称": "ORG", "地址": "ADDRESS", "住址": "ADDRESS", "住所": "ADDRESS",
    "电话": "PHONE", "手机号": "PHONE", "联系电话": "PHONE", "联系方式": "PHONE",
    "身份证号": "CN_ID", "身份证号码": "CN_ID", "证件号码": "ID_NUMBER",
    "身份证": "CN_ID", "手机": "PHONE", "单位": "ORG",
    "统一社会信用代码": "USCC", "纳税人识别号": "USCC",
    "银行账号": "CN_BANK_CARD", "开户行": "ORG", "开户银行": "ORG",
    "车牌号": "PLATE", "号牌号码": "PLATE",
    "发票号码": "INVOICE_NO", "发票代码": "INVOICE_CODE",
    "开票日期": "DATE", "价税合计": "AMOUNT", "金额": "AMOUNT",
}
_SEPARATORS = ":： \t"


def _blocks(doc: Document):
    return [b for b in doc.blocks() if (b.text or "").strip()]


_BAD_VALUES = {"", "/", "-", "—", "（", "）", "(", ")", ":", "：", "购", "销", "名称", "地址", "电话"}


def _valid_value(value: str) -> bool:
    v = (value or "").strip(" ：:，,;；\t/-")
    if not v or v in _BAD_VALUES or len(v) < 2:
        return False
    label_hits = sum(1 for lbl in _LABELS if lbl in v)
    if label_hits >= 2:
        return False
    if v in _LABELS:
        return False
    if not any(ch.isalnum() or "\u4e00" <= ch <= "\u9fff" for ch in v):
        return False
    compact = "".join(v.split())
    if any(noise in compact for noise in _TABLE_NOISE):
        return False
    if v.endswith(("：", ":")) or v.count("。") >= 2:
        return False
    return True


_TABLE_NOISE = ("规格型号", "项目名称", "单位", "数量", "单价", "税率", "税额", "合计", "备注", "大写", "小写")


def _extract(text: str, label: str) -> str:
    idx = -1
    start = 0
    while True:
        pos = text.find(label, start)
        if pos < 0:
            break
        prev = text[pos - 1] if pos > 0 else ""
        if prev in " ：:（(\t" or label in ("购买方名称", "销售方名称", "单位名称", "公司名称", "统一社会信用代码", "纳税人识别号"):
            idx = pos
            break
        start = pos + len(label)
    if idx < 0:
        return ""
    rest = text[idx + len(label):].lstrip(_SEPARATORS)
    if not rest:
        return ""
    # Stop at the next known label on the same block.
    cut = len(rest)
    for other in _LABELS:
        pos = rest.find(other)
        if 0 < pos < cut:
            cut = pos
    return rest[:cut].strip(" ：:，,;；\t")


def detect_anchors(doc: Document) -> list[Entity]:
    blocks = _blocks(doc)
    out: list[Entity] = []
    seen: set[str] = set()
    for i, block in enumerate(blocks):
        text = block.text or ""
        if len(text) > 120 or text.count("。") >= 2:
            continue
        for label, etype in _LABELS.items():
            if label not in text:
                continue
            value = _extract(text, label)
            if not value and i + 1 < len(blocks) and len(text) <= 40:
                nxt = (blocks[i + 1].text or "").strip()
                if nxt and len(nxt) <= 80 and not any(lbl in nxt for lbl in _LABELS):
                    value = nxt[:80]
            value = value.strip()
            if not _valid_value(value) or len(value) > 160:
                continue
            key = "".join(value.split()).casefold()
            if key in seen:
                continue
            seen.add(key)
            rect = block.rect
            out.append(Entity(etype=etype, value=value, tier="general",
                              confidence=0.72, origin="anchor",
                              spans=[Span(block_id=block.id, start=0,
                                          end=len(value), page=block.page,
                                          rect=rect)]))
    return out
