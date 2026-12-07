"""Fail-closed processing budgets.

Budgets are not a way to silently process only part of a document. Exceeding a
page/OCR budget refuses the document with an explicit code; benchmark timeouts
are a separate evaluation tool.

Env:
- ZY_V3_MAX_PAGES=0        unlimited; >0 refuses longer documents
- ZY_V3_MAX_OCR_PAGES=0    unlimited; >0 refuses when more pages need OCR
- ZY_V3_VISUAL_PAGES=12    visual scan page window; truncation forces review
"""
from __future__ import annotations

import os

from .errors import V3Error


class PageBudgetExceeded(V3Error):
    code = "page_budget_exceeded"


class OcrPageBudgetExceeded(V3Error):
    code = "ocr_page_budget_exceeded"


def _limit(name: str) -> int:
    try:
        return max(0, int(os.environ.get(name, "0") or 0))
    except ValueError:
        return 0


def max_pages() -> int:
    return _limit("ZY_V3_MAX_PAGES")


def max_ocr_pages() -> int:
    return _limit("ZY_V3_MAX_OCR_PAGES")


def check_pages(total: int) -> None:
    limit = max_pages()
    if limit and total > limit:
        raise PageBudgetExceeded(
            f"document has {total} pages > ZY_V3_MAX_PAGES={limit}; "
            "refusing rather than processing a partial document",
            code="page_budget_exceeded",
            detail={"pages": total, "limit": limit})


def check_ocr_pages(needed: int) -> None:
    limit = max_ocr_pages()
    if limit and needed > limit:
        raise OcrPageBudgetExceeded(
            f"{needed} pages need OCR > ZY_V3_MAX_OCR_PAGES={limit}; "
            "refusing rather than skipping pages",
            code="ocr_page_budget_exceeded",
            detail={"ocr_pages": needed, "limit": limit})
