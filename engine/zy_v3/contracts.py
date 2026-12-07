"""ZY V3 核心契约（冻结面）。

设计约束：
- 本文件是 V3 各模块之间**唯一**共享的数据模型；ingest/detect/redact/verify 都只依赖它。
- 不 import 任何外部生产实现，也不使用 AGPL 许可的 PDF 库。
- 所有坐标：PDF 页面坐标系，原点左下、单位 pt；图片为像素坐标，原点左上（由 ingest 声明）。
- 变更规则：新增字段给默认值；禁止改已有字段语义。改语义必须升 CONTRACT_VERSION。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator, Protocol

CONTRACT_VERSION = "3.3.0"

Box = tuple[float, float, float, float]


# ────────────────────────────── 文档模型 ──────────────────────────────

@dataclass
class Span:
    """一个实体在文档中的一次出现。"""

    block_id: str | None = None
    start: int = -1          # 块内字符偏移（含）
    end: int = -1            # 块内字符偏移（不含）
    page: int = 0
    rect: Box | None = None  # PDF/图片坐标；Office/文本为 None


@dataclass
class Block:
    """最小可定位文本单元：PDF 的一行/一个 span、DOCX 的一个 run、XLSX 的一个单元格。"""

    id: str
    text: str
    page: int = 0
    kind: str = "text"       # text | table_cell | header | footer | comment | hidden | image_text
    rect: Box | None = None
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Page:
    index: int
    width: float = 0.0
    height: float = 0.0
    blocks: list[Block] = field(default_factory=list)
    has_text: bool = False
    image_area_ratio: float = 0.0   # 页面图像覆盖面积占比（0..1），扫描页接近 1


@dataclass
class Document:
    source: str
    fmt: str                  # pdf | docx | xlsx | text | image | eml | pptx
    pages: list[Page]
    meta: dict[str, Any] = field(default_factory=dict)
    handle: Any = None        # ingest 私有句柄（如 docx Document），redact 可用

    def blocks(self) -> Iterator[Block]:
        for page in self.pages:
            yield from page.blocks

    def text(self) -> str:
        return "\n".join(b.text for b in self.blocks())

    def char_count(self) -> int:
        return sum(len(b.text) for b in self.blocks())

    def page(self, index: int) -> Page | None:
        for p in self.pages:
            if p.index == index:
                return p
        return None


# ────────────────────────────── 检测/决策 ──────────────────────────────

@dataclass
class Entity:
    etype: str
    value: str
    spans: list[Span]
    tier: str = "general"      # high | general | public
    confidence: float = 1.0
    origin: str = "rule"       # rule | model | manual
    status: str = "accepted"   # accepted | pending | rejected
    rule_id: str = ""
    profile: str = "baseline"
    id: str = ""

    def normalized(self) -> str:
        """用于一致性/匹配的规范化值（去空白、统一全半角符号）。"""
        return "".join(str(self.value or "").split())


@dataclass
class Decision:
    """一个实体的处理方式。strategy 见 policy.operators.OPERATORS。"""

    strategy: str = "black"
    replacement: str | None = None


# ────────────────────────────── 结果 ──────────────────────────────

@dataclass
class ExportResult:
    ok: bool
    output: str
    method: str = ""
    warnings: list[str] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class VerifyResult:
    ok: bool
    residual: list[str] = field(default_factory=list)   # 原值残留（真实原值，不是 ID）
    reasons: list[str] = field(default_factory=list)    # 失败原因码
    coverage: dict[str, Any] = field(default_factory=dict)
    checks: dict[str, Any] = field(default_factory=dict)


@dataclass
class ProcessResult:
    ok: bool
    source: str
    output: str
    fmt: str = ""
    targets: list[str] = field(default_factory=list)
    entities: list[Entity] = field(default_factory=list)
    residual: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "source": self.source,
            "output": self.output,
            "fmt": self.fmt,
            "targets": self.targets,
            "entities": [
                {"etype": e.etype, "value": e.value, "tier": e.tier,
                 "status": e.status, "origin": e.origin, "rule_id": e.rule_id}
                for e in self.entities
            ],
            "residual": self.residual,
            "warnings": self.warnings,
            "reasons": self.reasons,
            "metadata": self.metadata,
        }


# ────────────────────────────── 协议 ──────────────────────────────

class Ingestor(Protocol):
    fmt: str
    extensions: tuple[str, ...]

    def sniff(self, path: str) -> float:
        ...

    def ingest(self, path: str) -> Document:
        ...


class Exporter(Protocol):
    fmt: str

    def write(self, doc: Document, decisions: dict[str, Decision],
              output: str, mode: str) -> ExportResult:
        ...
