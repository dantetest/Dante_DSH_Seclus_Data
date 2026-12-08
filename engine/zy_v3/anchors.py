"""Label-anchor extraction for document types.

The boundary rule is deliberately conservative: a value stops at the next
*label plus separator* (``手机：``), not at a label-shaped word inside a value
(``手机大卖场``). This prevents both over-capture and accidental truncation.
"""
from __future__ import annotations

import re

from .contracts import Block, Document, Entity, Span

# Longer labels first: 手机号码 must win over 手机, 工作单位 over 单位.
_LABELS: dict[str, str] = {
    "姓名": "PERSON",
    "名字": "PERSON",
    "联系人": "PERSON",
    "Name": "PERSON",
    "Email": "EMAIL",
    "Phone": "PHONE",
    "Address": "ADDRESS",
    "Company": "ORG",
    "开票人": "PERSON",
    "名称": "ORG",
    "单位名称": "ORG",
    "公司名称": "ORG",
    "工作单位": "ORG",
    "所在单位": "ORG",
    "就职单位": "ORG",
    "购买方名称": "ORG",
    "销售方名称": "ORG",
    "地址": "ADDRESS",
    "住址": "ADDRESS",
    "住所": "ADDRESS",
    "联系地址": "ADDRESS",
    "电话": "PHONE",
    "手机号": "PHONE",
    "手机号码": "PHONE",
    "手机": "PHONE",
    "联系电话": "PHONE",
    "联系方式": "PHONE",
    "身份证号": "CN_ID",
    "身份证号码": "CN_ID",
    "身份证": "CN_ID",
    "身分證字號": "TW_ID",
    "身分證號碼": "TW_ID",
    "手機": "PHONE",
    "公司": "ORG",
    "证件号码": "ID_NUMBER",
    "单位": "ORG",
    "统一社会信用代码": "USCC",
    "纳税人识别号": "USCC",
    "银行账号": "CN_BANK_CARD",
    "开户行": "ORG",
    "开户银行": "ORG",
    "车牌号": "PLATE",
    "号牌号码": "PLATE",
    "发票号码": "INVOICE_NO",
    "发票代码": "INVOICE_CODE",
    "开票日期": "DATE",
    "价税合计": "AMOUNT",
    "金额": "AMOUNT",
}
_LABEL_ORDER = sorted(_LABELS, key=len, reverse=True)
_SEPARATORS = ":：\t "
_BAD_VALUES = {
    "", "/", "-", "—", "（", "(", "）", ")", ":", "：",
    "购", "销", "名称", "地址", "电话",
}
_TABLE_NOISE = (
    "规格型号", "项目名称", "数量", "单价", "税率", "税额",
    "合计", "备注", "大写", "小写", "银行卡", "手机号码",
)


def _blocks(doc: Document):
    return [b for b in doc.blocks() if (b.text or "").strip()]


def _label_pattern(label: str) -> re.Pattern:
    # A label is only an anchor at a boundary and followed by a separator.
    return re.compile(
        r"(?:^|[\s:：;；,，。.、/（()）\[\]【】])"
        + re.escape(label)
        + r"\s*[:：]"
    )


def _is_header_like(value: str) -> bool:
    v = "".join(str(value or "").split())
    if not v:
        return True
    if v in _TABLE_NOISE:
        return True
    try:
        from .detect.table import _etype_for_header_exact
        return _etype_for_header_exact(v) is not None
    except Exception:
        return False


def _valid_value(value: str) -> bool:
    v = (value or "").strip(" \t\r\n:：;；，,/—-_")
    if not v or v in _BAD_VALUES or len(v) < 2:
        return False
    if v in _LABELS or _is_header_like(v):
        return False
    if sum(1 for lbl in _LABELS if lbl in v) >= 3:
        return False
    if not any(ch.isalnum() or "\u4e00" <= ch <= "\u9fff" for ch in v):
        return False
    compact = "".join(v.split())
    if any(noise in compact for noise in _TABLE_NOISE):
        return False
    if v.endswith(("：", ":", "。", "！", "？", "；", "，")) or v.count("。") >= 2:
        return False
    return True


def _find_label(text: str, label: str) -> re.Match | None:
    return _label_pattern(label).search(text)


def _next_label_cut(rest: str, current: str) -> int:
    cut = len(rest)
    for other in _LABEL_ORDER:
        if other == current:
            continue
        m = re.search(
            r"(?:^|[\s:：;；,，。.、/（()）\[\]【】])"
            + re.escape(other)
            + r"\s*[:：]",
            rest,
        )
        if m and 0 < m.start() < cut:
            cut = m.start()
    return cut


def _extract(text: str, label: str) -> tuple[str, int] | None:
    m = _find_label(text, label)
    if m is None:
        return None
    rest = text[m.end():]
    leading = len(rest) - len(rest.lstrip(_SEPARATORS))
    rest = rest.lstrip(_SEPARATORS)
    if not rest:
        return None
    cut = _next_label_cut(rest, label)
    value = rest[:cut].strip(" \t\r\n:：;；，,/—-_")
    if not value:
        return None
    start = m.end() + leading + (len(rest[:cut]) - len(rest[:cut].lstrip()))
    return value, start


def _next_block_value(block: Block, next_block: Block) -> bool:
    nxt = (next_block.text or "").strip()
    if not nxt or len(nxt) > 80:
        return False
    # Do not treat a header column as the label's value.
    if _is_header_like(nxt) or any(lbl in nxt for lbl in _LABELS):
        return False
    return bool(_valid_value(nxt))


def detect_anchors(doc: Document) -> list[Entity]:
    blocks = _blocks(doc)
    out: list[Entity] = []
    seen: set[str] = set()
    for i, block in enumerate(blocks):
        text = block.text or ""
        if len(text) > 160 or text.count("。") >= 2:
            continue
        for label in _LABEL_ORDER:
            etype = _LABELS[label]
            if label not in text:
                continue
            got = _extract(text, label)
            target_block = block
            start = 0
            if got is not None:
                value, start = got
            elif i + 1 < len(blocks) and len(text) <= 40:
                nxt = blocks[i + 1]
                if not _next_block_value(block, nxt):
                    continue
                value = (nxt.text or "").strip()
                target_block = nxt
                start = 0
            else:
                continue
            value = value.strip()
            if not _valid_value(value):
                continue
            key = "".join(value.split()).casefold()
            if key in seen:
                continue
            seen.add(key)
            rect = target_block.rect
            out.append(Entity(
                etype=etype, value=value, tier="general", confidence=0.72,
                origin="anchor",
                spans=[Span(block_id=target_block.id, start=start,
                            end=start + len(value), page=target_block.page,
                            rect=rect)],
            ))
    return out
