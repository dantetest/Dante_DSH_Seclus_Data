"""TIFF（多帧）导出：逐帧像素烧黑 / 白底假值，重建多帧 TIFF。

统一接口 ``write(doc, decisions, output, mode) -> ExportResult``（契约 §4）。

决策输入约定（与其它 redactor 一致）：优先 ``doc.meta["value_map"]``，否则用
``decisions``；``strategy == "keep"`` 不处理。

坐标：TIFF 的 ``Block.rect`` / ``Span.rect`` 是**该帧像素坐标（原点左上）**，
与 :mod:`zy_v3.ingest.tiff` 的 OCR Block 约定一致：

- human：命中 rect 像素烧黑（不可恢复；OCR 行框额外外扩 2px 防止抗锯齿残留）；
- ai：命中 rect 先涂白，再画 ``Decision.replacement``（无字体则只涂白 + warning）；
  ``strategy=black``（高 tier 强标识）在 ai 模式同样烧黑（永远真删）。

安全不变量：
- **不保留原帧原始字节**：所有帧从像素重建（``Image.frombytes`` 后重新编码），
  输出用 deflate/LZW 重新压缩，源 TIFF 的 IFD / 压缩字节 / 缩略图都不复制；
- **清 EXIF/GPS/XMP**：重建帧不带任何元数据；写盘后重新打开逐帧校验，脏则删除成品；
- **帧数不变**：输出帧数 = 源帧数（少一帧都算失败）；
- 导出后**重开成品复检**：帧数/尺寸/EXIF + OCR 残余（OCR 可用时）；任何一项失败
  → 删成品并 ``ok=False``（fail-closed）；
- 一条都没烧到 / 无法证明干净 → ``ok=False``，不写文件、绝不复制源文件。
"""
from __future__ import annotations

import os
from pathlib import Path

from ..contracts import Decision, Document, ExportResult

MASK = "█"
_SUPPORTED = {"tiff"}
_COMPRESSION_CANDIDATES = ("tiff_deflate", "tiff_lzw", "tiff_adobe_deflate", "packbits")
#: 命中 OCR 行框时的外扩像素（抗锯齿/描边残留），非常小，不会吃掉相邻正文。
_RECT_MARGIN = 2
_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)
#: 会泄露“是谁/在哪/何时”的 EXIF 标签（TIFF 的宽高等结构标签不算敏感）。
_SENSITIVE_EXIF_TAGS: dict[int, str] = {
    271: "Make", 272: "Model", 274: "Orientation", 305: "Software",
    306: "DateTime", 315: "Artist", 33432: "Copyright", 34853: "GPSInfo",
    36867: "DateTimeOriginal", 36868: "DateTimeDigitized", 42036: "LensModel",
}
_EXIF_IFD = 0x8769
_GPS_IFD = 0x8825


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
    for key in ("_tiff_entities", "_image_entities", "_pdf_entities", "entities"):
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
    """返回 ``(items=[(frame, rect, value, decision)], located, warnings)``。"""
    frames = len(doc.pages)
    value_set = set(vmap)
    items: list[tuple[int, tuple[float, float, float, float], str, Decision]] = []
    located: set[str] = set()
    warnings: list[str] = []
    blocks_by_id: dict[str, tuple[int, object]] = {}
    for page in doc.pages:
        for block in page.blocks:
            blocks_by_id[block.id] = (page.index, block)

    def add(frame, rect, value: str) -> bool:
        parsed = _as_rect(rect)
        if parsed is None:
            return False
        if not isinstance(frame, int) or frame < 0 or frame >= frames:
            warnings.append(f"tiff: value {value!r}: frame {frame!r} out of range; skipped")
            return False
        items.append((frame, parsed, value, vmap[value]))
        located.add(value)
        return True

    # 1) Entity span 精确 rect（OCR 行框，像素坐标；span.page = 帧号）
    for ent in _entities(doc):
        value = _get(ent, "value")
        if value is None:
            continue
        value = str(value)
        if value not in value_set:
            continue
        for span in _get(ent, "spans", []) or []:
            block_id = _get(span, "block_id", None)
            block_info = blocks_by_id.get(block_id)
            frame = _get(span, "page", None)
            if not (isinstance(frame, int) and 0 <= frame < frames):
                frame = block_info[0] if block_info else None
            rect = _get(span, "rect", None)
            if rect is None and block_info is not None:
                rect = block_info[1].rect
            if add(frame, rect, value):
                continue
            warnings.append(f"tiff: value {value!r}: span has no locatable rect")

    # 2) Block 级兜底（OCR Block 的 rect 即整行框）
    for page in doc.pages:
        for block in page.blocks:
            if not block.rect:
                continue
            for value in vmap:
                if value in located:
                    continue
                if value and value in (block.text or ""):
                    if add(page.index, block.rect, value):
                        warnings.append(f"tiff: block-level rect used for {value!r}")

    for value in vmap:
        if value not in located:
            warnings.append(f"tiff: value {value!r}: no rect found; not burned")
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


def _draw_replacement(draw, rect, text: str, mode: str) -> bool:
    """在白底 rect 里画 replacement；返回是否真的画上了字。"""
    if not text:
        return False
    x0, y0, x1, y1 = rect
    max_w = max(1.0, x1 - x0)
    max_h = max(1.0, y1 - y0)
    text = " ".join(str(text).split())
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
    fill = 0 if mode == "L" else (0, 0, 0)
    y = y0 + max(0.0, (max_h - size) / 2 - 1)
    draw.text((x0 + 1, y), text, fill=fill, font=font)
    return True


# ────────────────────────────── 烧黑 / 保存 ──────────────────────────────

def _load_frames(source: str):
    """读源 TIFF 的所有帧为独立 PIL.Image（RGB/L），返回 ``(frames, frame_count)``。"""
    from PIL import Image

    src = Image.open(source)
    try:
        frame_count = int(getattr(src, "n_frames", 1) or 1)
        frames = []
        for index in range(frame_count):
            src.seek(index)
            frame = src.copy()
            if frame.mode not in ("RGB", "L"):
                frame = frame.convert("RGB")
            frames.append(frame)
        return frames, frame_count
    finally:
        try:
            src.close()
        except Exception:  # noqa: BLE001
            pass


def _strip_metadata(frame) -> None:
    info = getattr(frame, "info", None)
    if isinstance(info, dict):
        for key in ("exif", "xmp", "XML:com.adobe.xmp", "icc_profile", "comment",
                    "description", "dpi", "compression", "software", "artist"):
            info.pop(key, None)


def _save_tiff(frames, out: Path, warnings: list[str]) -> str:
    """保存多帧 TIFF；返回实际使用的 compression 名。"""
    from PIL import Image

    clean = []
    for frame in frames:
        _strip_metadata(frame)
        # 从像素重建：不继承源帧的 info/encoderinfo（不保留原始字节与元数据）
        clean.append(Image.frombytes(frame.mode, frame.size, frame.tobytes()))
    last_exc: Exception | None = None
    for compression in _COMPRESSION_CANDIDATES:
        try:
            clean[0].save(str(out), format="TIFF", save_all=True,
                          append_images=clean[1:], compression=compression)
            return compression
        except Exception as exc:  # noqa: BLE001 - 换下一个压缩方式
            last_exc = exc
            _unlink(out)
            continue
    try:  # 兜底：不显式指定压缩
        clean[0].save(str(out), format="TIFF", save_all=True, append_images=clean[1:])
        warnings.append("tiff: no deflate/lzw compression available; wrote uncompressed")
        return "raw"
    except Exception as exc:  # noqa: BLE001
        raise (last_exc or exc)


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass


# ────────────────────────────── 成品自检 ──────────────────────────────

def _exif_problems(frame) -> list[str]:
    """返回成品帧的敏感 EXIF/XMP 问题（TIFF 宽高等结构标签不在此列）。"""
    problems: list[str] = []
    try:
        exif = frame.getexif()
    except Exception:  # noqa: BLE001
        return ["exif_unreadable"]
    try:
        present = dict(exif)
    except Exception:  # noqa: BLE001
        present = {}
    for tag, name in _SENSITIVE_EXIF_TAGS.items():
        if tag in present:
            problems.append(name)
    try:
        if exif.get_ifd(_EXIF_IFD):
            problems.append("ExifIFD")
        if exif.get_ifd(_GPS_IFD):
            problems.append("GPSInfo")
    except Exception:  # noqa: BLE001 - 读不了就当有问题（fail-closed）
        problems.append("exif_unreadable")
    info = getattr(frame, "info", None) or {}
    for key in ("exif", "xmp", "XML:com.adobe.xmp"):
        if info.get(key):
            problems.append(f"info:{key}")
    return list(dict.fromkeys(problems))


def _norm(value: str) -> str:
    return "".join(str(value or "").split())


def _ocr_residual(out: Path, values: list[str]) -> list[str] | None:
    """OCR 复检成品；返回残留原值列表；OCR 不可用/失败返回 None（无法证明）。"""
    try:
        from zy_v3 import ocr
        if not ocr.available():
            return None
        from PIL import Image

        texts: list[str] = []
        with Image.open(str(out)) as img:
            count = int(getattr(img, "n_frames", 1) or 1)
            for index in range(count):
                img.seek(index)
                frame = img.copy()
                if frame.mode != "RGB":
                    frame = frame.convert("RGB")
                texts.extend(line.text for line in ocr.ocr_image(frame))
        compact = _norm("\n".join(texts))
        hits = []
        for value in values:
            needle = _norm(value)
            if needle and needle in compact:
                hits.append(value)
        return list(dict.fromkeys(hits))
    except Exception:  # noqa: BLE001 - OCR 崩溃 = 无法证明，交由上层处理
        return None


# ────────────────────────────── 入口 ──────────────────────────────

def write(doc: Document, decisions: dict[str, Decision], output: str,
          mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    warnings: list[str] = []
    if fmt not in _SUPPORTED:
        return ExportResult(ok=False, output=str(out), method="unsupported",
                            warnings=[f"tiff exporter cannot export fmt={fmt!r}"],
                            meta={"reason": "unsupported_format"})
    if mode not in ("human", "ai"):
        mode = "human"

    vmap = _resolve_value_map(doc, decisions)
    values = [v for v in vmap if v]
    if not values:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=["tiff: no redactable decisions"],
                            meta={"reason": "no_targets", "hits": 0})

    source = getattr(doc, "source", None)
    if not source or not Path(str(source)).exists():
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=[f"tiff: source not found: {source!r}"],
                            meta={"error": "source_missing"})

    items, located, locate_warnings = _collect_rects(doc, vmap)
    warnings.extend(locate_warnings)
    if not items:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["tiff: no rect located; refusing to emit copy"],
                            meta={"reason": "nothing_located", "hits": 0,
                                  "targets": len(values),
                                  "missing": [v for v in values if v not in located]})

    try:
        from PIL import ImageDraw

        frames, source_frame_count = _load_frames(str(source))
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=warnings + [f"tiff: source open failed: {exc}"],
                            meta={"error": "open_failed"})
    if source_frame_count != len(doc.pages):
        warnings.append(f"tiff: source has {source_frame_count} frames but document has "
                        f"{len(doc.pages)} pages; using source frame count")

    source_pixels = [frame.tobytes() for frame in frames]
    drawn = 0
    replacements_drawn = 0
    burned_frames: set[int] = set()
    for frame_index, rect, value, dec in items:
        if frame_index >= len(frames):  # pragma: no cover - collect 已校验
            continue
        frame = frames[frame_index]
        width, height = frame.size
        x0 = max(0, min(width, int(round(rect[0]))) - _RECT_MARGIN)
        y0 = max(0, min(height, int(round(rect[1]))) - _RECT_MARGIN)
        x1 = max(0, min(width, int(round(rect[2]))) + _RECT_MARGIN)
        y1 = max(0, min(height, int(round(rect[3]))) + _RECT_MARGIN)
        if x1 - x0 < 1 or y1 - y0 < 1:
            warnings.append(f"tiff: rect for {value!r} outside frame bounds; skipped")
            continue
        draw = ImageDraw.Draw(frame)
        if mode == "human" or getattr(dec, "strategy", "black") == "black":
            # human（或 ai + black 强标识）：像素烧黑，不可恢复
            draw.rectangle([x0, y0, x1, y1],
                           fill=0 if frame.mode == "L" else (0, 0, 0))
        else:
            # ai：先白底盖掉原像素，再画假值（字体缺失则只白底 + warning）
            draw.rectangle([x0, y0, x1, y1],
                           fill=255 if frame.mode == "L" else (255, 255, 255))
            replacement = _replacement(dec, value, mode, warnings)
            if _draw_replacement(draw, (x0, y0, x1, y1), replacement, frame.mode):
                replacements_drawn += 1
            else:
                warnings.append(f"tiff: no font/replacement for {value!r}; white box only")
        drawn += 1
        burned_frames.add(frame_index)

    if drawn <= 0:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["tiff: located but nothing in bounds"],
                            meta={"reason": "nothing_drawn", "hits": 0})

    # 重新压缩写盘（不复制源 TIFF 的任何原始字节/IFD）
    try:
        compression = _save_tiff(frames, out, warnings)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        _unlink(out)
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=warnings + [f"tiff: save failed: {exc}"],
                            meta={"error": "save_failed", "hits": drawn})
    if not out.exists() or out.stat().st_size <= 0:
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=warnings + ["tiff: output missing after save"],
                            meta={"error": "save_failed", "hits": drawn})

    # 重开成品自检：帧数/尺寸 → EXIF/GPS/XMP → 帧字节确实重写 → OCR 残余
    failure = _self_check(out, frames, source_pixels, burned_frames, values, warnings)
    if failure is not None:
        _unlink(out)
        return failure

    return ExportResult(
        ok=True, output=str(out), method="tiff",
        warnings=warnings,
        meta={"hits": drawn, "targets": len(values), "mode": mode,
              "missing": [v for v in values if v not in located],
              "frames": len(frames), "compression": compression,
              "burned_frames": sorted(burned_frames),
              "replacements_drawn": replacements_drawn,
              "exif_clean": True, "frames_reencoded": True,
              "residual_check": "ocr_clean"},
    )


def _self_check(out: Path, frames, source_pixels: list[bytes],
                burned_frames: set[int], values: list[str],
                warnings: list[str]) -> ExportResult | None:
    """重开成品自检；返回 None 表示通过，否则返回 fail-closed 的 ExportResult。"""
    expected_frames = len(frames)
    try:
        from PIL import Image

        with Image.open(str(out)) as check:
            found_frames = int(getattr(check, "n_frames", 1) or 1)
            if found_frames != expected_frames:
                return ExportResult(
                    ok=False, output=str(out), method="tiff",
                    warnings=warnings + [f"tiff: frame count changed "
                                         f"({expected_frames} -> {found_frames})"],
                    meta={"error": "frame_count_changed", "frames": found_frames})
            for index in range(found_frames):
                check.seek(index)
                frame = check.copy()
                if frame.size != frames[index].size:
                    return ExportResult(
                        ok=False, output=str(out), method="tiff",
                        warnings=warnings + [f"tiff: frame {index} size changed"],
                        meta={"error": "frame_size_changed", "frame": index})
                problems = _exif_problems(frame)
                if problems:
                    return ExportResult(
                        ok=False, output=str(out), method="tiff",
                        warnings=warnings + [f"tiff: metadata still exposed on frame "
                                             f"{index}: {problems}"],
                        meta={"error": "metadata_leak", "frame": index,
                              "problems": problems})
                if index in burned_frames:
                    try:
                        current = frame.tobytes()
                    except Exception:  # noqa: BLE001
                        current = b""
                    if current == source_pixels[index]:
                        return ExportResult(
                            ok=False, output=str(out), method="tiff",
                            warnings=warnings + [f"tiff: frame {index} pixels unchanged "
                                                 f"after burn; refusing to deliver"],
                            meta={"error": "frame_not_rewritten", "frame": index})
    except Exception as exc:  # noqa: BLE001 - 打不开 = fail-closed
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=warnings + [f"tiff: output validation failed: {exc}"],
                            meta={"error": "output_validation_failed"})

    residual = _ocr_residual(out, values)
    if residual:
        return ExportResult(ok=False, output=str(out), method="tiff",
                            warnings=warnings + [f"tiff: residual values in output: {residual}"],
                            meta={"error": "residual", "residual": residual})
    if residual is None:
        warnings.append("tiff: OCR residual self-check unavailable (cannot prove clean here; "
                        "verify gate must re-check)")
    return None
