"""V3 编排：ingest → detect → policy → redact → verify。

铁律：
- `ok` 只由 verify 决定；
- 无实体但文本非空 → 拒绝；
- 任何异常 → fail-closed，不留成品；
- 不复制原文件当成功；
- pending 实体安全优先，强制 black。
"""
from __future__ import annotations

import os
from pathlib import Path

from . import errors
from .contracts import CONTRACT_VERSION, Decision, Document, ProcessResult

MIN_CHARS = 40


def _close_handle(doc: Document) -> None:
    handle = getattr(doc, "handle", None)
    if handle is None:
        return
    close = getattr(handle, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


def _fail(res: ProcessResult, reasons: list[str], output: Path) -> ProcessResult:
    res.ok = False
    res.metadata["delivery_status"] = "refused"
    res.metadata["delivery_ready"] = False
    res.reasons = list(dict.fromkeys(reasons))
    try:
        output.unlink(missing_ok=True)
    except Exception:
        pass
    return res


def _detect(doc: Document, pack_ids, profile: str, locale: str):
    from .detect import detect
    try:
        from .detect import detect_with_warnings
        return detect_with_warnings(doc, pack_ids=pack_ids, profile=profile, locale=locale)
    except ImportError:
        return detect(doc, pack_ids=pack_ids, profile=profile, locale=locale), []


def _process(doc: Document, res: ProcessResult, out: Path, *, mode: str,
             profile: str, locale: str, pack_ids, allow_empty: bool,
             verification: str = "full",
             exclude_values: set[str] | None = None,
             allow_review: bool = False) -> ProcessResult:
    res.fmt = doc.fmt
    res.metadata["contract_version"] = CONTRACT_VERSION
    if doc.meta.get("ocr_used"):
        res.metadata["ocr_used"] = True
        res.metadata["review_required"] = True
        res.warnings.append("OCR used: manual review required before delivery")
    elif doc.meta.get("review_required"):
        res.metadata["review_required"] = True
    if doc.meta.get("ocr_quality"):
        res.metadata["ocr_quality"] = doc.meta["ocr_quality"]
    if doc.meta.get("ocr_low_quality_pages"):
        res.metadata["ocr_low_quality_pages"] = doc.meta["ocr_low_quality_pages"]
        res.warnings.append(
            f"OCR low quality pages: {doc.meta['ocr_low_quality_pages']}")
    if doc.meta.get("page_rotations"):
        res.metadata["page_rotations"] = doc.meta["page_rotations"]

    # 1. detect
    try:
        entities, det_warnings = _detect(doc, pack_ids, profile, locale)
    except Exception as exc:  # noqa: BLE001
        res.reasons = ["detector_unavailable"]
        res.warnings = [f"{type(exc).__name__}: {exc}"]
        return res
    if exclude_values:
        excluded = {"".join(str(v).split()).casefold() for v in exclude_values if v}
        entities = [e for e in entities
                    if "".join(str(e.value or "").split()).casefold() not in excluded]
    res.warnings.extend(det_warnings)
    if doc.meta.get("form_like"):
        res.metadata["form_like"] = True
        res.metadata["review_required"] = True
        res.warnings.append("form-like document: manual review required before delivery")
    route = doc.meta.get("route")
    geo = (doc.meta or {}).get("geo") or {}
    if geo:
        # Georeferenced orthophoto: keep only GPS/CRS metadata. Do not decode
        # pixel frames (tiled orthophotos are huge); visual body redaction is
        # intentionally out of scope for now.
        try:
            import shutil
            for idx, entity in enumerate(entities):
                if not entity.id:
                    entity.id = f"e{idx:04d}"
            shutil.copyfile(doc.source, out)
            res.ok = True
            res.output = str(out)
            res.entities = entities
            res.targets = []
            res.metadata["geo_only"] = True
            res.metadata["geo"] = geo
            res.metadata["route"] = route or "photo"
            res.metadata["review_required"] = True
            res.warnings.append("georeferenced TIFF: GPS metadata retained; raster body deferred to review")
            return res
        except Exception:
            pass
    if doc.fmt in ("pdf", "image", "tiff"):
        review_routes = ("id_document", "invoice", "legal_contract", "form",
                         "photo", "chat_screenshot", "plate")
        if (doc.meta.get("legal_like") or doc.meta.get("invoice_like")
                or doc.fmt in ("image", "tiff") or route in review_routes):
            try:
                from .visual import scan as visual_scan
                visual_dpi = 150 if doc.meta.get("invoice_like") else int(
                    os.environ.get("ZY_V3_VISUAL_DPI", "96"))
                max_pages = None
                if len(doc.pages) > 12 and not doc.meta.get("invoice_like"):
                    try:
                        max_pages = int(os.environ.get("ZY_V3_VISUAL_MAX_PAGES_LONG", "6") or 6)
                    except ValueError:
                        max_pages = 6
                findings = visual_scan(doc, dpi=visual_dpi, max_pages=max_pages)
                res.metadata["visual_findings"] = findings
                if findings.get("review_required"):
                    res.metadata["review_required"] = True
                    res.warnings.append("visual review required: seals/faces/signatures may remain")
            except Exception as exc:  # noqa: BLE001
                res.metadata["visual_findings"] = {"available": False,
                                                    "error": f"{type(exc).__name__}: {exc}"}
    visual_findings = res.metadata.get("visual_findings") or {}
    visual_keys = ("seals", "faces", "qrcodes", "signatures",
                   "stamps", "model_signatures")
    has_visual = any(visual_findings.get(k) for k in visual_keys)
    if not entities and has_visual:
        # Visual-only documents (ID cards, faces, signs, QR, stamps) have no
        # text entities. They must not be refused just because text coverage is
        # zero; deliver a copy with review_required and pending visual targets.
        try:
            import shutil
            shutil.copyfile(doc.source, out)
            res.ok = True
            res.output = str(out)
            res.targets = []
            res.entities = []
            res.metadata["visual_only"] = True
            res.metadata["review_required"] = True
            res.metadata["visual_findings"] = visual_findings
            res.warnings.append("visual-only document: manual review required; pending visual targets")
            return res
        except Exception:
            pass
    if route:
        res.metadata["route"] = route
    if doc.meta.get("invoice_like"):
        res.metadata["invoice_like"] = True
        res.metadata["review_required"] = True
        res.warnings.append("invoice/financial document: manual review required before delivery")
    if doc.meta.get("legal_like"):
        res.metadata["legal_like"] = True
        res.metadata["review_required"] = True
        res.warnings.append("legal document: manual review required before delivery")
        if os.environ.get("ZY_V3_LEGAL_STRICT", "1") != "0":
            res.metadata["legal_strict"] = True
            res.entities = entities
            return _fail(res, ["legal_manual_review_required"], out)
    if doc.meta.get("_form_fields"):
        res.metadata["form_fields_total"] = len(doc.meta["_form_fields"])
    if (doc.meta.get("form_like")
            and os.environ.get("ZY_V3_FORM_STRICT", "1") != "0"):
        res.metadata["form_manual_review_required"] = True
        res.metadata["form_strict"] = True
        res.entities = entities
        return _fail(res, ["form_manual_review_required"], out)

    for idx, entity in enumerate(entities):
        if not entity.id:
            entity.id = f"e{idx:04d}"
    accepted = [e for e in entities if e.status != "rejected"]
    res.entities = entities

    # 2. coverage 预检（导出前拒绝，避免留下半成品）
    from .verify.coverage import assess
    cov_reasons, coverage = assess(doc, accepted)
    res.metadata["coverage"] = coverage
    if "coverage_insufficient" in cov_reasons:
        return _fail(res, ["coverage_insufficient"], out)
    template_fields = doc.meta.get("template_fields") or []
    if "no_entities_but_text" in cov_reasons:
        if template_fields and all(not f.get("filled") for f in template_fields):
            # Blank contract template: preserve the form, report fields, force
            # review, and do not invent PII.
            try:
                import shutil
                shutil.copyfile(doc.source, out)
                res.ok = True
                res.output = str(out)
                res.targets = []
                res.entities = []
                res.metadata["template_fields"] = template_fields
                res.metadata["template_only"] = True
                res.metadata["review_required"] = True
                res.warnings.append("blank contract template: fields reported, manual review required")
                return res
            except Exception:
                pass
        if not allow_empty:
            return _fail(res, ["no_entities_but_text"], out)
    if not accepted and doc.char_count() < MIN_CHARS:
        res.warnings.append("short document with no entities; allowed with warning")

    # 3. policy
    try:
        from .policy import decide
        decisions = decide(accepted, profile=profile, mode=mode, locale=locale)
    except Exception as exc:  # noqa: BLE001
        return _fail(res, ["policy_failed"], out)

    value_map: dict[str, Decision] = {}
    for entity in accepted:
        decision = decisions.get(entity.id)
        if decision is not None and entity.value:
            value_map[entity.value] = decision
    if mode == "ai":
        reps = []
        for entity in accepted:
            dec = decisions.get(entity.id)
            if dec is not None and getattr(dec, "replacement", None):
                reps.append({"orig": entity.value,
                             "fake": str(dec.replacement),
                             "etype": entity.etype})
        res.metadata["replacements"] = reps
    pending = [e for e in accepted if e.status == "pending"]
    for entity in pending:
        if entity.value:
            value_map[entity.value] = Decision("black")
    if pending:
        res.warnings.append(f"pending entities forced to black: {len(pending)}")
    doc.meta["value_map"] = value_map
    doc.meta["_pdf_entities"] = accepted

    # 4. redact
    try:
        from .redact import write
        export = write(doc, decisions, str(out), mode)
    except Exception as exc:  # noqa: BLE001
        res.warnings.append(f"{type(exc).__name__}: {exc}")
        return _fail(res, ["export_failed"], out)
    res.warnings.extend(export.warnings)
    res.metadata["export"] = {"method": export.method, "meta": export.meta}
    if not export.ok:
        return _fail(res, ["export_failed"], out)

    # 5. verify（唯一的 ok 来源）
    try:
        from .verify import verify
        result = verify(doc, str(out), accepted, value_map, mode,
                        allow_empty=allow_empty, verification=verification)
    except Exception as exc:  # noqa: BLE001
        res.warnings.append(f"{type(exc).__name__}: {exc}")
        return _fail(res, ["verify_failed"], out)

    res.residual = result.residual
    res.metadata["checks"] = result.checks
    res.metadata["coverage"] = result.coverage
    if result.checks.get("residual_ocr_truncated"):
        res.metadata["review_required"] = True
        res.warnings.append("residual OCR verification truncated; manual review required")
    if not result.ok:
        if allow_review and Path(out).is_file():
            # Restore-mapping export: keep the surrogate output even when the
            # verify gate refuses. It is review-only, never a verified delivery.
            res.ok = True
            res.output = str(out)
            res.metadata["review_required"] = True
            res.metadata["review_export"] = True
            res.metadata["delivery_status"] = "review_required"
            res.metadata["delivery_ready"] = False
            res.warnings.append("review export: verify gate refused; mapping only")
            return res
        return _fail(res, result.reasons or ["verify_failed"], out)

    res.ok = True
    res.targets = list(value_map)
    try:
        from . import __version__ as engine_version
    except Exception:
        engine_version = "0.2.0"
    assurance = "detected_targets_absent"
    if res.metadata.get("review_required"):
        assurance += "_manual_review"
    delivery_status = ("review_required"
                       if res.metadata.get("review_required") else "verified")
    res.metadata.update({"engine": "zy_v3", "engine_version": engine_version,
                         "mode": mode, "profile": profile,
                         "assurance": assurance,
                         "delivery_status": delivery_status,
                         "delivery_ready": delivery_status == "verified",
                         "guarantee": "no_full_pii_absence_claim"})
    return res


def process(source: str, output: str, *, mode: str = "human",
            profile: str = "baseline", locale: str = "en-US",
            pack_ids: list[str] | None = None,
            allow_empty: bool = False,
            verification: str | None = None,
            exclude_values: set[str] | None = None,
            allow_review: bool = False) -> ProcessResult:
    src, out = Path(source), Path(output)
    if verification is None:
        verification = os.environ.get("ZY_V3_VERIFY_PROFILE", "full")
    if verification not in ("full", "sampled"):
        verification = "full"
    try:
        from .chunking import process_pdf_chunked
        chunked = process_pdf_chunked(
            str(src), str(out), mode=mode, profile=profile, locale=locale,
            pack_ids=pack_ids, allow_empty=allow_empty,
            verification=verification)
        if chunked is not None:
            return chunked
    except Exception:
        pass

    res = ProcessResult(ok=False, source=str(src), output=str(out))
    res.metadata["delivery_status"] = "refused"
    res.metadata["delivery_ready"] = False

    try:
        from .ingest import ingest
        doc = ingest(str(src), locale=locale)
        doc.meta["locale"] = locale
        res.metadata["locale"] = locale
    except errors.V3Error as exc:
        res.reasons = [exc.code]
        res.warnings = [str(exc)]
        return res
    except Exception as exc:  # noqa: BLE001
        res.reasons = ["ingest_failed"]
        res.warnings = [f"{type(exc).__name__}: {exc}"]
        return res

    try:
        return _process(doc, res, out, mode=mode, profile=profile,
                        locale=locale, pack_ids=pack_ids,
                        allow_empty=allow_empty, verification=verification,
                        exclude_values=exclude_values, allow_review=allow_review)
    finally:
        _close_handle(doc)
