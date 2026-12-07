"""PDF 扫描件像素重写（V3.0，redact-x）。

安全模型（CONTRACT §4 / §6）：
- 整页 200–300 dpi 渲染成位图，在**像素**上把命中的 rect 烧黑；
- 用 pikepdf 生成**全新** PDF：每页只有一张新 JPEG 图像 + 一条 `Do` 内容流，
  绝不复制源页面的内容流 / 字体 / 原图 XObject（源图像 SHA-256 不可能出现在成品里）；
- 成品没有文本层（原文本层随栅格化消失）；
- 一条都没烧成功 → `ok=False, method="no-op"`，不写文件、绝不复制源文件。

坐标约定：`Span.rect` 是 PDF 页面坐标（原点左下，单位 pt）；渲染出的位图原点左上，
所以像素坐标 `x = x * sx`，`y_top = H - y1 * sy`，`y_bottom = H - y0 * sy`。

决策输入约定（与 lead 对齐）：
- 优先 `doc.meta["value_map"]`（{原值: Decision}，pipeline 已整理好）；
- 没有则把第二个参数 `decisions` 当作 {原值: Decision}（兼容直接传 value_map）；
- `strategy == "keep"` 的实体不处理。
"""
from __future__ import annotations

import io
from contextlib import suppress
from pathlib import Path

from ..contracts import Document, Decision, ExportResult

DPI = 200                 # 200–300 dpi 区间内：扫描件可读性与体积平衡
JPEG_QUALITY = 90
_METHOD = "pdf-scan-raster"


# ────────────────────────────── 决策解析 ──────────────────────────────

def _resolve_value_map(doc: Document, decisions: dict[str, Decision] | None) -> dict[str, Decision]:
    """返回 {原值: Decision}；优先 doc.meta["value_map"]，否则兼容直接传 value->Decision。"""
    meta = getattr(doc, "meta", None) or {}
    vmap = meta.get("value_map") or {}
    if vmap:
        return {str(k): v for k, v in vmap.items()
                if k and getattr(v, "strategy", "black") != "keep"}
    out: dict[str, Decision] = {}
    for key, dec in (decisions or {}).items():
        if not key or dec is None:
            continue
        if isinstance(dec, Decision) and dec.strategy == "keep":
            continue
        out[str(key)] = dec
    return out


def _active_targets(vmap: dict[str, Decision]) -> list[str]:
    return [v for v, d in vmap.items() if v and getattr(d, "strategy", "black") != "keep"]


# ────────────────────────────── 定位 rect ──────────────────────────────

def _entities(doc: Document) -> list:
    meta = getattr(doc, "meta", None) or {}
    for key in ("_pdf_entities", "_scan_entities", "entities"):
        ents = meta.get(key) or []
        if ents:
            return list(ents)
    return []


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _as_rect(raw) -> tuple[float, float, float, float] | None:
    if raw is None:
        return None
    try:
        x0, y0, x1, y1 = (float(v) for v in raw)
    except (TypeError, ValueError):
        return None
    x0, x1 = min(x0, x1), max(x0, x1)
    y0, y1 = min(y0, y1), max(y0, y1)
    if x1 - x0 < 0.1 or y1 - y0 < 0.1:
        return None
    return (x0, y0, x1, y1)


def _collect_rects(doc: Document, targets: list[str]):
    """返回 (rects_by_page, located_values, warnings)。

    located_values：在源文档几何里**找到**位置的实体值集合；未找到的要进 warnings。
    """
    rects_by_page: dict[int, list[tuple[float, float, float, float]]] = {}
    located: set[str] = set()
    warnings: list[str] = []
    value_set = set(targets)

    blocks_by_id = {}
    page_no_by_id: dict[str, int] = {}
    for page in doc.pages:
        for blk in page.blocks:
            blocks_by_id[blk.id] = blk
            page_no_by_id[blk.id] = page.index

    def add(page_no: int, raw_rect, value: str) -> bool:
        rect = _as_rect(raw_rect)
        if rect is None or value not in value_set:
            return False
        try:
            pno = int(page_no)
        except (TypeError, ValueError):
            return False
        rects_by_page.setdefault(pno, []).append(rect)
        located.add(value)
        return True

    # 1) Entity span 的精确 rect（lead 约定 doc.meta["_pdf_entities"]）
    for ent in _entities(doc):
        value = _get(ent, "value")
        if value is None:
            continue
        value = str(value)
        if value not in value_set:
            continue
        for span in _get(ent, "spans", []) or []:
            page_no = _get(span, "page", 0) or 0
            rect = _get(span, "rect", None)
            if add(page_no, rect, value):
                continue
            block_id = _get(span, "block_id", None)
            blk = blocks_by_id.get(block_id)
            if blk is not None and add(page_no_by_id.get(block_id, blk.page), blk.rect, value):
                warnings.append(f"page {blk.page}: coarse block rect used for {value!r}")
            else:
                warnings.append(f"value {value!r}: span has no locatable rect")

    # 2) Block 级兜底：文本里含目标值且 block 有 rect（无实体几何时）
    for page in doc.pages:
        for blk in page.blocks:
            if not blk.rect:
                continue
            for value in targets:
                if value in located:
                    continue
                if value and value in (blk.text or ""):
                    if add(page.index, blk.rect, value):
                        warnings.append(f"page {page.index}: block-level rect used for {value!r}")

    for value in targets:
        if value not in located:
            warnings.append(f"value {value!r}: no rect found on any page; not burned")
    return rects_by_page, located, warnings


# ────────────────────────────── 渲染 / 烧黑 / 新 PDF ──────────────────────────────

def _burn_and_collect(pdfium_doc, rects_by_page: dict, warnings: list[str]):
    """逐页渲染 + 烧黑；返回 (new_pdf_images, pages_count, boxes_drawn, page_sizes)。"""
    import pikepdf
    from PIL import ImageDraw

    newpdf = pikepdf.new()
    infos: list[dict] = []
    boxes = 0
    try:
        total = len(pdfium_doc)
        extra = [p for p in rects_by_page if p < 0 or p >= total]
        for pno in extra:
            warnings.append(f"page {pno}: rect outside document (page count={total}); ignored")
        for pno in range(total):
            page = pdfium_doc[pno]
            try:
                rotation = page.get_rotation()
                page.set_rotation(0)
                width_pt, height_pt = page.get_size()
                width_pt = float(width_pt)
                height_pt = float(height_pt)
                scale = DPI / 72.0
                bitmap = page.render(scale=scale)
                try:
                    img = bitmap.to_pil().convert("RGB")
                finally:
                    with suppress(Exception):
                        bitmap.close()
            finally:
                with suppress(Exception):
                    page.set_rotation(rotation)
                with suppress(Exception):
                    page.close()

            w_px, h_px = img.size
            if width_pt <= 0 or height_pt <= 0 or w_px <= 0 or h_px <= 0:
                warnings.append(f"page {pno}: empty page geometry; skipped")
                continue
            sx = w_px / width_pt
            sy = h_px / height_pt
            draw = ImageDraw.Draw(img)
            for x0, y0, x1, y1 in rects_by_page.get(pno, []):
                left = max(0.0, min(float(w_px), x0 * sx))
                right = max(0.0, min(float(w_px), x1 * sx))
                top = max(0.0, min(float(h_px), h_px - y1 * sy))      # 原点左下 -> 左上
                bottom = max(0.0, min(float(h_px), h_px - y0 * sy))
                if right - left < 1.0 or bottom - top < 1.0:
                    continue
                draw.rectangle([left, top, right, bottom], fill=(0, 0, 0))
                boxes += 1

            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=JPEG_QUALITY)
            jpeg_bytes = buf.getvalue()

            image_stream = newpdf.make_stream(jpeg_bytes)
            image_stream.Type = pikepdf.Name("/XObject")
            image_stream.Subtype = pikepdf.Name("/Image")
            image_stream.Width = w_px
            image_stream.Height = h_px
            image_stream.ColorSpace = pikepdf.Name("/DeviceRGB")
            image_stream.BitsPerComponent = 8
            image_stream.Filter = pikepdf.Name("/DCTDecode")

            content = newpdf.make_stream(
                f"q {width_pt:.4f} 0 0 {height_pt:.4f} 0 0 cm /Im0 Do Q".encode("ascii"))
            page_dict = pikepdf.Dictionary(
                Type=pikepdf.Name("/Page"),
                MediaBox=[0, 0, width_pt, height_pt],
                Resources=pikepdf.Dictionary(
                    XObject=pikepdf.Dictionary(Im0=image_stream),
                ),
                Contents=content,
            )
            newpdf.pages.append(pikepdf.Page(page_dict))
            infos.append({"page": pno, "width": width_pt, "height": height_pt,
                          "px": [w_px, h_px]})
            with suppress(Exception):
                img.close()
        return newpdf, infos, boxes
    except BaseException:
        with suppress(Exception):
            newpdf.close()
        raise


def _validate_raster_output(path: Path, expected_pages: int) -> str | None:
    """成品复检：pdfium 能打开、页数一致、文本层为空（扫描件栅格化后不应有文本）。"""
    try:
        import pypdfium2 as pdfium

        doc = pdfium.PdfDocument(str(path))
    except Exception as exc:  # noqa: BLE001
        return f"cannot reopen output: {exc}"
    try:
        if len(doc) != expected_pages:
            return f"page count mismatch: expected {expected_pages}, got {len(doc)}"
        for i in range(len(doc)):
            page = doc[i]
            try:
                if page.get_textpage().get_text_range().strip():
                    return f"page {i} still exposes a text layer"
            finally:
                with suppress(Exception):
                    page.close()
    except Exception as exc:  # noqa: BLE001
        return f"output validation failed: {exc}"
    finally:
        with suppress(Exception):
            doc.close()
    return None


# ────────────────────────────── 入口 ──────────────────────────────

def write(doc: Document, decisions: dict[str, Decision], output: str, mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    warnings: list[str] = []
    if fmt != "pdf":
        return ExportResult(ok=False, output=str(out), method="unsupported",
                            warnings=[f"pdf_scan cannot export fmt={fmt!r}"],
                            meta={"reason": "unsupported_format"})
    if mode not in ("human", "ai"):
        warnings.append(f"unknown mode {mode!r}; treating as human")
        mode = "human"
    if mode == "ai":
        # v3.0 不做扫描件换名：ai 一律按 human 的像素黑块处理（安全优先）。
        warnings.append("scan pdf: ai mode renders pixel black boxes (human behavior) in v3.0")

    vmap = _resolve_value_map(doc, decisions)
    targets = _active_targets(vmap)
    if not targets:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=["scan pdf: no redactable decisions (all keep/empty)"],
                            meta={"reason": "no_targets", "hits": 0})

    src = getattr(doc, "source", None)
    if not src or not Path(str(src)).exists():
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=[f"scan pdf: source not found: {src!r}"],
                            meta={"error": "source_missing"})

    rects_by_page, located, locate_warnings = _collect_rects(doc, targets)
    warnings.extend(locate_warnings)
    missing = [t for t in targets if t not in located]
    if not located:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["scan pdf: no value located; nothing to burn"],
                            meta={"reason": "nothing_located", "hits": 0,
                                  "targets": len(targets), "missing": missing})

    try:
        import pypdfium2 as pdfium
        pdfium_doc = pdfium.PdfDocument(str(src))
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=warnings + [f"scan pdf: open failed: {exc}"],
                            meta={"error": "open_failed"})

    newpdf = None
    try:
        newpdf, infos, boxes = _burn_and_collect(pdfium_doc, rects_by_page, warnings)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=warnings + [f"scan pdf: rasterize failed: {exc}"],
                            meta={"error": "rasterize_failed"})
    finally:
        with suppress(Exception):
            pdfium_doc.close()

    if boxes <= 0:
        with suppress(Exception):
            newpdf.close()
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["scan pdf: located but no box covered in pixels"],
                            meta={"reason": "nothing_burned", "hits": 0,
                                  "targets": len(targets), "missing": missing})

    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        newpdf.save(str(out), compress_streams=True)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=warnings + [f"scan pdf: save failed: {exc}"],
                            meta={"error": "save_failed"})
    finally:
        with suppress(Exception):
            newpdf.close()

    if not out.exists() or out.stat().st_size <= 0:
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=warnings + ["scan pdf: output missing after save"],
                            meta={"error": "save_failed"})

    validation_error = _validate_raster_output(out, len(infos))
    if validation_error:
        with suppress(Exception):
            out.unlink()
        return ExportResult(ok=False, output=str(out), method=_METHOD,
                            warnings=warnings + [f"scan pdf: {validation_error}"],
                            meta={"error": "output_validation_failed"})

    return ExportResult(
        ok=True, output=str(out), method=_METHOD,
        warnings=warnings,
        meta={"hits": boxes, "targets": len(targets), "pages": len(infos),
              "dpi": DPI, "missing": missing, "mode": mode,
              "page_sizes": infos},
    )
