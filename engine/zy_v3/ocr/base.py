"""OCR engine protocol.

Adapters should return ``OcrLine`` objects in the same pixel-coordinate system
as the existing RapidOCR path. Keep engine-specific license/provenance in a
manifest next to any bundled model, not in this interface.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class OcrEngine(Protocol):
    name: str

    def available(self, locale: str | None = None) -> bool: ...

    def recognize_image(self, image, *, locale: str | None = None): ...
