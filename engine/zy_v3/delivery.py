"""Delivery policy: `ok` is not a delivery certificate.

- verified: no review flags, safe to auto-deliver within V3's known scope
- review_required: output exists but must be manually reviewed
- refused: no output / fail-closed
"""
from __future__ import annotations

from .contracts import ProcessResult


def delivery_status(result: ProcessResult) -> str:
    return str((result.metadata or {}).get("delivery_status") or
               ("verified" if result.ok else "refused"))


def can_auto_deliver(result: ProcessResult) -> bool:
    return bool(result.ok and delivery_status(result) == "verified")


def require_verified(result: ProcessResult) -> None:
    if can_auto_deliver(result):
        return
    status = delivery_status(result)
    reasons = ", ".join(result.reasons or []) or "review_required"
    raise PermissionError(f"delivery blocked: status={status} reasons={reasons}")
