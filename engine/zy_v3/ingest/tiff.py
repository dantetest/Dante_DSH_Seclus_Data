"""TIFF（多帧）输入：Pillow 解帧 + OCR → 每帧一个 Page。

契约（``docs/CONTRACT.md`` §1/§2 的 v3.2 扩展）：

* ``Document.fmt = "tiff"``；``Page.index = 帧号``（0 基），``Page.width/height`` 为
  **该帧像素尺寸**，``image_area_ratio = 1.0``（整页都是图像）；
* OCR 文本 Block：``id = "p<frame>:b<n>"``、``kind="image_text"``、``rect`` 为
  **该帧像素坐标**（原点左上）——与 :mod:`zy_v3.ingest.image` 的约定一致，
  detect 对 ``image_text`` 块整行返回 Block 框，redact 整行烧黑；
* ``meta`` 记录 ``frames``、``compression``（首帧）、``frame_compressions``、
  ``ocr_pages``、``ocr_used``、``review_required=True``（OCR 文档必须人工复核）；
* 某帧 OCR 失败不阻断其它帧解析，但记 ``ocr_failed_frames`` / ``frames_without_text``：
  下游 coverage/verify 必须据此 fail-closed，不能因为“别的帧有字”就放行。

禁止：不做版面推断、不读像素之外的信息、不联网；损坏 TIFF 抛 ``CorruptDocument``。
"""
from __future__ import annotations

import os

from ..contracts import Block, Document, Page
from ..errors import CorruptDocument

__all__ = ["parse"]

#: 压缩方式在 Pillow 里以字符串挂在 ``frame.info["compression"]`` 上。
_UNKNOWN_COMPRESSION = "unknown"




def _geo_document(source: str) -> Document | None:
    """Metadata-only TIFF for georeferenced orthophotos.

    Large tiled orthophotos often cannot be decoded frame-by-frame by Pillow.
    V3 currently keeps only the GPS/CRS metadata for these files; raster
    redaction of the image body is intentionally out of scope.
    """
    try:
        import tifffile
        with tifffile.TiffFile(source) as tf:
            page = tf.pages[0]
            tags = page.tags
            if "ModelTiepointTag" not in tags or "ModelPixelScaleTag" not in tags:
                return None
            tie = list(tags["ModelTiepointTag"].value or [])
            scale = list(tags["ModelPixelScaleTag"].value or [])
            if len(tie) < 6 or len(scale) < 2:
                return None
            height, width = int(page.shape[0]), int(page.shape[1])
            i, j, _k, x, y, _z = tie[:6]
            sx, sy = float(scale[0]), float(scale[1])
            x0, y1 = float(x) - float(i) * sx, float(y) + float(j) * sy
            x1, y0 = x0 + width * sx, y1 - height * sy
            crs = ""
            if "GeoAsciiParamsTag" in tags:
                raw = tags["GeoAsciiParamsTag"].value
                crs = str(raw).replace("|", " ").strip()
            value = f"CRS={crs or 'unknown'}; bbox=({x0:.6f},{y0:.6f},{x1:.6f},{y1:.6f})"
            page_obj = Page(index=0, width=float(width), height=float(height),
                            blocks=[], has_text=False, image_area_ratio=1.0)
            meta = {
                "parser": "tifffile+geo-metadata",
                "frames": 1,
                "geo": {"crs": crs, "tiepoint": tie, "scale": scale,
                        "bbox": [x0, y0, x1, y1], "value": value},
                "ocr_used": False,
                "review_required": True,
                "image_size": [width, height],
                "handle": None,
            }
            return Document(source=source, fmt="tiff", pages=[page_obj],
                            meta=meta, handle=None)
    except Exception:
        return None


def parse(path: str, locale: str = "en-US") -> Document:
    """解析 TIFF（可多帧），返回 ``fmt="tiff"`` 的 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    geo_doc = _geo_document(source)
    if geo_doc is not None:
        return geo_doc
    try:
        from PIL import Image  # noqa: F401 - 延迟导入，Pillow 较重
    except ImportError as exc:  # pragma: no cover - 基础依赖必须存在
        raise CorruptDocument(
            "Pillow is not available; TIFF cannot be parsed",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc

    try:
        with Image.open(source) as img:
            frame_count = _frame_count(img)
            if frame_count <= 0:
                raise CorruptDocument(
                    "tiff has no frames", detail={"path": source}
                )
            pages: list[Page] = []
            compressions: list[str] = []
            modes: list[str] = []
            sizes: list[list[int]] = []
            ocr_pages: list[int] = []
            ocr_failed_frames: list[int] = []
            ocr_errors: list[str] = []
            frames_without_text: list[int] = []
            review_required = True

            for index in range(frame_count):
                img.seek(index)
                frame = img.copy()
                width, height = frame.size
                sizes.append([int(width), int(height)])
                modes.append(str(frame.mode))
                compressions.append(_compression_of(frame))
                blocks, ocr_used, ocr_failed, ocr_error = _ocr_frame(frame, index, locale)
                if ocr_failed:
                    ocr_failed_frames.append(index)
                    ocr_errors.append(f"frame {index}: {ocr_error}")
                if ocr_used:
                    ocr_pages.append(index)
                page = Page(
                    index=index,
                    width=float(width),
                    height=float(height),
                    blocks=blocks,
                    has_text=any(block.text.strip() for block in blocks),
                    image_area_ratio=1.0,
                )
                if not page.has_text:
                    frames_without_text.append(index)
                pages.append(page)
    except CorruptDocument:
        raise
    except Exception as exc:  # noqa: BLE001 - 任何解帧失败 → CorruptDocument
        raise CorruptDocument(
            "tiff could not be parsed",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc

    if not pages:  # pragma: no cover - frame_count>0 已保证
        raise CorruptDocument("tiff has no pages", detail={"path": source})

    meta = {
        "parser": "pillow+rapidocr",
        "frames": len(pages),
        "compression": compressions[0] if compressions else _UNKNOWN_COMPRESSION,
        "frame_compressions": compressions,
        "ocr_used": bool(ocr_pages),
        "ocr_pages": ocr_pages,
        "ocr_failed_frames": ocr_failed_frames,
        "ocr_errors": ocr_errors,
        "frames_without_text": frames_without_text,
        "review_required": review_required,
        "image_size": sizes[0] if sizes else [0, 0],
        "frame_sizes": sizes,
        "frame_modes": modes,
        "handle": None,
    }
    return Document(source=source, fmt="tiff", pages=pages, meta=meta, handle=None)


# ────────────────────────────── 帧 / OCR ──────────────────────────────

def _frame_count(img) -> int:
    try:
        return int(getattr(img, "n_frames", 1) or 1)
    except Exception:  # noqa: BLE001
        return 1


def _compression_of(frame) -> str:
    try:
        info = getattr(frame, "info", None) or {}
    except Exception:  # noqa: BLE001
        info = {}
    value = info.get("compression")
    if not value:
        return _UNKNOWN_COMPRESSION
    return str(value)


def _ocr_frame(frame, index: int, locale: str = "en-US") -> tuple[list[Block], bool, bool, str]:
    """对单帧做 OCR；返回 ``(blocks, ocr_used, ocr_failed, error)``。

    OCR 失败不抛异常（不阻断解析），但必须由 ``meta["ocr_failed_frames"]``
    暴露给下游，由 coverage/verify fail-closed，绝不“静默放行”。
    """
    blocks: list[Block] = []
    try:
        from zy_v3 import ocr
    except Exception as exc:  # noqa: BLE001
        return blocks, False, True, f"{type(exc).__name__}: {exc}"
    if not ocr.available(locale):
        return blocks, False, True, "ocr unavailable (rapidocr not importable or ZY_V3_OCR=0)"
    try:
        pil = frame.convert("RGB") if frame.mode != "RGB" else frame
        lines = ocr.ocr_image(pil, locale=locale)
    except Exception as exc:  # noqa: BLE001 - OCR 崩溃 → 该帧无文本
        return blocks, False, True, f"{type(exc).__name__}: {exc}"

    for line_index, line in enumerate(lines):
        if not line.text.strip():
            continue
        blocks.append(
            Block(
                id=f"p{index}:b{line_index}",
                text=line.text,
                page=index,
                kind="image_text",
                rect=tuple(float(value) for value in line.rect),
                meta={"ocr": True, "score": line.score,
                      "line": line_index, "frame": index},
            )
        )
    return blocks, True, False, ""
