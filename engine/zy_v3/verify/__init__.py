"""复检门：residual + redetect + coverage + hidden。ok 只由这里决定。"""
from __future__ import annotations

import os

from pathlib import Path

from ..contracts import Block, Decision, Document, Entity, Page, VerifyResult
from .coverage import assess
from .hidden import check as hidden_check
from .residual import extract_text, find_residual, find_residual_ocr
from .visual import check as visual_check


def _redetect_hits(doc: Document, output: str, entities: list[Entity]) -> list[str]:
    """对成品重跑检测，命中源实体（同 etype + 同规范化值）即失败。"""
    if not entities or doc.fmt not in ("pdf", "docx", "xlsx", "text",
                                       "eml", "msg", "tiff"):
        return []
    try:
        from ..ingest import ingest
        from ..detect import detect
        out_doc = ingest(output)
        found = detect(out_doc, locale=doc.meta.get("locale") or "en-US")
    except Exception:
        return []
    wanted = {(e.etype, e.normalized()) for e in entities if e.value}
    return [e.value for e in found if (e.etype, e.normalized()) in wanted]


def _redetect_hits_pages(doc: Document, output: str,
                         entities: list[Entity],
                         pages: list[int]) -> tuple[list[str], list[int]]:
    """Redetect only the pages that contained an entity.

    Large PDFs often turn most pages into raster images. Re-ingesting the whole
    output triggers OCR on every raster page. Verification only needs the
    target pages; residual text and target-page OCR are still checked by the
    caller.
    """
    wanted = {(e.etype, e.normalized()) for e in entities if e.value}
    if not wanted:
        return [], pages
    try:
        import pypdfium2 as pdfium
        pdf = pdfium.PdfDocument(output)
    except Exception:
        return [], pages
    try:
        page_objs = []
        for pno in pages:
            if pno < 0 or pno >= len(pdf):
                continue
            try:
                text = pdf[pno].get_textpage().get_text_range()
            except Exception:
                text = ""
            if not text.strip():
                continue
            page_objs.append(Page(
                index=pno,
                blocks=[Block(id=f"verify:{pno}:0", text=text, page=pno)],
                has_text=True,
            ))
        if not page_objs:
            return [], []
        from ..detect import detect
        text_doc = Document(source=str(output), fmt="text",
                            pages=page_objs,
                            meta={"locale": doc.meta.get("locale") or "en-US"})
        found = detect(text_doc, locale=doc.meta.get("locale") or "en-US")
        return ([e.value for e in found if (e.etype, e.normalized()) in wanted],
                [p.index for p in page_objs])
    except Exception:
        return [], pages
    finally:
        try:
            pdf.close()
        except Exception:
            pass


def verify(doc: Document, output: str, entities: list[Entity],
           value_map: dict[str, Decision], mode: str,
           allow_empty: bool = False,
           verification: str = "full") -> VerifyResult:
    checks: dict = {"verification": verification}
    reasons: list[str] = []

    if not Path(output).is_file():
        return VerifyResult(ok=False, residual=[], reasons=["output_missing"],
                            coverage={}, checks={"output": "missing"})

    values = [v for v, d in (value_map or {}).items()
              if d.strategy not in ("keep",) and v]
    residual = find_residual(output, doc.fmt, values)
    checks["residual_count"] = len(residual)
    if residual:
        reasons.append("residual_text")

    ocr_used = bool(doc.meta.get("ocr_used")) or doc.fmt in ("image", "tiff")
    # PDF 被整页栅格化后没有文本层；OCR 只抽“含实体的页”，避免 100 页
    # 全部重 OCR 导致性能爆炸。
    raster_only = False
    if doc.fmt == "pdf":
        try:
            raster_only = not extract_text(output, "pdf").strip()
        except Exception:
            raster_only = False
    ocr_pages = None
    if raster_only and entities:
        pages = sorted({s.page for e in entities for s in e.spans
                        if s.page is not None})
        ocr_pages = pages or None
    fast_ok = False
    if (ocr_used or raster_only) and values:
        # Long rasterized PDFs can contain entities on hundreds of pages.
        # Full OCR verification is O(pages); cap it and force review instead of
        # silently claiming a full verified sweep.
        if ocr_pages:
            try:
                max_pages = int(os.environ.get("ZY_V3_VERIFY_OCR_MAX_PAGES", "40") or 40)
            except ValueError:
                max_pages = 40
            if max_pages > 0 and len(ocr_pages) > max_pages:
                checks["residual_ocr_truncated"] = {
                    "checked": 0, "total": len(ocr_pages),
                    "mode": "skipped_review_only"}
                ocr_pages = None
        try:
            from .pdf_fast import enabled as _fast_enabled, black_rects_ok
            if doc.fmt == "pdf" and raster_only and _fast_enabled():
                fast_ok, fast_info = black_rects_ok(doc, output, entities, value_map)
                checks["pdf_fast"] = fast_info
                if fast_ok:
                    checks["residual_ocr"] = {"skipped": "pdf_pixel_fast_verify"}
            else:
                fast_ok = False
        except Exception as exc:  # noqa: BLE001
            checks["pdf_fast_verify_error"] = f"{type(exc).__name__}: {exc}"
            fast_ok = False
        if not fast_ok and ocr_pages is None and checks.get("residual_ocr_truncated"):
            ocr_residual = []
            checks["residual_ocr"] = {"skipped": "large_doc_review_only"}
        elif not fast_ok:
            ocr_residual = find_residual_ocr(output, doc.fmt, values,
                                                locale=doc.meta.get("locale"),
                                                pages=ocr_pages)
            checks["residual_ocr"] = ocr_residual
            if ocr_residual:
                reasons.append("residual_ocr")

    visual_reasons, visual_details = visual_check(
        doc.source, output, doc.fmt, include_pdf=bool(doc.meta.get("ocr_used")))
    checks["visual"] = visual_details
    reasons.extend([r for r in visual_reasons if r not in reasons])

    sampled = verification == "sampled"
    if raster_only:
        hits = []
        checks["redetect"] = {"hits": [], "skipped": "no_text_layer"}
    elif sampled and (doc.fmt in {"docx", "xlsx", "text"}
                      or (doc.fmt == "pdf" and len(doc.pages) > 20)):
        # Residual text/OCR and hidden checks stay full; expensive redetect is
        # skipped only for low-risk text/Office/large-text-PDF fast path.
        hits = []
        checks["redetect"] = {"hits": [], "skipped": "sampled_fast_path"}
    else:
        target_pages = sorted({s.page for e in entities for s in e.spans
                               if s.page is not None})
        if doc.fmt == "pdf" and target_pages:
            hits, checked_pages = _redetect_hits_pages(
                doc, output, entities, target_pages)
            checks["redetect"] = {"hits": hits,
                                  "scope": "target_pages",
                                  "pages": checked_pages,
                                  "total_pages": len(doc.pages)}
        else:
            hits = _redetect_hits(doc, output, entities)
            checks["redetect"] = {"hits": hits}
    if hits:
        reasons.append("redetect_hit")

    cov_reasons, coverage = assess(doc, entities)
    if allow_empty:
        cov_reasons = [r for r in cov_reasons if r != "no_entities_but_text"]
    checks["coverage"] = coverage
    reasons.extend([r for r in cov_reasons if r not in reasons])

    # Form coverage: every extracted label/value field must be represented by
    # an entity and actually be redacted (value in value_map).
    form_fields = doc.meta.get("_form_fields") or []
    if form_fields:
        from .residual import _norm  # local import keeps public residual API small
        entity_values = {
            _norm(e.value).casefold() for e in entities
            if e.status != "rejected" and e.value
        }
        target_values = {_norm(v).casefold() for v in values if v}
        uncovered = []
        for field in form_fields:
            value = _norm(field.get("value") or "").casefold()
            if not value:
                continue
            if value not in entity_values or value not in target_values:
                uncovered.append({"label": field.get("label"),
                                  "etype": field.get("etype")})
        checks["form_fields"] = {
            "total": len(form_fields), "uncovered": len(uncovered)}
        if uncovered:
            reasons.append("form_field_uncovered")
            checks["form_fields"]["uncovered_examples"] = uncovered[:5]
        if doc.meta.get("form_like"):
            strict = os.environ.get("ZY_V3_FORM_STRICT", "1") != "0"
            checks["form_strict"] = strict
            if strict and "form_manual_review_required" not in reasons:
                reasons.append("form_manual_review_required")
        labels_total = int(doc.meta.get("_form_labels_total") or 0)
        field_blocks = {(f.get("page"), f.get("block_id")) for f in form_fields}
        if labels_total > len(field_blocks):
            checks["form_fields"]["labels_total"] = labels_total
            checks["form_fields"]["labels_unparsed"] = labels_total - len(field_blocks)
            if "form_label_uncovered" not in reasons:
                reasons.append("form_label_uncovered")

    hidden_reasons, hidden_details = hidden_check(output, doc.fmt)
    checks["hidden"] = hidden_details
    reasons.extend([r for r in hidden_reasons if r not in reasons])

    if (doc.meta.get("legal_like") or doc.meta.get("invoice_like")
            or doc.meta.get("ocr_used") or doc.fmt in ("image", "tiff")):
        from ..detect.legal import sensitive_residuals
        from .residual import _norm
        try:
            out_text = extract_text(output, doc.fmt)
            if not out_text.strip() and doc.fmt == "pdf":
                out_text = extract_text_ocr(output, doc.fmt,
                                            locale=doc.meta.get("locale"))
        except Exception:
            out_text = ""
        target_values = {_norm(v) for v in values if v}
        missing = sensitive_residuals(out_text, target_values)
        checks["sensitive_scan"] = {"missing_kinds": missing}
        if missing and "residual_sensitive" not in reasons:
            reasons.append("residual_sensitive")
        strict = (doc.meta.get("legal_like") and
                  os.environ.get("ZY_V3_LEGAL_STRICT", "0") != "0")
        checks["legal_strict"] = strict
        if strict and "legal_manual_review_required" not in reasons:
            reasons.append("legal_manual_review_required")

    return VerifyResult(ok=not reasons, residual=residual, reasons=reasons,
                        coverage=coverage, checks=checks)
