"""Document routing: choose the production-style detection path.

Routes are hints, not claims. They decide which anchor/visual passes run and
whether review is mandatory.
"""
from __future__ import annotations

from .contracts import Document

ROUTES = ("id_document", "invoice", "legal_contract", "form", "photo",
          "chat_screenshot", "plate", "public_list", "general")


def _text(doc: Document) -> str:
    return "\n".join(b.text for b in doc.blocks())[:20000]


def classify(doc: Document) -> str:
    fmt = (doc.fmt or "").lower()
    text = _text(doc)
    meta = doc.meta or {}
    if meta.get("legal_like"):
        return "legal_contract"
    if meta.get("invoice_like") or ("发票" in text and ("价税合计" in text or "发票号码" in text)):
        return "invoice"
    if meta.get("form_like"):
        return "form"
    if fmt in ("image", "tiff"):
        if len(text.strip()) < 30:
            return "photo"
        if "微信" in text or "聊天" in text or "消息" in text:
            return "chat_screenshot"
        return "photo"
    if any(k in text for k in ("身份证", "居民身份证", "护照", "驾驶证", "行驶证")):
        return "id_document"
    if any(k in text for k in ("车牌号", "号牌号码", "机动车号牌")):
        return "plate"
    if "拟录用人员名单" in text or ("准考证号" in text and "公示" in text):
        return "public_list"
    if any(k in text for k in ("合同", "协议", "甲方", "乙方", "法院")):
        return "legal_contract"
    return "general"


def review_required(route: str) -> bool:
    return route in ("id_document", "invoice", "legal_contract", "form",
                     "photo", "chat_screenshot", "plate")
