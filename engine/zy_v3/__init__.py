"""ZY V3：Intl-first、许可干净、fail-closed 的本地脱敏引擎。"""
from __future__ import annotations

__version__ = "0.4.0"
CONTRACT_VERSION = "3.0.0"


def process(source: str, output: str, *, mode: str = "human",
            profile: str = "baseline", locale: str = "en-US",
            pack_ids: list[str] | None = None,
            allow_empty: bool = False):
    from .pipeline import process as _process
    return _process(source, output, mode=mode, profile=profile,
                    locale=locale, pack_ids=pack_ids, allow_empty=allow_empty)


__all__ = ["process", "__version__", "CONTRACT_VERSION"]
