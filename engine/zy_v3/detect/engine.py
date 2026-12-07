"""规则检测引擎（CONTRACT §3）。

职责：
- 读取 ``zy_v3/rules/*.yaml`` 规则包，支持 ``include`` 继承（带环检测）。
- 对每个 ``Block.text`` 跑 ``regex``（``re.MULTILINE``）或 ``keyword`` 规则。
- ``near`` / ``near_before`` / ``near_after`` / ``exclude_near`` 窗口语义（大小写不敏感）。
- ``validate`` 走 :mod:`zy_v3.detect.validators` 注册表；未注册 → 跳过该规则并记 warning。
- 去重：同 (block, start, end) 取 tier 高者；包含关系保留小 span；同一 value 合并多 spans。
- status：``confidence < 0.8`` 或 ``tier=general`` 且无上下文 → ``pending``。

对外主入口在 :mod:`zy_v3.detect`（``detect`` / ``load_packs`` / ``available_packs``）。
本模块额外提供 ``DetectResult``（实体 + warnings + 生效规则），供 pipeline 收集 warning。
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import yaml

from ..contracts import Block, Document, Entity, Span
from ..errors import V3Error
from .validators import get_validator

log = logging.getLogger("zy_v3.detect")

#: 默认规则包目录（可被测试/工具 monkeypatch）。
DEFAULT_RULES_DIR = Path(__file__).resolve().parent.parent / "rules"

#: tier 优先级：数值越高越具体/越权威。
TIER_RANK: dict[str, int] = {"high": 2, "general": 1, "public": 0}

#: Decision.strategy 合法集合（规则包 replace.strategy 暂只做声明，本层不消费）。
REPLACE_STRATEGIES = frozenset(
    {"black", "surrogate", "mask", "truncate", "year_only", "age_90", "hash", "keep"}
)

DETECT_KINDS = frozenset({"regex", "keyword"})

_RULE_KEYS = frozenset(
    {"id", "etype", "label", "tier", "priority", "profiles", "locale",
 "cross_locale", "detect", "replace"}
)
_DETECT_KEYS = frozenset(
    {
        "type",
        "pattern",
        "validate",
        "near",
        "near_before",
        "near_after",
        "exclude_near",
        "confidence",
        "group",
        "ignorecase",
    }
)

__all__ = [
    "DEFAULT_RULES_DIR",
    "DetectionResult",
    "Rule",
    "RuleEngine",
    "RulePackError",
    "available_packs",
    "build_engine",
    "detect",
    "load_packs",
]


class RulePackError(V3Error, ValueError):
    """规则包加载/校验失败（fail-closed：不允许静默降级）。"""

    code = "rule_pack_error"


# ────────────────────────────── 规则模型 ──────────────────────────────

@dataclass
class Rule:
    """一条已编译规则。字段与 CONTRACT §3 的 YAML schema 一一对应。"""

    id: str
    etype: str
    pack: str = ""
    label: str = ""
    tier: str = "general"
    priority: int = 0
    profiles: tuple[str, ...] = ()
    locales: tuple[str, ...] = ()
    cross_locale: bool = False
    kind: str = "regex"
    pattern: str = ""
    group: int = 0
    validate: str | None = None
    near: tuple[str, ...] = ()
    near_before: int | None = None
    near_after: int | None = None
    exclude_near: tuple[str, ...] = ()
    confidence: float = 0.9
    replace: dict[str, Any] = field(default_factory=dict)
    regex: re.Pattern[str] | None = field(default=None, repr=False, compare=False)


@dataclass
class DetectionResult:
    """detect 的完整结果：实体 + warning + 本次生效规则。"""

    entities: list[Entity] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    rules_used: list[str] = field(default_factory=list)

    @property
    def rule_count(self) -> int:
        return len(self.rules_used)


# ────────────────────────────── 规则包加载 ──────────────────────────────

def _norm_str_tuple(value: Any, what: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, (list, tuple)):
        out: list[str] = []
        for item in value:
            if not isinstance(item, str) or not item.strip():
                raise RulePackError(f"{what}: expected non-empty strings, got {item!r}")
            out.append(item.strip())
        return tuple(out)
    raise RulePackError(f"{what}: expected string or list of strings, got {value!r}")


def _opt_int(value: Any, what: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise RulePackError(f"{what}: expected integer, got {value!r}")
    if value < 0:
        raise RulePackError(f"{what}: must be >= 0, got {value}")
    return value


def load_packs(rules_dir: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """加载 ``*.yaml`` 规则包，返回 ``{pack_name: pack_dict}``。

    返回的是**未展开 include** 的原始包（含 ``version`` / ``locale`` / ``include`` /
    ``rules``），继承由 :class:`RuleEngine` 解析。``pack`` 字段决定包名，
    与文件名不一致时不报错（以 YAML 内 ``pack`` 为准）。
    """
    base = Path(rules_dir) if rules_dir is not None else DEFAULT_RULES_DIR
    if not base.is_dir():
        raise RulePackError(f"rules directory not found: {base}")

    files = sorted(
        (p for p in base.iterdir() if p.is_file() and p.suffix.lower() in {".yaml", ".yml"}),
        key=lambda p: p.name.lower(),
    )
    if not files:
        raise RulePackError(f"no rule packs (*.yaml) in {base}")

    packs: dict[str, dict[str, Any]] = {}
    for path in files:
        try:
            raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:  # pragma: no cover - 文件系统/YAML 异常
            raise RulePackError(f"{path.name}: cannot load YAML: {exc}") from exc
        if not isinstance(raw, dict):
            raise RulePackError(f"{path.name}: pack root must be a mapping")
        name = raw.get("pack")
        if not isinstance(name, str) or not name.strip():
            raise RulePackError(f"{path.name}: missing non-empty 'pack' name")
        name = name.strip()
        if name in packs:
            raise RulePackError(f"duplicate pack name '{name}' ({path.name})")
        rules = raw.get("rules")
        if rules is None:
            rules = []
        if not isinstance(rules, list):
            raise RulePackError(f"{path.name}: 'rules' must be a list")
        for i, entry in enumerate(rules):
            if not isinstance(entry, dict):
                raise RulePackError(f"{path.name}: rules[{i}] must be a mapping")
        packs[name] = {
            "name": name,
            "version": str(raw.get("version") or ""),
            "locale": list(_norm_str_tuple(raw.get("locale"), f"{path.name}: locale")),
            "include": list(_norm_str_tuple(raw.get("include"), f"{path.name}: include")),
            "rules": [dict(entry) for entry in rules],
            "path": str(path),
        }
    return packs


def available_packs() -> list[str]:
    """可用规则包名（排序）。"""
    return sorted(load_packs())


# ────────────────────────────── 规则编译 ──────────────────────────────

def _parse_rule(raw: dict[str, Any], *, pack_name: str, index: int,
                warnings: list[str]) -> Rule:
    ctx = f"{pack_name}.rules[{index}]"

    def fail(msg: str) -> RulePackError:
        return RulePackError(f"{ctx}: {msg}")

    rule_id = raw.get("id")
    if not isinstance(rule_id, str) or not rule_id.strip():
        raise fail("missing non-empty 'id'")
    rule_id = rule_id.strip()
    ctx = f"{pack_name}.rules[{index}] ({rule_id})"

    etype = raw.get("etype")
    if not isinstance(etype, str) or not etype.strip():
        raise fail("missing non-empty 'etype'")
    etype = etype.strip()

    tier = raw.get("tier", "general")
    if not isinstance(tier, str) or tier.strip().lower() not in TIER_RANK:
        raise fail(f"invalid tier {tier!r} (expected one of {sorted(TIER_RANK)})")
    tier = tier.strip().lower()

    priority = _opt_int(raw.get("priority"), f"{ctx}.priority") or 0

    profiles = _norm_str_tuple(raw.get("profiles"), f"{ctx}.profiles")
    locales = _norm_str_tuple(raw.get("locale"), f"{ctx}.locale")
    cross_locale = bool(raw.get("cross_locale", False))

    detect = raw.get("detect")
    if not isinstance(detect, dict):
        raise fail("missing 'detect' mapping")

    unknown = set(raw) - _RULE_KEYS
    if unknown:
        warnings.append(f"rule '{rule_id}': unknown keys ignored: {sorted(unknown)}")
    unknown_detect = set(detect) - _DETECT_KEYS
    if unknown_detect:
        warnings.append(
            f"rule '{rule_id}': unknown detect keys ignored: {sorted(unknown_detect)}"
        )

    kind = detect.get("type", "regex")
    if not isinstance(kind, str) or kind.strip().lower() not in DETECT_KINDS:
        raise fail(f"invalid detect.type {kind!r} (expected {sorted(DETECT_KINDS)})")
    kind = kind.strip().lower()

    pattern = detect.get("pattern")
    if not isinstance(pattern, str) or not pattern:
        raise fail("missing non-empty detect.pattern")

    group = _opt_int(detect.get("group"), f"{ctx}.detect.group") or 0

    validate_name = detect.get("validate")
    if validate_name is not None and (not isinstance(validate_name, str) or not validate_name.strip()):
        raise fail(f"invalid detect.validate {validate_name!r}")
    validate_name = validate_name.strip() if isinstance(validate_name, str) else None

    near = _norm_str_tuple(detect.get("near"), f"{ctx}.detect.near")
    exclude_near = _norm_str_tuple(detect.get("exclude_near"), f"{ctx}.detect.exclude_near")
    near_before = _opt_int(detect.get("near_before"), f"{ctx}.detect.near_before")
    near_after = _opt_int(detect.get("near_after"), f"{ctx}.detect.near_after")

    confidence = detect.get("confidence", 0.9)
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise fail(f"invalid detect.confidence {confidence!r}")
    confidence = float(confidence)
    if not 0.0 <= confidence <= 1.0:
        raise fail(f"detect.confidence out of [0,1]: {confidence}")

    ignorecase = bool(detect.get("ignorecase", False))

    flags = re.MULTILINE
    if ignorecase:
        flags |= re.IGNORECASE
    if kind == "keyword":
        # keyword = 字面量匹配（大小写不敏感），pattern 不按正则解释
        compiled = re.compile(re.escape(pattern), flags | re.IGNORECASE)
    else:
        try:
            compiled = re.compile(pattern, flags)
        except re.error as exc:
            raise fail(f"invalid regex: {exc}") from exc
        if group > compiled.groups:
            raise fail(f"detect.group={group} but pattern has only {compiled.groups} groups")

    replace_raw = raw.get("replace")
    if replace_raw is None:
        replace: dict[str, Any] = {"strategy": "black"}
    elif isinstance(replace_raw, dict):
        replace = dict(replace_raw)
    else:
        raise fail("'replace' must be a mapping")
    strategy = replace.get("strategy", "black")
    if not isinstance(strategy, str) or strategy.strip().lower() not in REPLACE_STRATEGIES:
        raise fail(f"invalid replace.strategy {strategy!r} (expected {sorted(REPLACE_STRATEGIES)})")
    replace["strategy"] = strategy.strip().lower()
    replacement = replace.get("replacement")
    if replacement is not None and not isinstance(replacement, str):
        raise fail("replace.replacement must be a string")

    label = raw.get("label")
    label = label.strip() if isinstance(label, str) else ""

    return Rule(
        id=rule_id,
        etype=etype,
        pack=pack_name,
        label=label,
        tier=tier,
        priority=priority,
        profiles=profiles,
        locales=locales,
        cross_locale=cross_locale,
        kind=kind,
        pattern=pattern,
        group=group,
        validate=validate_name,
        near=near,
        near_before=near_before,
        near_after=near_after,
        exclude_near=exclude_near,
        confidence=confidence,
        replace=replace,
        regex=compiled,
    )


# ────────────────────────────── 引擎 ──────────────────────────────

class RuleEngine:
    """规则包集合 + 检测执行器。构造时展开 include 并编译全部规则。"""

    def __init__(self, packs: dict[str, dict[str, Any]]):
        if not isinstance(packs, dict) or not packs:
            raise RulePackError("no rule packs loaded")
        self._raw = packs
        self.warnings: list[str] = []
        self._resolved: dict[str, list[Rule]] = {}
        for name in self.available_packs():
            self._resolve_pack(name, ())

    # -- 包/规则解析 ------------------------------------------------------

    def available_packs(self) -> list[str]:
        return sorted(self._raw)

    def _resolve_pack(self, name: str, stack: tuple[str, ...]) -> list[Rule]:
        if name in self._resolved:
            return self._resolved[name]
        if name in stack:
            chain = " -> ".join((*stack, name))
            raise RulePackError(f"include cycle detected: {chain}")
        pack = self._raw.get(name)
        if pack is None:
            origin = f" (included by {' -> '.join(stack)})" if stack else ""
            raise RulePackError(f"unknown included pack '{name}'{origin}")

        effective: list[Rule] = []
        index: dict[str, int] = {}
        for included in pack.get("include", ()):
            for rule in self._resolve_pack(included, (*stack, name)):
                if rule.id not in index:
                    index[rule.id] = len(effective)
                    effective.append(rule)

        own: dict[str, Rule] = {}
        for i, raw_rule in enumerate(pack.get("rules", ())):
            rule = _parse_rule(raw_rule, pack_name=name, index=i, warnings=self.warnings)
            if rule.id in own:
                self.warnings.append(
                    f"pack '{name}': duplicate rule id '{rule.id}' (last one wins)"
                )
            own[rule.id] = rule
        for rule_id, rule in own.items():
            if rule_id in index:
                effective[index[rule_id]] = rule
            else:
                index[rule_id] = len(effective)
                effective.append(rule)

        self._resolved[name] = effective
        return effective

    def rules_for(self, pack_ids: Iterable[str] | None = None) -> list[Rule]:
        """按请求的包（含 include 继承）返回规则，按 rule.id 去重。"""
        if pack_ids is None:
            ids = self.available_packs()
        elif isinstance(pack_ids, str):
            ids = [pack_ids]
        else:
            ids = list(pack_ids)
        unknown = sorted({pid for pid in ids if pid not in self._raw})
        if unknown:
            raise RulePackError(f"unknown pack(s): {', '.join(unknown)}")
        out: list[Rule] = []
        seen: set[str] = set()
        for pid in ids:
            for rule in self._resolved[pid]:
                if rule.id in seen:
                    continue
                seen.add(rule.id)
                out.append(rule)
        return out

    # -- 检测 -------------------------------------------------------------

    def detect(self, doc: Document, *, pack_ids: list[str] | None = None,
               profile: str = "baseline", locale: str = "en-US") -> DetectionResult:
        warnings: list[str] = list(self.warnings)
        active: list[Rule] = []
        order: dict[str, int] = {}
        for rule in self.rules_for(pack_ids):
            if rule.profiles and profile not in rule.profiles:
                continue
            if (rule.locales and not rule.cross_locale
                    and not _locale_matches(rule.locales, locale)):
                continue
            if rule.validate is not None and get_validator(rule.validate) is None:
                msg = (
                    f"rule '{rule.id}': validator '{rule.validate}' is not registered; "
                    f"all matches skipped"
                )
                warnings.append(msg)
                log.warning(msg)
                continue
            order[rule.id] = len(active)
            active.append(rule)

        # 逐 block 收集候选；先按 block 内去重，再跨 block 合并同 value。
        kept_blocks: list[tuple[int, Block, list[Candidate]]] = []
        for block_idx, block in enumerate(doc.blocks()):
            if not block.text:
                continue
            local: list[Candidate] = []
            for rule in active:
                regex = rule.regex
                if regex is None:  # pragma: no cover - 构造期必编译
                    continue
                for match in regex.finditer(block.text):
                    start, end = match.span(rule.group)
                    if end <= start:
                        continue
                    value = match.group(rule.group)
                    ok, has_context = _check_context(rule, block.text, start, end)
                    if not ok:
                        continue
                    if rule.validate is not None:
                        validator_fn = get_validator(rule.validate)
                        if validator_fn is None:  # pragma: no cover - 前面已过滤
                            continue
                        try:
                            valid = bool(validator_fn(value))
                        except Exception as exc:  # pragma: no cover - 防御
                            valid = False
                            warnings.append(
                                f"rule '{rule.id}': validator '{rule.validate}' raised "
                                f"{type(exc).__name__}: {exc}"
                            )
                        if not valid:
                            continue
                    local.append(
                        Candidate(
                            rule=rule,
                            block=block,
                            block_idx=block_idx,
                            start=start,
                            end=end,
                            value=value,
                            status=_status_for(rule, has_context),
                            rule_order=order[rule.id],
                        )
                    )
            if local:
                kept_blocks.append((block_idx, block, _dedupe_block(local)))

        entities = _build_entities(kept_blocks, profile=profile)
        return DetectionResult(
            entities=entities,
            warnings=warnings,
            rules_used=[rule.id for rule in active],
        )


# ────────────────────────────── 候选/去重 ──────────────────────────────

@dataclass
class Candidate:
    """一次规则命中。"""

    rule: Rule
    block: Block
    block_idx: int
    start: int
    end: int
    value: str
    status: str
    rule_order: int

    @property
    def rank(self) -> tuple[int, int, float, int]:
        """同 span/包含关系冲突时的优先级：tier > priority > confidence > 规则顺序。"""
        return (
            TIER_RANK.get(self.rule.tier, 1),
            self.rule.priority,
            self.rule.confidence,
            -self.rule_order,
        )


def _overlaps(a: Candidate, b: Candidate) -> bool:
    return a.start < b.end and b.start < a.end


def _resolve_conflict(a: Candidate, b: Candidate) -> Candidate:
    """两个重叠候选二选一：

    - 完全相同 span：保留 rank 高者（tier 高优先）；
    - 严格包含：保留小 span（CONTRACT §3）；
    - 部分重叠：保留 rank 高者。
    """
    if a.start == b.start and a.end == b.end:
        return a if a.rank >= b.rank else b
    if a.start <= b.start and a.end >= b.end:
        return b
    if b.start <= a.start and b.end >= a.end:
        return a
    return a if a.rank >= b.rank else b


def _dedupe_block(cands: list[Candidate]) -> list[Candidate]:
    ordered = sorted(
        cands,
        key=lambda c: (c.start, -c.end) + tuple(-value for value in c.rank),
    )
    kept: list[Candidate] = []
    for cand in ordered:
        while kept and _overlaps(kept[-1], cand):
            prev = kept.pop()
            cand = _resolve_conflict(prev, cand)
        kept.append(cand)
    return kept


def _build_entities(kept_blocks: list[tuple[int, Block, list[Candidate]]],
                    *, profile: str) -> list[Entity]:
    merged: dict[tuple[str, str], list[tuple[int, Block, Candidate]]] = {}
    for block_idx, block, cands in kept_blocks:
        for cand in cands:
            merged.setdefault((cand.rule.etype, cand.value), []).append((block_idx, block, cand))

    built: list[tuple[tuple[int, int, str, str], Entity]] = []
    for (etype, value), items in merged.items():
        items.sort(key=lambda item: (item[0], item[2].start, item[2].end))
        spans: list[Span] = []
        for _block_idx, block, cand in items:
            spans.append(
                Span(
                    block_id=block.id,
                    start=cand.start,
                    end=cand.end,
                    page=block.page,
                    rect=_span_rect(block, cand.start, cand.end),
                )
            )
        best = max((cand for _idx, _block, cand in items), key=lambda c: c.rank)
        tiers = [cand.rule.tier for _idx, _block, cand in items]
        tier = max(tiers, key=lambda t: TIER_RANK.get(t, 1))
        confidence = max(cand.rule.confidence for _idx, _block, cand in items)
        # 同一 value 只要有一处高置信/上下文命中即 accepted（多处一起脱敏）。
        status = "accepted" if any(cand.status == "accepted" for _idx, _block, cand in items) else "pending"
        first_idx, first_block, first_cand = items[0]
        entity = Entity(
            etype=etype,
            value=value,
            spans=spans,
            tier=tier,
            confidence=confidence,
            origin="rule",
            status=status,
            rule_id=best.rule.id,
            profile=profile,
            id="",
        )
        sort_key = (first_idx, first_cand.start, etype, value.casefold())
        built.append((sort_key, entity))

    built.sort(key=lambda pair: pair[0])
    for pos, (_key, entity) in enumerate(built):
        entity.id = f"e{pos:04d}"
    return [entity for _key, entity in built]


def _span_rect(block: Block, start: int, end: int) -> tuple[float, float, float, float] | None:
    """按字符比例把 Block 行框切成 span 框（Office/文本无 rect 时返回 None）。

    OCR 行（``kind == "image_text"``）没有逐字坐标，按字符比例切会因比例字体
    漏掉首/尾字符（例如 "Email: z" 露出来）。安全优先：OCR 行整行返回 Block 框，
    由 redact 整行烧黑。
    """
    rect = block.rect
    if rect is None:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in rect)
    except (TypeError, ValueError):  # pragma: no cover - 防御非法 rect
        return None
    word_boxes = block.meta.get("word_boxes") if isinstance(block.meta, dict) else None
    if word_boxes:
        selected = []
        for item in word_boxes:
            try:
                ws, we = int(item["start"]), int(item["end"])
                wr = item["rect"]
            except (KeyError, TypeError, ValueError):
                continue
            if we > start and ws < end:
                selected.append((ws, we, wr))
        if selected:
            selected.sort(key=lambda x: x[0])
            if selected[0][0] <= start and selected[-1][1] >= end:
                xs0 = min(float(r[0]) for _, _, r in selected)
                ys0 = min(float(r[1]) for _, _, r in selected)
                xs1 = max(float(r[2]) for _, _, r in selected)
                ys1 = max(float(r[3]) for _, _, r in selected)
                return (xs0, ys0, xs1, ys1)
    if getattr(block, "kind", "") == "image_text":
        return (x0, y0, x1, y1)
    length = len(block.text)
    if length <= 0:
        return None
    left = x0 + (x1 - x0) * (start / length)
    right = x0 + (x1 - x0) * (end / length)
    if right < left:
        left, right = right, left
    return (left, y0, right, y1)


# ────────────────────────────── 上下文 / 状态 / locale ──────────────────────────────

#: exclude_near 在未显式给窗口时，只看命中前的这一小段上下文（避免同一 block 里
#: 远处的 "example.com" 之类字样把真实实体整体排除）。
DEFAULT_EXCLUDE_BEFORE = 32


def _check_context(rule: Rule, text: str, start: int, end: int) -> tuple[bool, bool]:
    """检查 near / exclude_near。

    返回 ``(keep, has_context)``：keep=False 表示该命中跳过；
    has_context 表示是否命中 near（供 status 判定）。

    窗口语义（大小写不敏感，casefold 子串匹配）：

    - 显式 ``near_before``/``near_after`` → ``text[start-nb : end+na]``；
    - 有 ``near`` 但无显式窗口 → 整个 block；
    - 只有 ``exclude_near`` → 命中前 ``DEFAULT_EXCLUDE_BEFORE`` 字符 + 命中值本身
      （避免同 block 远处无关词造成漏检）；
    - near 不满足 → 跳过；exclude_near 命中 → 跳过。
    """
    if rule.near_before is not None or rule.near_after is not None:
        before = rule.near_before or 0
        after = rule.near_after or 0
        window = text[max(0, start - before): min(len(text), end + after)]
    elif rule.near:
        window = text
    elif rule.exclude_near:
        window = text[max(0, start - DEFAULT_EXCLUDE_BEFORE):end]
    else:
        return True, False
    low = window.casefold()
    if rule.exclude_near and any(term.casefold() in low for term in rule.exclude_near):
        return False, False
    if rule.near:
        if any(term.casefold() in low for term in rule.near):
            return True, True
        return False, False
    return True, False


def _status_for(rule: Rule, has_context: bool) -> str:
    """低置信（< 0.8）或 general 且无上下文 → pending。"""
    if rule.confidence < 0.8:
        return "pending"
    if rule.tier == "general" and not has_context:
        return "pending"
    return "accepted"


def _locale_matches(rule_locales: tuple[str, ...], locale: str) -> bool:
    """locale 过滤开关：精确匹配优先，另允许语言级回退（en ↔ en-US）。"""
    if not locale:
        return True
    requested = locale.strip().lower()
    if not requested:
        return True
    req_lang = requested.split("-")[0]
    for loc in rule_locales:
        low = loc.strip().lower()
        if not low:
            continue
        if low == requested:
            return True
        loc_lang = low.split("-")[0]
        if "-" not in low and loc_lang == req_lang:
            return True
        if "-" not in requested and loc_lang == req_lang:
            return True
    return False


# ────────────────────────────── 便捷入口 ──────────────────────────────

def build_engine(rules_dir: str | Path | None = None) -> RuleEngine:
    """从目录构建引擎（默认 ``zy_v3/rules``）。"""
    return RuleEngine(load_packs(rules_dir))


def detect(doc: Document, *, pack_ids: list[str] | None = None,
           profile: str = "baseline", locale: str = "en-US") -> DetectionResult:
    """引擎级 detect（返回 DetectionResult，含 warnings）。"""
    return build_engine().detect(doc, pack_ids=pack_ids, profile=profile, locale=locale)
