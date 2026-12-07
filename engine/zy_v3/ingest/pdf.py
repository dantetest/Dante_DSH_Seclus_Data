"""PDF 解析：文本层（pypdfium2 字符框）+ 无文本层页 OCR（v3.2 旋转/质量/分块并行）。

契约（docs/CONTRACT.md §1/§2）：

* 逐页用 pdfium 的 textpage 取字符与字符框，按“行”切 ``Block``；
* ``rect`` = 该行所有字符框的并集，页面坐标系（原点左下、单位 pt）；
* ``Page.has_text`` = 该页能提取到非空文本；
* ``Page.image_area_ratio`` = 页面 Image XObject 覆盖面积 / 页面面积（扫描页接近 1）；
* 加密 PDF -> :class:`EncryptedDocument`；其它解析失败 -> :class:`CorruptDocument`。

v3.2 要点：

* **旋转页**：PDF 页的 ``/Rotate`` 由 :mod:`zy_v3.ocr` 在渲染前 ``set_rotation(0)`` 补偿，
  OCR 框按**未旋转**页面坐标系映射（``bbox`` 原点左下）：
  ``rect = (bbox_x0 + x/scale, bbox_y1 - y/scale, ...)``。
  ``Page.width/height``、``Block.rect`` 因此统一是未旋转页面坐标；原始 rotation 记在
  ``doc.meta["page_rotations"]``（{page: 0/90/180/270}），供 redact/verify 做同一套补偿。
* **整篇一次调度**：先扫一遍每页（几何 + 原生文本层），再把需要 OCR 的页一次性交给
  :func:`zy_v3.ocr.ocr_pdf_pages`（workers 由 ``ZY_V3_OCR_WORKERS`` 控制，默认 1）。
  串行结果与逐页调用一致。
* **质量标记**（不拒绝，pipeline/coverage 决定）：
  ``doc.meta["ocr_quality"] = {page: {"mean_score", "low_conf_ratio", "lines"}}``；
  ``mean_score < 0.6`` 或 ``low_conf_ratio > 0.3``（或该页 OCR 失败）的页进入
  ``doc.meta["ocr_low_quality_pages"]``，并置 ``review_required=True``。
* 实现细节（pypdfium2 5.x）：``FPDFText_GetUnicode`` + ``get_charbox``；pdfium 生成的换行符
  （``\\r``/``\\n``）也是字符，因此“换行字符 + 垂直重叠聚类”两重判据切行；不使用整页框。
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass

import pypdfium2 as pdfium

from zy_v3.contracts import Block, Box, Document, Page
from zy_v3.errors import CorruptDocument, EncryptedDocument

__all__ = ["parse"]

# pdfium 的“生成换行符”：GetText/GetUnicode 会插入它们，作为显式行边界。
_LINE_BREAK_CHARS = frozenset(("\r", "\n", "\u2028", "\u2029"))

_FPDF_PAGEOBJ_IMAGE = pdfium.raw.FPDF_PAGEOBJ_IMAGE
_FPDF_ERR_PASSWORD = pdfium.raw.FPDF_ERR_PASSWORD

#: 同一行的判定阈值：字符框垂直重叠 / 较矮字符框高度（排除上/下标误判时仍能保留同行）
_LINE_OVERLAP_RATIO = 0.35

#: 只有“无原生文本层 + 图像占比达到阈值”的页才做 OCR（与 v3.1 一致）
_OCR_MIN_IMAGE_RATIO = 0.2
#: OCR 渲染 DPI（与 v3.1 一致）
_OCR_DPI = 200
_FORM_OCR_DPI = 150


def _form_ocr_dpi(total_pages: int) -> int:
    # Small forms keep 150dpi for field readability; multi-page forms use
    # lower DPI to cut CPU OCR cost (labels/values remain legible at 100-120).
    if total_pages >= 8:
        return 100
    if total_pages >= 5:
        return 120
    return _FORM_OCR_DPI

# 表单页的标签可能能提取、字段值却提取不到（I-526 就是这种）；短表单强制 OCR。
_FORM_LABELS = re.compile(
    r"(family\s+name|given\s+name|middle\s+name|date\s+of\s+birth|"
    r"a-?number|receipt\s+number|street\s+number|city\s+or\s+town|"
    r"zip\s+code|social\s+security\s+number|applicant|beneficiary|"
    r"petitioner|attorney|daytime\s+telephone|e-?mail\s+address)", re.I)
_FORM_MARKERS = re.compile(
    r"(Form\s+[A-Z]-?\d+|OMB\s+No\.?|USCIS|Department\s+of\s+Homeland\s+Security)",
    re.I)


def _looks_like_form_text(text: str) -> bool:
    if not text:
        return False
    labels = {m.group(0).lower() for m in _FORM_LABELS.finditer(text)}
    return len(labels) >= 5 or (bool(_FORM_MARKERS.search(text)) and len(labels) >= 2)


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str, locale: str = "en-US") -> Document:
    """解析 PDF：优先文本层；无文本层的页做 OCR（v3.1/v3.2）。

    ``locale`` 决定 OCR 识别语言（zh-Hant/zh-TW → chinese_cht，其余 → ch）。
    """
    source = os.fspath(path)
    document = _open_document(source)
    try:
        pages, extra_meta = _parse_document(document, locale=locale)
    except BaseException:
        # 解析中途失败时释放句柄，避免 Windows 上文件锁残留。
        _close_quietly(document)
        raise

    meta = {
        "parser": "pypdfium2",
        "pdfium_version": _version_text(getattr(pdfium, "PDFIUM_INFO", None)),
        "pypdfium2_version": _version_text(getattr(pdfium, "PYPDFIUM_INFO", None)),
        "page_count": len(pages),
        # handle 说明：下游（redact/verify）可直接复用该 pdfium 句柄，用完要 close。
        "handle": "pypdfium2.PdfDocument",
        "handle_note": "Document.handle is an open pypdfium2.PdfDocument; close it when done",
    }
    meta.update(extra_meta)
    return Document(source=source, fmt="pdf", pages=pages, meta=meta, handle=document)


# ────────────────────────────── 打开 / 错误映射 ──────────────────────────────

def _open_document(source: str) -> pdfium.PdfDocument:
    try:
        return pdfium.PdfDocument(source)
    except pdfium.PdfiumError as exc:
        code = getattr(exc, "err_code", None)
        if code == _FPDF_ERR_PASSWORD:
            raise EncryptedDocument(
                "PDF is encrypted and requires a password",
                detail={"path": source, "pdfium_error": code},
            ) from exc
        raise CorruptDocument(
            "PDF could not be opened",
            detail={"path": source, "pdfium_error": code, "reason": str(exc)},
        ) from exc
    except OSError as exc:
        raise CorruptDocument(
            "PDF could not be read",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc


def _close_quietly(obj: object) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # pragma: no cover - 释放失败不应覆盖原始错误
            pass


def _version_text(info: object) -> str | None:
    if info is None:
        return None
    try:
        return str(info)
    except Exception:  # pragma: no cover - 版本对象异常不影响解析
        return None


# ────────────────────────────── 页面扫描数据 ──────────────────────────────

@dataclass
class _PageScan:
    """单页第一遍扫描结果（几何 + 原生文本层）。"""

    index: int
    width: float                # 未旋转页面宽度（pt）
    height: float               # 未旋转页面高度（pt）
    rotation: int               # /Rotate（0/90/180/270）
    bbox: Box                   # 未旋转页面视口（原点左下，MediaBox∩CropBox）
    lines: list[tuple[str, Box | None]]   # 原生文本行
    image_area_ratio: float


def _parse_document(document: pdfium.PdfDocument, *,
                    locale: str = "en-US") -> tuple[list[Page], dict]:
    """整篇解析：扫描每页 -> 一次性 OCR 需要的页 -> 构建 Block/Page 与质量元数据。"""
    total = len(document)
    from ..limits import check_pages, check_ocr_pages
    check_pages(total)
    scans = [_scan_page(document, index) for index in range(total)]

    native_text = "\n".join(
        line for scan in scans for line, _rect in scan.lines
    )
    form_hint = _looks_like_form_text(native_text)
    need_ocr = [
        scan.index for scan in scans
        if not scan.lines and scan.image_area_ratio >= _OCR_MIN_IMAGE_RATIO
    ]
    if form_hint and total <= 12:
        # Labels may be extractable while field values are not (I-526):
        # OCR every page of a short form so detection sees both.
        need_ocr = list(range(total))
    check_ocr_pages(len(need_ocr))
    ocr_results, batch_error = _run_ocr_batch(
        document, need_ocr, locale=locale,
        dpi=_form_ocr_dpi(total) if form_hint else _OCR_DPI,
        workers=1)

    pages: list[Page] = []
    ocr_pages: list[int] = []
    quality: dict[int, dict[str, float | int]] = {}
    low_quality: list[int] = []
    page_errors: dict[int, str] = {}
    rotations: dict[int, int] = {}

    for scan in scans:
        blocks = _native_blocks(scan)
        result = ocr_results.get(scan.index)
        if result is not None:
            quality[scan.index] = {
                "mean_score": float(result.mean_score),
                "low_conf_ratio": float(result.low_conf_ratio),
                "lines": len(result.lines),
            }
            if result.error:
                page_errors[scan.index] = result.error
            # 低质量只标记、不拒绝：pipeline/coverage 决定是否交付。
            if _is_low_quality_metrics(result):
                low_quality.append(scan.index)
            if result.lines:
                if form_hint:
                    # OCR includes label + values; native labels alone would
                    # duplicate/dilute field detection.
                    blocks = _ocr_blocks(scan, result)
                else:
                    blocks.extend(_ocr_blocks(scan, result))
                ocr_pages.append(scan.index)
        if scan.rotation:
            rotations[scan.index] = scan.rotation

        pages.append(
            Page(
                index=scan.index,
                width=scan.width,
                height=scan.height,
                blocks=blocks,
                has_text=any(block.text.strip() for block in blocks),
                image_area_ratio=scan.image_area_ratio,
            )
        )

    extra_meta = {
        "ocr_used": bool(ocr_pages),
        "form_like_hint": form_hint,
        "ocr_pages": sorted(ocr_pages),
        "review_required": bool(
            ocr_pages or low_quality or page_errors or batch_error
        ),
        # 质量指标（只有真正尝试过 OCR 的页才有条目）；供 pipeline/报告读取。
        "ocr_quality": quality,
        "ocr_low_quality_pages": sorted(low_quality),
        # 原始 /Rotate：rect/width/height 是未旋转坐标，下游导出需做同样的旋转补偿。
        "page_rotations": rotations,
    }
    if page_errors:
        extra_meta["ocr_errors"] = page_errors
    if batch_error:
        extra_meta["ocr_error"] = batch_error
    return pages, extra_meta


def _run_ocr_batch(
    document: pdfium.PdfDocument, page_indices: list[int], *,
    locale: str = "en-US", dpi: int = _OCR_DPI,
    workers: int = 1,
) -> tuple[dict, str | None]:
    """对需要 OCR 的页一次性调度 :func:`zy_v3.ocr.ocr_pdf_pages`。

    返回 ``(results, error)``：OCR 不可用/整批失败时 results 为空、error 非空
    （fail-closed 由 coverage 兜底；错误写进 meta 并强制 ``review_required``）。
    """
    if not page_indices:
        return {}, None
    try:
        from zy_v3 import ocr
        if not ocr.available(locale):
            return {}, None
        return ocr.ocr_pdf_pages(document, pages=page_indices,
                                 dpi=dpi, locale=locale, workers=workers), None
    except Exception as exc:  # noqa: BLE001 - OCR 失败不阻断解析（coverage fail-closed）
        return {}, f"{type(exc).__name__}: {exc}"


def _is_low_quality_metrics(result) -> bool:
    """按页级阈值判断低质量（与 :func:`zy_v3.ocr.is_low_quality` 一致）。"""
    try:
        from zy_v3 import ocr
        return bool(ocr.is_low_quality(result))
    except Exception:  # pragma: no cover - 防御：阈值不可用时按低质量处理
        return True


# ────────────────────────────── 单页扫描 ──────────────────────────────

def _scan_page(document: pdfium.PdfDocument, index: int) -> _PageScan:
    page = document[index]
    try:
        width, height, rotation, bbox = _page_geometry(page)
        image_area_ratio = _image_area_ratio(page, bbox)
        textpage = page.get_textpage()
        try:
            lines = _extract_lines(textpage)
        finally:
            _close_quietly(textpage)
    except pdfium.PdfiumError as exc:
        raise CorruptDocument(
            f"PDF page {index} could not be parsed",
            detail={"page": index, "pdfium_error": getattr(exc, "err_code", None), "reason": str(exc)},
        ) from exc
    finally:
        _close_quietly(page)
    return _PageScan(
        index=index,
        width=width,
        height=height,
        rotation=rotation,
        bbox=bbox,
        lines=lines,
        image_area_ratio=image_area_ratio,
    )


def _page_geometry(page: pdfium.PdfPage) -> tuple[float, float, int, Box]:
    """返回未旋转页面几何 ``(width, height, rotation, bbox)``。

    ``bbox`` 是渲染视口（MediaBox ∩ CropBox，原点左下），也是 pdfium 渲染位图的
    坐标原点；旋转页的 ``width/height`` 取未旋转尺寸（与原生字符框/OCR 框一致）。
    """
    try:
        rotation = int(page.get_rotation())
    except (pdfium.PdfiumError, TypeError, ValueError):  # pragma: no cover - 防御
        rotation = 0
    if rotation not in (0, 90, 180, 270):
        rotation = 0

    try:
        raw = page.get_bbox()
        bbox = tuple(float(value) for value in raw)  # type: ignore[assignment]
        if not all(math.isfinite(value) for value in bbox):
            raise ValueError("non-finite bbox")
    except (pdfium.PdfiumError, TypeError, ValueError, AttributeError):
        bbox = None  # type: ignore[assignment]

    if bbox is None or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        try:
            width, height = (float(value) for value in page.get_size())
        except (pdfium.PdfiumError, TypeError, ValueError):  # pragma: no cover - 防御
            width, height = 612.0, 792.0
        if rotation in (90, 270):
            # get_size() 对旋转页返回“显示尺寸”，换回未旋转尺寸。
            width, height = height, width
        width = max(width, 1.0)
        height = max(height, 1.0)
        return width, height, rotation, (0.0, 0.0, width, height)

    width = max(bbox[2] - bbox[0], 1.0)
    height = max(bbox[3] - bbox[1], 1.0)
    return width, height, rotation, bbox


# ────────────────────────────── Block 构建 ──────────────────────────────

def _native_blocks(scan: _PageScan) -> list[Block]:
    blocks: list[Block] = []
    for line_no, (text, rect) in enumerate(scan.lines):
        meta: dict[str, object] = {"line": line_no}
        if rect is None:
            # pdfium 无法给出字符框时仍保留文本（has_text/检测需要），但标注无坐标。
            meta["rect_missing"] = True
        blocks.append(
            Block(
                id=f"p{scan.index}:b{line_no}",
                text=text,
                page=scan.index,
                kind="text",
                rect=rect,
                meta=meta,
            )
        )
    return blocks


def _ocr_blocks(scan: _PageScan, result) -> list[Block]:
    """把 OCR 像素框映射到**未旋转**页面坐标（原点左下，pt）。"""
    scale = float(getattr(result, "scale", 0.0) or 0.0)
    if scale <= 0:
        scale = _OCR_DPI / 72.0
    bbox_x0, _bbox_y0, _bbox_x1, bbox_y1 = scan.bbox
    blocks: list[Block] = []
    for line_no, line in enumerate(result.lines):
        x0, y0, x1, y1 = (float(value) for value in line.rect)
        rect = (
            bbox_x0 + x0 / scale,
            bbox_y1 - y1 / scale,
            bbox_x0 + x1 / scale,
            bbox_y1 - y0 / scale,
        )
        word_boxes: list[dict] = []
        for word in getattr(line, "words", ()) or ():
            try:
                wx0, wy0, wx1, wy1 = (float(value) for value in word.rect)
            except (TypeError, ValueError):
                continue
            word_boxes.append({
                "start": int(word.start), "end": int(word.end),
                "rect": [
                    bbox_x0 + wx0 / scale,
                    bbox_y1 - wy1 / scale,
                    bbox_x0 + wx1 / scale,
                    bbox_y1 - wy0 / scale,
                ],
            })
        blocks.append(
            Block(
                id=f"p{scan.index}:o{line_no}",
                text=line.text,
                page=scan.index,
                kind="image_text",
                rect=rect,
                meta={"ocr": True, "score": line.score, "line": line_no,
                      "word_boxes": word_boxes},
            )
        )
    return blocks


# ────────────────────────────── 文本行提取 ──────────────────────────────

def _extract_lines(textpage: pdfium.PdfTextPage) -> list[tuple[str, Box | None]]:
    """把 textpage 的 char 序列切成 ``(行文本, 行框)``。

    - ``\\r``/``\\n`` 等生成换行符是显式行边界（不进入文本、不参与 rect）；
    - 没有换行符的 PDF 用字符框垂直重叠聚类兜底；
    - 纯空白行不产出 Block（has_text 只认非空文本）。
    """
    try:
        char_count = int(textpage.count_chars())
    except pdfium.PdfiumError:
        return []
    if char_count <= 0:
        return []

    lines: list[tuple[str, Box | None]] = []
    current: list[tuple[str, Box | None]] = []
    current_box: Box | None = None

    for index in range(char_count):
        codepoint = _char_unicode(textpage, index)
        if codepoint <= 0:
            # 无法映射 Unicode 的字符（例如缺 ToUnicode 的 CID）：不猜测文本。
            continue
        char = chr(codepoint) if not 0xD800 <= codepoint <= 0xDFFF else "\ufffd"

        if char in _LINE_BREAK_CHARS:
            _flush_line(lines, current)
            current = []
            current_box = None
            continue

        box = _char_box(textpage, index)
        if (
            box is not None
            and current_box is not None
            and current
            and not _same_line(current_box, box)
        ):
            # 兜底：pdfium 没给换行符时，用垂直重叠判断换行。
            _flush_line(lines, current)
            current = []
            current_box = None

        current.append((char, box))
        if box is not None:
            current_box = _union_box(current_box, box)

    _flush_line(lines, current)
    return lines


def _flush_line(
    lines: list[tuple[str, Box | None]],
    chars: list[tuple[str, Box | None]],
) -> None:
    if not chars:
        return
    text = "".join(char for char, _ in chars)
    if not text.strip():
        return
    boxes = [box for _, box in chars if box is not None]
    lines.append((text, _union_boxes(boxes) if boxes else None))


def _char_unicode(textpage: pdfium.PdfTextPage, index: int) -> int:
    try:
        return int(pdfium.raw.FPDFText_GetUnicode(textpage, index))
    except pdfium.PdfiumError:  # pragma: no cover - 单字符异常按不可见处理
        return 0


def _char_box(textpage: pdfium.PdfTextPage, index: int) -> Box | None:
    try:
        left, bottom, right, top = (float(v) for v in textpage.get_charbox(index))
    except (pdfium.PdfiumError, TypeError, ValueError):  # pragma: no cover
        return None
    if not all(math.isfinite(v) for v in (left, bottom, right, top)):
        return None
    return (left, bottom, right, top)


def _same_line(first: Box, second: Box) -> bool:
    """两个字符框是否属于同一视觉行（垂直重叠比例判据）。"""
    first_height = first[3] - first[1]
    second_height = second[3] - second[1]
    if first_height <= 0.0 or second_height <= 0.0:
        # 退化框（例如空格常是零高度）：用中心线距离兜底。
        first_center = (first[1] + first[3]) / 2.0
        second_center = (second[1] + second[3]) / 2.0
        limit = max(2.0, 0.5 * max(first_height, second_height))
        return abs(first_center - second_center) <= limit
    overlap = min(first[3], second[3]) - max(first[1], second[1])
    if overlap <= 0.0:
        return False
    return overlap / min(first_height, second_height) >= _LINE_OVERLAP_RATIO


def _union_box(first: Box | None, second: Box) -> Box:
    if first is None:
        return second
    return (
        min(first[0], second[0]),
        min(first[1], second[1]),
        max(first[2], second[2]),
        max(first[3], second[3]),
    )


def _union_boxes(boxes: list[Box]) -> Box:
    rect = boxes[0]
    for box in boxes[1:]:
        rect = _union_box(rect, box)
    return rect


# ────────────────────────────── 图像面积 ──────────────────────────────

def _image_area_ratio(page: pdfium.PdfPage, bbox: Box) -> float:
    """Image XObject 覆盖面积 / 页面视口面积，截断到 ``[0, 1]``。

    说明：用 pageobject 的轴对齐 bounds 面积近似（旋转/镜像图片会略微高估）；
    扫描件（整页一张图）会接近 1，纯文本 PDF 为 0。无坐标信息时按 0 处理。
    """
    page_left, page_bottom, page_right, page_top = bbox
    page_width = page_right - page_left
    page_height = page_top - page_bottom
    if page_width <= 0.0 or page_height <= 0.0:
        return 0.0
    page_area = page_width * page_height
    covered = 0.0
    try:
        for obj in page.get_objects(filter=[_FPDF_PAGEOBJ_IMAGE]):
            if not isinstance(obj, pdfium.PdfImage):
                continue
            try:
                left, bottom, right, top = (float(v) for v in obj.get_bounds())
            except (pdfium.PdfiumError, RuntimeError, TypeError, ValueError):
                continue
            if not all(math.isfinite(v) for v in (left, bottom, right, top)):
                continue
            covered_width = max(0.0, min(right, page_right) - max(left, page_left))
            covered_height = max(0.0, min(top, page_top) - max(bottom, page_bottom))
            covered += covered_width * covered_height
    except pdfium.PdfiumError:  # pragma: no cover - 取不到对象列表时按 0
        return 0.0
    return max(0.0, min(1.0, covered / page_area))
