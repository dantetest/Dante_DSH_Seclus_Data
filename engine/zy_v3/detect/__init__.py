"""ZY V3 检测层公共接口（CONTRACT §3）。

契约接口::

    detect(doc, *, pack_ids=None, profile="baseline", locale="en-US") -> list[Entity]
    load_packs() -> dict[str, dict]
    available_packs() -> list[str]

warning 暴露方式（契约签名只返回 list[Entity]，warning 不能塞进 Entity）：
- 最近一次 detect 的 warning 通过 :func:`last_warnings` 读取（contextvar，线程/协程安全）；
- 同时写 ``logging.getLogger("zy_v3.detect")``；
- 需要逐次拿到时用 :func:`detect_with_warnings` -> ``(entities, warnings)``。
"""
from __future__ import annotations

from contextvars import ContextVar

from ..contracts import Document, Entity
from . import engine as engine
from .engine import (
    DEFAULT_RULES_DIR,
    DetectionResult,
    Rule,
    RuleEngine,
    RulePackError,
    build_engine,
)
from .engine import available_packs as _available_packs
from .engine import load_packs as _load_packs
from .form import detect_address_blocks, detect_form, detect_value_entities
from .cn_id import detect_cn_id, detect_cn_party
from .invoice import detect_invoice
from .legal import detect_legal
from .table import detect_table
from .validators import get_validator, registered_validators, validate, validator

__all__ = [
    "DEFAULT_RULES_DIR",
    "DetectionResult",
    "Rule",
    "RuleEngine",
    "RulePackError",
    "available_packs",
    "build_engine",
    "detect",
    "detect_with_warnings",
    "engine",
    "get_validator",
    "last_warnings",
    "load_packs",
    "registered_validators",
    "reload",
    "validate",
    "validator",
]

_LAST_WARNINGS: ContextVar[tuple[str, ...]] = ContextVar(
    "zy_v3_detect_last_warnings", default=()
)

_ENGINE: RuleEngine | None = None


def _get_engine() -> RuleEngine:
    """默认引擎（规则包只在首次使用时加载一次；:func:`reload` 可强制重载）。"""
    global _ENGINE
    if _ENGINE is None:
        _ENGINE = build_engine()
    return _ENGINE


def reload() -> None:
    """清空默认引擎缓存（规则文件热更新/测试用）。"""
    global _ENGINE
    _ENGINE = None


def load_packs() -> dict[str, dict]:
    """加载内置规则包（未展开 include；继承由 engine 解析）。"""
    return _load_packs()


def available_packs() -> list[str]:
    """内置规则包名（排序）。"""
    return _available_packs()


def detect_with_warnings(doc: Document, *, pack_ids: list[str] | None = None,
                         profile: str = "baseline", locale: str = "en-US"
                         ) -> tuple[list[Entity], list[str]]:
    """detect 的带 warning 版本（pipeline 可用它把 warning 汇总进 ProcessResult）。"""
    result = _get_engine().detect(
        doc, pack_ids=pack_ids, profile=profile, locale=locale
    )
    warnings = list(result.warnings)
    entities = list(result.entities)

    # Form-aware pass: English government/immigration forms do not use
    # "Name:" labels; extract field label -> value pairs from layout.
    form_entities, form_fields, form_labels, form_like, form_warnings = detect_form(doc)
    if form_like:
        address_entities = detect_address_blocks(doc)
        value_entities = detect_value_entities(doc)
        if address_entities or value_entities:
            form_entities = form_entities + address_entities + value_entities
        doc.meta["form_like"] = True
        doc.meta["_form_fields"] = form_fields
        doc.meta["_form_labels_total"] = form_labels
        doc.meta["review_required"] = True
        warnings.extend(form_warnings)
        if form_entities:
            # On forms, URL/ORG/body text matches cause huge over-redaction and
            # are not the fields the operator cares about. Keep only entities
            # that are form fields or whose value overlaps a form field value.
            field_values = ["".join(f["value"].split()).casefold()
                            for f in form_fields if f.get("value")]
            def _is_field_related(entity) -> bool:
                v = "".join(str(entity.value or "").split()).casefold()
                if not v:
                    return False
                return any(v == fv or v in fv or fv in v for fv in field_values)
            keep = [e for e in entities
                    if e.etype not in ("URL", "ORG")
                    and (e.etype in ("US_SSN", "US_EIN", "ID_NUMBER")
                         or _is_field_related(e))]
            entities = form_entities + keep
        else:
            # form detected but fields not parsed: keep generic entities but
            # force review; coverage will surface the gap.
            warnings.append("form-like document: keeping generic entities")

    # Header/label-aware table pass (CSV/XLSX/DOCX). This fills gaps where a
    # name sits in a 姓名 column/cell but has no "Name:" prefix.
    table_entities = detect_table(doc)
    doc.meta["table_like"] = bool(table_entities)
    if table_entities:
        existing_values = {
            "".join(str(e.value or "").split()).casefold()
            for e in entities if e.value
        }
        for entity in table_entities:
            norm = "".join(str(entity.value or "").split()).casefold()
            if norm and norm not in existing_values:
                entities.append(entity)
                existing_values.add(norm)
    cn_entities = detect_cn_id(doc) + detect_cn_party(doc)
    invoice_entities = detect_invoice(doc)
    if invoice_entities:
        doc.meta["invoice_like"] = True
        doc.meta["review_required"] = True
        cn_entities = cn_entities + invoice_entities
    legal_entities, legal_like = detect_legal(doc)
    if legal_like:
        doc.meta["legal_like"] = True
        doc.meta["review_required"] = True
        cn_entities = cn_entities + legal_entities
    doc.meta["cn_id_like"] = bool(cn_entities)
    if cn_entities:
        existing_values = {
            "".join(str(e.value or "").split()).casefold()
            for e in entities if e.value
        }
        for entity in cn_entities:
            norm = "".join(str(entity.value or "").split()).casefold()
            if norm and norm not in existing_values:
                entities.append(entity)
                existing_values.add(norm)
    # Route + label-anchor pass (production-style document template path).
    try:
        from ..routing import classify, review_required
        from ..anchors import detect_anchors
        route = classify(doc)
        doc.meta["route"] = route
        if review_required(route):
            doc.meta["review_required"] = True
        anchor_entities = (detect_anchors(doc)
                           if not str(locale).lower().startswith("en")
                           and str(locale).lower() != "zh-hk" else [])
        existing_values = {"".join(str(e.value or "").split()).casefold()
                           for e in entities if e.value}
        for entity in anchor_entities:
            norm = "".join(entity.value.split()).casefold()
            if norm and norm not in existing_values:
                entities.append(entity)
                existing_values.add(norm)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"route/anchor pass skipped: {exc}")

    # Contract template schema: blank fields are reported but never redacted.
    try:
        from ..templates import detect_template_fields, fill_entities
        template_fields = detect_template_fields(doc)
        doc.meta["template_fields"] = template_fields
        if template_fields:
            existing_values = {"".join(str(e.value or "").split()).casefold()
                               for e in entities if e.value}
            for entity in fill_entities(template_fields, doc):
                norm = "".join(str(entity.value or "").split()).casefold()
                if norm and norm not in existing_values:
                    entities.append(entity)
                    existing_values.add(norm)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"template field pass skipped: {exc}")

    # Public hiring/bulletin lists: production keeps contact/org targets but
    # treats candidate names and exam numbers as intentionally public.
    route = doc.meta.get("route")
    if route == "public_list":
        entities = [e for e in entities if e.etype in ("PHONE", "CN_PHONE", "ORG")]

    # Template labels often look like short PERSON/ADDRESS values on IDs/cards.
    label_values = {
        "姓名", "性别", "民族", "出生", "出生日期", "住址", "公民身份号码",
        "签发机关", "有效期限", "联系电话", "证件号", "证件号码", "地址",
        "联系电话：", "证件号：", "户籍地址", "服务", "合理休息",
        "省级行政区名称-区县级行政区名", "区县级行政区", "区县级行政名",
    }
    party_placeholders = {"甲方", "乙方", "丙方", "劳动者", "用人单位", "法定代表人",
                         "负责人", "当事人", "委托人", "代理律师", "户主", "本人",
                         "甲方（用人单位）", "乙方（劳动者）"}

    def _label_like(v: str) -> bool:
        t = "".join(str(v or "").split()).replace("：", "").replace(":", "")
        if not t:
            return True
        if t in party_placeholders:
            return True
        if t in label_values:
            return True
        if "省级行政区" in t or "YYYYMMDD" in t or "19/20YY" in t:
            return True
        return t.endswith("：") or t.endswith(":")

    entities = [e for e in entities if not _label_like(e.value)]

    # Drop already-masked placeholders (CSV exports often contain ███ / ■■■
    # cells). Treating a placeholder as a target makes residual verification
    # fail on the mask itself and blocks every later export.
    placeholder_chars = set("█■▪▫●○*•·…")
    entities = [e for e in entities
                if e.value and not all(ch in placeholder_chars for ch in e.value.strip())]
    for idx, entity in enumerate(entities):
        entity.id = f"e{idx:04d}"
    _LAST_WARNINGS.set(tuple(warnings))
    try:
        from .plate import detect_plates
        existing = {"".join(str(e.value or "").split()).upper() for e in entities}
        for entity in detect_plates(doc):
            norm = "".join(entity.value.split()).upper()
            if norm and norm not in existing:
                entities.append(entity)
                existing.add(norm)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"plate pass skipped: {exc}")

    try:
        from .public_notice import detect_public_addresses
        if (doc.meta.get("route") in (None, "", "public_list", "general",
                                      "legal_contract")
                and doc.fmt in ("pdf", "text", "docx")):
            existing = {"".join(str(e.value or "").split()) for e in entities}
            for entity in detect_public_addresses(doc):
                norm = "".join(entity.value.split())
                if norm and norm not in existing:
                    entities.append(entity)
                    existing.add(norm)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"public address pass skipped: {exc}")

    # Curated organization dictionary (exact names, not suffix regexes).
    try:
        from .dictionary import detect_dictionary_orgs
        existing_values = {"".join(str(e.value or "").split()).casefold()
                           for e in entities if e.value}
        for entity in detect_dictionary_orgs(doc):
            norm = "".join(entity.value.split()).casefold()
            if norm and norm not in existing_values:
                entities.append(entity)
                existing_values.add(norm)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"org dictionary pass skipped: {exc}")

    geo = (doc.meta or {}).get("geo") or {}
    if geo.get("value") and not any(e.etype == "GPS" for e in entities):
        entities.append(Entity(etype="GPS", value=str(geo["value"]),
                               tier="structured", confidence=0.95,
                               origin="geo", status="pending", spans=[]))

    entities = _dedupe_entities(entities)
    for idx, entity in enumerate(entities):
        entity.id = f"e{idx:04d}"
    return entities, warnings


def _dedupe_entities(entities: list[Entity]) -> list[Entity]:
    """Merge exact duplicates and short/full personal names.

    Exact duplicates keep all spans so every occurrence remains redactable.
    ``David Ho`` is dropped when ``David Ho Hing`` exists on the same page;
    otherwise two names that merely share a prefix could be different people.
    """
    def norm(value: str) -> str:
        return " ".join(str(value or "").split()).casefold()

    def page(e: Entity) -> int:
        return int(e.spans[0].page) if e.spans and e.spans[0].page is not None else -1

    # 1) Merge exact (etype, normalized value) duplicates.
    merged: list[Entity] = []
    index: dict[tuple[str, str], Entity] = {}
    for e in entities:
        key = (str(e.etype), norm(e.value))
        if not key[1]:
            merged.append(e)
            continue
        old = index.get(key)
        if old is None:
            index[key] = e
            merged.append(e)
            continue
        views = {(s.block_id, s.page, s.start, s.end) for s in (old.spans or [])}
        for s in (e.spans or []):
            view = (s.block_id, s.page, s.start, s.end)
            if view not in views:
                old.spans.append(s)
                views.add(view)

    # 2) Drop a shorter PERSON value when it is a word-prefix of a longer
    #    PERSON value on the same page.
    out: list[Entity] = []
    for e in merged:
        if str(e.etype) != "PERSON":
            out.append(e)
            continue
        words = norm(e.value).split()
        if len(words) < 1:
            out.append(e)
            continue
        covered = False
        for other in merged:
            if other is e or str(other.etype) != "PERSON":
                continue
            other_words = norm(other.value).split()
            if len(other_words) <= len(words):
                continue
            if page(e) != page(other) or page(e) < 0:
                continue
            if other_words[:len(words)] == words:
                covered = True
                break
        if not covered:
            out.append(e)
    return out


def detect(doc: Document, *, pack_ids: list[str] | None = None,
           profile: str = "baseline", locale: str = "en-US") -> list[Entity]:
    """在 Document 上跑规则包，返回实体列表（按文档顺序稳定排序）。

    - ``pack_ids=None`` 加载全部包；显式列表按列表顺序叠加（含 include 继承）。
    - ``profile``：规则 ``profiles`` 非空且不含该 profile 时跳过。
    - ``locale``：规则 ``locale`` 非空且不匹配时跳过（en-US/en-GB 等）。
    """
    entities, _warnings = detect_with_warnings(
        doc, pack_ids=pack_ids, profile=profile, locale=locale
    )
    return entities


def last_warnings() -> list[str]:
    """最近一次 detect/detect_with_warnings 产生的 warning。"""
    return list(_LAST_WARNINGS.get())


def warmup() -> None:
    """Load the rule engine once (batch worker / daemon warm start)."""
    _get_engine()
