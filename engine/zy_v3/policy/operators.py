"""Decision 算子：把 Entity + profile + mode 变成一个 Decision。

安全规则：
- human 模式永远 black（可读性靠视觉黑块，原文不可恢复）；
- ai 模式才允许 surrogate/mask/truncate；
- high tier 的强标识（证件/账号/SSN）永远 black，不做假名；
- status=pending 的实体不在此处自动处理（pipeline 已过滤）。
"""
from __future__ import annotations

import hashlib

from ..contracts import Decision, Entity

HIGH_TIER = {"high"}
_PERSON_FAKE_EN = ["Alex Morgan", "Jordan Lee", "Taylor Brooks", "Casey Nguyen",
                   "Riley Chen", "Morgan Patel", "Jamie Ortiz", "Avery Kim"]
_PERSON_FAKE_CN = ["张伟", "李娜", "王强", "刘洋", "陈静", "杨帆"]
_ORG_FAKE = ["Northwind Trading Ltd", "Blue Harbor Consulting LLC",
             "Cedar Lane Partners", "Summit Ridge Services"]
_ADDR_FAKE = ["1200 Market Street, Springfield", "88 Harbor Road, Bristol",
              "45 Cedar Avenue, Portland"]


def _pick(seq: list[str], value: str) -> str:
    h = hashlib.sha256(value.encode("utf-8")).hexdigest()
    return seq[int(h[:8], 16) % len(seq)]


def _surrogate(entity: Entity, locale: str) -> str:
    et = (entity.etype or "").upper()
    v = entity.value
    if et in ("PERSON", "NAME"):
        return _pick(_PERSON_FAKE_CN if "cn" in locale.lower() else _PERSON_FAKE_EN, v)
    if et in ("ORG", "COMPANY", "ORG_NAME"):
        return _pick(_ORG_FAKE, v)
    if et in ("ADDRESS", "LOCATION"):
        return _pick(_ADDR_FAKE, v)
    if et in ("EMAIL",):
        return f"user{hashlib.sha256(v.encode()).hexdigest()[:6]}@example.com"
    if et in ("PHONE", "TEL", "FAX"):
        return "+1 555 0100"
    return f"[{et or 'REDACTED'}]"


def _mask(value: str) -> str:
    digits = [c for c in value if c.isdigit()]
    if len(digits) >= 4:
        return "*" * (len(digits) - 4) + "".join(digits[-4:])
    return "****"


def _year_only(value: str) -> str:
    import re
    m = re.search(r"(19|20)\d{2}", value)
    return m.group(0) if m else "YYYY"


def _age_90(value: str) -> str:
    import re
    m = re.search(r"\d{1,3}", value)
    if m and int(m.group(0)) >= 90:
        return "90+"
    return value


def _hash(value: str) -> str:
    return "H" + hashlib.sha256(value.encode("utf-8")).hexdigest()[:10]


def make_decision(entity: Entity, *, profile: str = "baseline",
                  mode: str = "human", locale: str = "en-US") -> Decision:
    if mode == "human":
        return Decision("black", None)

    et = (entity.etype or "").upper()
    if entity.tier in HIGH_TIER:
        # 强标识：永远真删；ai 模式也不做假名
        return Decision("black", None)

    # profile 特化
    if profile == "hipaa":
        if et in ("DATE", "DOB", "ADMISSION_DATE", "DISCHARGE_DATE"):
            return Decision("year_only", None)
        if et in ("AGE",):
            return Decision("age_90", None)
        if et in ("ZIP", "POSTCODE"):
            return Decision("truncate", None)

    if et in ("CARD", "BANK_CARD", "ACCOUNT", "IBAN"):
        return Decision("mask", _mask(entity.value))
    if et in ("PERSON", "NAME", "ORG", "COMPANY", "ADDRESS", "EMAIL", "PHONE", "TEL"):
        return Decision("surrogate", _surrogate(entity, locale))
    if et in ("DATE", "DOB"):
        return Decision("year_only", _year_only(entity.value))
    if et in ("IP", "URL"):
        return Decision("surrogate", _hash(entity.value))
    return Decision("black", None)
