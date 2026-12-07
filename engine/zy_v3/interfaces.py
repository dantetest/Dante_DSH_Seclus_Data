"""Stable extension interfaces for ZY V3.

These Protocols are intentionally small and dependency-free. They do not change
the existing pipeline at runtime; they document the seams where a new detector,
form strategy, redactor, dataset adapter, or assurance policy can be added
without editing `pipeline.py`.

Compatibility rule: adding methods to a Protocol is a minor change; changing an
existing method signature is a major contract change (bump CONTRACT_VERSION).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Protocol, Sequence

from .contracts import Document, Entity, ProcessResult


@dataclass(frozen=True)
class EvalCase:
    """One evaluation input. `expected` is optional; never required for safety."""

    case_id: str
    path: Path
    category: str
    locale: str = "en-US"
    expected: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class EvalOutcome:
    case_id: str
    category: str
    fmt: str
    ok: bool
    reasons: tuple[str, ...]
    review_required: bool
    targets: int
    entities: int
    elapsed_s: float
    size_bytes: int
    pages: int | None = None
    chars: int | None = None
    error: str | None = None


class DatasetAdapter(Protocol):
    """Enumerates a dataset directory into EvalCase objects."""

    name: str

    def iter_cases(self, root: Path, *, limit: int | None = None,
                   include: Sequence[str] | None = None) -> Iterable[EvalCase]:
        ...


class DetectorPlugin(Protocol):
    """Optional detector extension (rules, model pack, form template...)."""

    id: str

    def detect(self, doc: Document, *, locale: str = "en-US") -> list[Entity]:
        ...


class FormStrategy(Protocol):
    """Optional form-field strategy replacing the built-in grid heuristic."""

    id: str

    def fields(self, doc: Document) -> list[dict[str, Any]]:
        ...


class RedactorPlugin(Protocol):
    """Optional format writer. Must fail closed, never claim success on error."""

    id: str
    formats: tuple[str, ...]

    def write(self, doc: Document, decisions: dict, output: str,
              mode: str) -> Any:  # redact.RedactResult-compatible
        ...


class AssurancePolicy(Protocol):
    """Decides whether a successful export may be called `ok`/delivered."""

    id: str

    def evaluate(self, result: ProcessResult) -> tuple[bool, list[str]]:
        ...


class ReportWriter(Protocol):
    """Renders EvalOutcome rows into a human/machine report."""

    id: str
    suffix: str

    def write(self, outcomes: Sequence[EvalOutcome], out_dir: Path) -> Path:
        ...
