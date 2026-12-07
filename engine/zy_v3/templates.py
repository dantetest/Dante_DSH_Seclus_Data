"""Contract template field schema: name / location / filled / value.

Blank template fields are recorded but never redacted. Only filled values become
entities. This keeps blank contracts usable without inventing PII.
"""
from __future__ import annotations

import re

from .contracts import Document, Entity, Span

FIELDS = {
    "甲方名称": ("ORG", ("甲方名称", "用人单位名称", "用人单位)名称", "名称")),
    "乙方姓名": ("PERSON", ("乙方姓名", "劳动者姓名")),
    "法定代表人": ("PERSON", ("法定代表人", "负责人")),
    "注册地址": ("ADDRESS", ("注册地址", "住所", "地址")),
    "联系电话": ("PHONE", ("联系电话", "电话")),
    "身份证号": ("CN_ID", ("身份证号", "身份证号码")),
    "岗位": ("ORG", ("岗位", "工种")),
    "工资": ("AMOUNT", ("工资标准", "月工资", "日工资")),
    "合同期限": ("DATE", ("合同期限",)),
}
_PUNCT = "：: \t_＿—-"


def _clean_value(text: str, label: str) -> str:
    idx = text.find(label)
    if idx < 0:
        return ""
    rest = text[idx + len(label):].lstrip(_PUNCT)
    rest = rest.split("；")[0].split(";")[0].split("。")[0]
    rest = rest.strip(_PUNCT).strip()
    if rest.startswith(("(", "（")):
        return ""
    return rest


def detect_template_fields(doc: Document) -> list[dict]:
    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for block in doc.blocks():
        text = (block.text or "").strip()
        if not text or len(text) > 80:
            continue
        if any(w in text for w in ("填写", "应当", "必须", "按照", "建议", "要填")):
            continue
        for field, (etype, labels) in FIELDS.items():
            for label in labels:
                if label not in text:
                    continue
                value = _clean_value(text, label)
                # instruction paragraphs are not filled values
                if any(w in value for w in ("填写", "应当", "必须", "按照", "建议")):
                    value = ""
                if len(value) > 30:
                    value = ""
                if value and not any(ch.isdigit() for ch in value):
                    if any(w in value for w in ("元", "签字", "盖章", "工资", "岗位",
                                                 "义务", "或", "和", "、")):
                        value = ""
                filled = bool(value and re.search(r"[0-9A-Za-z\u4e00-\u9fff]", value))
                key = (field, value.casefold() if filled else "")
                if key in seen:
                    continue
                seen.add(key)
                out.append({"field": field, "etype": etype, "label": label,
                            "value": value if filled else "",
                            "filled": filled, "page": block.page,
                            "block_id": block.id,
                            "rect": list(block.rect) if block.rect else None})
                break
    return out


def fill_entities(fields: list[dict], doc: Document) -> list[Entity]:
    by_id = {b.id: b for b in doc.blocks()}
    out: list[Entity] = []
    for f in fields:
        if not f.get("filled") or not f.get("value"):
            continue
        block = by_id.get(f.get("block_id") or "")
        if block is None:
            continue
        text = block.text or ""
        start = text.find(str(f["value"]))
        if start < 0:
            continue
        out.append(Entity(etype=f.get("etype") or "OTHER", value=str(f["value"]),
                          tier="general", confidence=0.8, origin="template",
                          spans=[Span(block_id=block.id, start=start,
                                      end=start + len(str(f["value"])),
                                      page=block.page, rect=block.rect)]))
    return out
