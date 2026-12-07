"""图片导出（V3.0，redact-x）：PNG / JPG / BMP / WEBP。

统一接口 `write(doc, decisions, output, mode) -> ExportResult`。

决策输入约定（与 lead 对齐）：
- 优先 `doc.meta["value_map"]`（{原值: Decision}，pipeline 已整理好）；
- 没有则把第二个参数 `decisions` 当作 {原值: Decision}；
- `strategy == "keep"` 不处理。

坐标约定：图片的 rect 是**像素坐标，原点左上**（契约由 ingest 声明）。
- human：命中 rect 像素烧黑（不可恢复）；
- ai：命中 rect 先涂白底，再画 Decision.replacement（有字体则画；无字体只涂白并 warning）；
  strategy=black（high tier 强标识）在 ai 模式也按 human 烧黑（永远真删）；
- 保存时用干净图像重新编码，不带 EXIF/GPS/XMP（`Image.frombytes` 后 save，不传 exif）；
- 一条都没替换成功 / 不支持 → `ok=False`，不写文件、绝不复制源文件。
"""
from __future__ import annotations

import os
from pathlib import Path

from ..contracts import Document, Decision, ExportResult

_SUPPORTED = {"image"}
_SUFFIX_FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG",
                   ".bmp": "BMP", ".webp": "WEBP"}
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


# ────────────────────────────── 决策解析 ──────────────────────────────

def _resolve_value_map(doc: Document, decisions: dict[str, Decision] | None) -> dict[str, Decision]:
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


def _replacement(dec: Decision, value: str, mode: str, warnings: list[str]) -> str:
    rep = getattr(dec, "replacement", None)
    if rep is None or rep == "":
        warnings.append(f"ai mode: strategy {getattr(dec, 'strategy', '?')!r} has no "
                        f"replacement for {value!r}; white box only")
        return ""
    rep = str(rep)
    if rep == value:
        warnings.append(f"ai mode: replacement equals original for {value!r}; white box only")
        return ""
    return rep


# ────────────────────────────── rect 定位 ──────────────────────────────

def _entities(doc: Document) -> list:
    meta = getattr(doc, "meta", None) or {}
    for key in ("_image_entities", "_pdf_entities", "entities"):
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
    if x1 - x0 < 1.0 or y1 - y0 < 1.0:
        return None
    return (x0, y0, x1, y1)


def _collect_rects(doc: Document, vmap: dict[str, Decision]):
    """返回 (items=[(rect, value, decision)], located, warnings)。"""
    value_set = set(vmap)
    items: list[tuple[tuple[float, float, float, float], str, Decision]] = []
    located: set[str] = set()
    warnings: list[str] = []
    blocks_by_id = {blk.id: blk for page in doc.pages for blk in page.blocks}

    def add(rect, value: str) -> bool:
        parsed = _as_rect(rect)
        if parsed is None:
            return False
        items.append((parsed, value, vmap[value]))
        located.add(value)
        return True

    # 1) Entity span 精确 rect（像素坐标）
    for ent in _entities(doc):
        value = _get(ent, "value")
        if value is None:
            continue
        value = str(value)
        if value not in value_set:
            continue
        for span in _get(ent, "spans", []) or []:
            if add(_get(span, "rect", None), value):
                continue
            block_id = _get(span, "block_id", None)
            blk = blocks_by_id.get(block_id)
            if blk is not None and add(blk.rect, value):
                warnings.append(f"image: coarse block rect used for {value!r}")
            else:
                warnings.append(f"image: value {value!r}: span has no locatable rect")

    # 2) Block 级兜底
    for page in doc.pages:
        for blk in page.blocks:
            if not blk.rect:
                continue
            for value in vmap:
                if value in located:
                    continue
                if value and value in (blk.text or ""):
                    if add(blk.rect, value):
                        warnings.append(f"image: block-level rect used for {value!r}")

    for value in vmap:
        if value not in located:
            warnings.append(f"image: value {value!r}: no rect found; not burned")
    return items, located, warnings


# ────────────────────────────── 字体 / 绘制 ──────────────────────────────

def _load_font(size: int):
    from PIL import ImageFont

    for path in _FONT_CANDIDATES:
        if not os.path.exists(path):
            continue
        try:
            return ImageFont.truetype(path, size)
        except Exception:  # noqa: BLE001 - 换下一个
            continue
    try:
        return ImageFont.load_default(size)  # Pillow >= 10.1 自带可缩放字体
    except Exception:  # noqa: BLE001
        return None


def _draw_replacement(draw, rect, text: str) -> bool:
    """在白底 rect 里画 replacement；返回是否真的画上了字。"""
    if not text:
        return False
    x0, y0, x1, y1 = rect
    max_w = max(1.0, x1 - x0)
    max_h = max(1.0, y1 - y0)
    text = " ".join(str(text).split())  # 单行
    size = max(6, min(48, int(max_h * 0.7)))
    font = None
    while size >= 6:
        candidate = _load_font(size)
        if candidate is None:
            return False
        try:
            width = draw.textlength(text, font=candidate)
        except Exception:  # noqa: BLE001
            width = len(text) * size * 0.6
        if width <= max_w - 2 or size <= 6:
            font = candidate
            break
        size -= 1
    if font is None:
        return False
    y = y0 + max(0.0, (max_h - size) / 2 - 1)
    draw.text((x0 + 1, y), text, fill=(0, 0, 0), font=font)
    return True


# ────────────────────────────── 入口 ──────────────────────────────

def write(doc: Document, decisions: dict[str, Decision], output: str, mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    warnings: list[str] = []
    if fmt not in _SUPPORTED:
        return ExportResult(ok=False, output=str(out), method="unsupported",
                            warnings=[f"image exporter cannot export fmt={fmt!r}"],
                            meta={"reason": "unsupported_format"})
    if mode not in ("human", "ai"):
        mode = "human"

    vmap = _resolve_value_map(doc, decisions)
    values = [v for v in vmap if v]
    if not values:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=["image: no redactable decisions"],
                            meta={"reason": "no_targets", "hits": 0})

    source = getattr(doc, "source", None)
    if not source or not Path(str(source)).exists():
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=[f"image: source not found: {source!r}"],
                            meta={"error": "source_missing"})
    try:
        from PIL import Image, ImageDraw, ImageOps

        src_img = Image.open(str(source))
        src_img.load()
        if getattr(src_img, "is_animated", False):
            warnings.append("image: animated source; only first frame exported")
        image = ImageOps.exif_transpose(src_img)
        if image.mode not in ("RGB", "RGBA", "L"):
            image = image.convert("RGB")
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=[f"image: open failed: {exc}"],
                            meta={"error": "open_failed"})

    items, located, locate_warnings = _collect_rects(doc, vmap)
    warnings.extend(locate_warnings)
    if not items:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["image: no rect located; refusing to emit copy"],
                            meta={"reason": "nothing_located", "hits": 0,
                                  "targets": len(values),
                                  "missing": [v for v in values if v not in located]})

    width, height = image.size
    draw = ImageDraw.Draw(image)
    drawn = 0
    replacements_drawn = 0
    for rect, value, dec in items:
        x0 = max(0, min(width, int(round(rect[0]))))
        y0 = max(0, min(height, int(round(rect[1]))))
        x1 = max(0, min(width, int(round(rect[2]))))
        y1 = max(0, min(height, int(round(rect[3]))))
        if x1 - x0 < 1 or y1 - y0 < 1:
            warnings.append(f"image: rect for {value!r} outside image bounds; skipped")
            continue
        if mode == "human" or getattr(dec, "strategy", "black") == "black":
            # human：像素烧黑；ai + black（high tier 永远真删）：同样烧黑
            draw.rectangle([x0, y0, x1, y1], fill=(0, 0, 0))
        else:
            # ai：先白底盖掉原像素，再画假值（字体缺失则只白底 + warning）
            draw.rectangle([x0, y0, x1, y1], fill=(255, 255, 255))
            replacement = _replacement(dec, value, mode, warnings)
            if _draw_replacement(draw, (x0, y0, x1, y1), replacement):
                replacements_drawn += 1
            else:
                warnings.append(f"image: no font/replacement for {value!r}; white box only")
        drawn += 1

    if drawn <= 0:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["image: located but no in-bounds rect"],
                            meta={"reason": "nothing_drawn", "hits": 0})

    # 清 EXIF/GPS/XMP：从像素重建干净图像再编码（不传 exif/info/pnginfo）
    try:
        clean = Image.frombytes(image.mode, image.size, image.tobytes())
    except Exception:  # noqa: BLE001
        clean = image
    out_format = _SUFFIX_FORMATS.get(out.suffix.lower())
    if out_format is None:
        out_format = getattr(src_img, "format", None) or "PNG"
        warnings.append(f"image: unknown output suffix {out.suffix!r}; using {out_format}")
    save_kwargs: dict = {}
    if out_format == "JPEG":
        if clean.mode not in ("RGB", "L"):
            clean = clean.convert("RGB")
        save_kwargs = {"quality": 90}
    elif out_format == "WEBP":
        save_kwargs = {"quality": 90}
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        clean.save(str(out), format=out_format, **save_kwargs)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=warnings + [f"image: save failed: {exc}"],
                            meta={"error": "save_failed"})

    if not out.exists() or out.stat().st_size <= 0:
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=warnings + ["image: output missing after save"],
                            meta={"error": "save_failed"})

    # 复查成品：能重新打开 + 不带 EXIF/GPS（有就 fail-closed，不交付带元数据的成品）
    try:
        with Image.open(str(out)) as check_img:
            check_img.load()
            exif_clean = len(check_img.getexif()) == 0
    except Exception as exc:  # noqa: BLE001
        try:
            os.unlink(out)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=warnings + [f"image: output validation failed: {exc}"],
                            meta={"error": "output_validation_failed",
                                  "hits": drawn})
    if not exif_clean:
        try:
            os.unlink(out)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(out), method="image",
                            warnings=warnings + ["image: output still exposes EXIF/GPS data"],
                            meta={"error": "exif_leak", "hits": drawn})

    return ExportResult(
        ok=True, output=str(out), method="image",
        warnings=warnings,
        meta={"hits": drawn, "targets": len(values), "mode": mode,
              "missing": [v for v in values if v not in located],
              "format": out_format, "size": [width, height],
              "replacements_drawn": replacements_drawn,
              "exif_clean": True},
    )
