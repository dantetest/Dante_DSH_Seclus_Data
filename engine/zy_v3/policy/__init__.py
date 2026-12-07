"""策略层：Entity -> Decision，按 profile/mode 选择算子。"""
from __future__ import annotations

from ..contracts import Decision, Entity
from .operators import make_decision

PROFILES = ("baseline", "gdpr", "hipaa", "legal")


def decide(entities: list[Entity], *, profile: str = "baseline",
           mode: str = "human", locale: str = "en-US") -> dict[str, Decision]:
    if profile not in PROFILES:
        raise ValueError(f"unsupported profile: {profile}")
    out: dict[str, Decision] = {}
    for idx, entity in enumerate(entities):
        if entity.status == "rejected":
            continue
        key = entity.id or f"e{idx}"
        out[key] = make_decision(entity, profile=profile, mode=mode, locale=locale)
    return out


__all__ = ["decide", "make_decision", "PROFILES"]
