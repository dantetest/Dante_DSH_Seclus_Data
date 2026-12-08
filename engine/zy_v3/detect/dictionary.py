"""Curated organization dictionary pass.

This is intentionally a dictionary, not another suffix regex: names such as
``Hong Kong Securities Clearing Company Limited`` should be recognized exactly,
including when they are split across a line or appear without a generic legal
suffix match. The list lives in ``rules/org-dictionary.txt`` and is reviewed by
a human before addition.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..contracts import Document, Entity, Span

_DICT_PATH = Path(__file__).resolve().parent.parent / "rules" / "org-dictionary.txt"
_CACHE: tuple[str, ...] | None = None
_RULE_ID = "en.org.dictionary"


def _names() -> tuple[str, ...]:
    global _CACHE
    if _CACHE is not None:
        return _CACHE
    names: list[str] = []
    try:
        for line in _DICT_PATH.read_text(encoding="utf-8").splitlines():
            value = line.strip()
            if not value or value.startswith("#"):
                continue
            names.append(value)
    except Exception:
        names = []
    _CACHE = tuple(sorted(set(names), key=len, reverse=True))
    return _CACHE


def detect_dictionary_orgs(doc: Document) -> list[Entity]:
    names = _names()
    if not names:
        return []
    out: list[Entity] = []
    seen: set[str] = set()
    for block in doc.blocks():
        text = block.text or ""
        if not text:
            continue
        for name in names:
            if name in seen:
                continue
            # Exact, word-bounded match; do not let "DBS Bank Ltd." match
            # inside a longer code-like token.
            m = re.search(r"(?<![A-Za-z0-9])" + re.escape(name)
                          + r"(?![A-Za-z0-9])", text)
            if not m:
                continue
            seen.add(name)
            out.append(Entity(
                etype="ORG", value=name, tier="general", confidence=0.96,
                origin="dictionary", rule_id=_RULE_ID,
                spans=[Span(block_id=block.id, start=m.start(),
                            end=m.end(), page=block.page, rect=block.rect)],
            ))
    return out
