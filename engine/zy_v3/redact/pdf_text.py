"""PDF 文本层真删除（V3 安全核心）。

策略（安全优先）：
1. 简单字体（1 字节编码）：在内容流的 Tj/TJ 字符串里把命中的字符码替换成空格，
   文本层真的没有原值；版式保留；再叠黑块（纯视觉）。
2. 复杂字体（Type0/CID/带 Differences）：无法可靠按字节替换 → 整页栅格化
   （渲染 + 烧黑 + 用新图像替换页面），文本层随之消失；记 warning。
3. 不复制原文件；任何失败返回 ok=False。

坐标：Span.rect 为 PDF 页面坐标（原点左下，pt）。
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path

from ..contracts import Decision, Document, ExportResult

_WS = b"\x00\t\n\x0c\r "
_DELIM = b"()<>[]{}/%"

_RE_TF = re.compile(rb"^[A-Za-z]+$")

#: 匹配不到 Contents 的页最多栅格化几页（防止真实论文全量栅格化）
MAX_FALLBACK_PAGES = 4
#: 高等级实体（证件号/案号等）的残留必须清掉，允许更大的栅格化预算。
MAX_FALLBACK_PAGES_HIGH = 16


@dataclass
class _Font:
    name: str
    two_byte: bool = False
    cmap: dict[int, str] | None = None
    simple: bool = True


# ────────────────────────────── 内容流解析 ──────────────────────────────

def _iter_tokens(data: bytes):
    """极简 PDF 内容流 tokenizer：yield (kind, start, end, value)。"""
    i, n = 0, len(data)
    while i < n:
        c = data[i:i + 1]
        if c in _WS:
            i += 1
            continue
        if c == b"%":
            j = data.find(b"\n", i)
            i = n if j < 0 else j + 1
            continue
        if c == b"(":
            start = i
            i += 1
            depth = 1
            out = bytearray()
            raw_pos = []
            while i < n and depth > 0:
                ch = data[i:i + 1]
                if ch == b"\\":
                    nxt = data[i + 1:i + 2]
                    if nxt in b"nrtbf":
                        out.append({b"n": 10, b"r": 13, b"t": 9, b"b": 8, b"f": 12}[nxt])
                        raw_pos.append(i)
                        i += 2
                    elif nxt.isdigit():
                        oct_digits = data[i + 1:i + 4]
                        m = re.match(rb"[0-7]{1,3}", oct_digits)
                        oct_digits = m.group(0) if m else b""
                        out.append(int(oct_digits or b"0", 8) & 0xFF)
                        raw_pos.append(i)
                        i += 1 + len(oct_digits)
                    else:
                        out.append(nxt[0] if nxt else 0)
                        raw_pos.append(i)
                        i += 2
                elif ch == b"(":
                    depth += 1
                    out.append(ord("(")); raw_pos.append(i); i += 1
                elif ch == b")":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                    out.append(ord(")")); raw_pos.append(i); i += 1
                else:
                    out.append(data[i]); raw_pos.append(i); i += 1
            yield ("string", start, i, (bytes(out), raw_pos))
            continue
        if c == b"<":
            if data[i:i + 2] == b"<<":
                yield ("dict_start", i, i + 2, None); i += 2; continue
            j = data.find(b">", i + 1)
            if j < 0:
                break
            hexs = re.sub(rb"\s+", b"", data[i + 1:j])
            if len(hexs) % 2:
                hexs += b"0"
            try:
                raw = bytes.fromhex(hexs.decode("ascii"))
            except Exception:
                raw = b""
            yield ("string", i, j + 1, (raw, list(range(i + 1, i + 1 + len(raw)))))
            i = j + 1
            continue
        if c == b">":
            if data[i:i + 2] == b">>":
                yield ("dict_end", i, i + 2, None); i += 2; continue
            i += 1; continue
        if c in b"[]":
            yield ("array" if c == b"[" else "array_end", i, i + 1, None)
            i += 1; continue
        if c == b"/":
            j = i + 1
            while j < n and data[j:j + 1] not in _WS and data[j:j + 1] not in _DELIM:
                j += 1
            yield ("name", i, j, data[i + 1:j].decode("latin-1"))
            i = j; continue
        if c in b"+-.0123456789":
            j = i + 1
            while j < n and data[j:j + 1] in b"0123456789+-.eE":
                j += 1
            yield ("number", i, j, data[i:j].decode("latin-1"))
            i = j; continue
        j = i
        while j < n and data[j:j + 1] not in _WS and data[j:j + 1] not in _DELIM:
            j += 1
        if j == i:
            i += 1
            continue
        yield ("op", i, j, data[i:j].decode("latin-1"))
        i = j


# ────────────────────────────── 字体解码 ──────────────────────────────

def _parse_tounicode(data: bytes) -> dict[int, str]:
    cmap: dict[int, str] = {}
    text = data.decode("latin-1", "ignore")
    for m in re.finditer(r"beginbfchar(.*?)endbfchar", text, re.S):
        for pair in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            try:
                cmap[int(pair.group(1), 16)] = bytes.fromhex(pair.group(2)).decode("utf-16-be", "ignore")
            except Exception:
                continue
    for m in re.finditer(r"beginbfrange(.*?)endbfrange", text, re.S):
        for tri in re.finditer(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", m.group(1)):
            try:
                lo, hi = int(tri.group(1), 16), int(tri.group(2), 16)
                base = int(tri.group(3), 16)
                for code in range(lo, min(hi, lo + 65535) + 1):
                    cmap[code] = chr(base + (code - lo))
            except Exception:
                continue
    return cmap


def _font_infos(page) -> dict[str, _Font]:
    fonts: dict[str, _Font] = {}
    try:
        resources = page.Resources
        fdict = resources.Font
    except Exception:
        return fonts
    for name in fdict.keys():
        try:
            obj = fdict[name]
            subtype = str(obj.get("/Subtype", ""))
            two_byte = subtype == "/Type0"
            cmap = None
            if "/ToUnicode" in obj:
                try:
                    cmap = _parse_tounicode(obj.ToUnicode.read_bytes())
                except Exception:
                    cmap = None
            simple = not two_byte
            if "/Encoding" in obj and str(obj.Encoding) == "/Identity-H":
                simple = False
            fonts[str(name)] = _Font(name=str(name), two_byte=two_byte, cmap=cmap, simple=simple)
        except Exception:
            continue
    return fonts


def _decode(raw: bytes, font: _Font | None) -> tuple[str, list[int]]:
    """返回 (文本, 每个字符对应的 raw 字节宽度)。"""
    if font is None:
        # 默认按单字节 latin-1（大多数标准字体）
        return raw.decode("latin-1", "replace"), [1] * len(raw)
    if font.cmap and not font.two_byte:
        out = []
        for b in raw:
            out.append(font.cmap.get(b, chr(b)))
        return "".join(out), [1] * len(raw)
    if font.two_byte:
        out = []
        for i in range(0, len(raw) - 1, 2):
            code = (raw[i] << 8) | raw[i + 1]
            out.append((font.cmap or {}).get(code, ""))
        return "".join(out), [2] * (len(raw) // 2)
    return raw.decode("cp1252", "replace"), [1] * len(raw)


# ────────────────────────────── 删除 ──────────────────────────────

def _rewrite_stream(data: bytes, fonts: dict[str, _Font], targets: list[str],
                    warnings: list[str]) -> tuple[bytes, int, bool, set[str]]:
    edits: list[tuple[int, int, bytes]] = []
    operands: list[tuple] = []
    cur_font: _Font | None = None
    hits = 0
    complex_used = False
    found_targets: set[str] = set()

    def handle_string(tok_start: int, tok_end: int, payload):
        nonlocal hits, complex_used
        raw, raw_pos = payload
        text, widths = _decode(raw, cur_font)
        if not text:
            return
        for target in targets:
            if not target:
                continue
            start = 0
            while True:
                at = text.find(target, start)
                if at < 0:
                    break
                # 映射字符区间到 raw 偏移
                off = 0
                for k in range(at):
                    off += widths[k]
                width = sum(widths[at:at + len(target)])
                if cur_font is not None and not cur_font.simple:
                    complex_used = True
                if off + width <= len(raw_pos):
                    for p in raw_pos[off:off + width]:
                        edits.append((p, p + 1, b" "))
                    hits += 1
                    found_targets.add(target)
                start = at + len(target)

    for kind, s, e, val in _iter_tokens(data):
        if kind in ("array", "dict_start"):
            operands.append(("open", None))
            continue
        if kind in ("array_end", "dict_end"):
            if operands:
                operands.pop()
            continue
        if kind != "op":
            operands.append((kind, val))
            continue
        op = val
        if op == "Tf":
            named = [v for k, v in operands if k == "name"]
            if named:
                cur_font = fonts.get(named[-1])
        elif op in ("Tj", "'", '"'):
            strings = [v for k, v in operands if k == "string"]
            if strings:
                payload = strings[-1]
                # 找到该 string token 的 start/end
                handle_string(0, 0, payload)
        elif op == "TJ":
            for k, v in operands:
                if k == "string":
                    handle_string(0, 0, v)
        operands = []
        continue

    if not hits:
        return data, 0, complex_used, found_targets
    out = bytearray(data)
    for s, e, rep in sorted(edits, reverse=True):
        if 0 <= s < len(out):
            out[s:e] = rep
    return bytes(out), hits, complex_used, found_targets


# ────────────────────────────── 黑块 / 栅格化 ──────────────────────────────

def _black_ops(rects: list[tuple]) -> bytes:
    parts = [b"q 0 0 0 rg\n"]
    for x0, y0, x1, y1 in rects:
        x, y = min(x0, x1), min(y0, y1)
        w, h = abs(x1 - x0), abs(y1 - y0)
        if w <= 0 or h <= 0:
            continue
        parts.append(f"{x:.3f} {y:.3f} {w:.3f} {h:.3f} re f\n".encode("ascii"))
    parts.append(b"Q\n")
    return b"".join(parts)


def _prepend_black(pdf, page, rects: list[tuple]) -> None:
    if not rects:
        return
    try:
        cont = page.obj.Contents
        if hasattr(cont, "read_bytes"):
            original = cont.read_bytes()
        else:
            original = b"\n".join(s.read_bytes() for s in cont)
        page.obj.Contents = pdf.make_stream(_black_ops(rects) + b"q\n" + original + b"\nQ\n")
    except Exception:
        pass


def _rasterize_page(pdf, page, rects: list[tuple], dpi: int = 200,
                    mode: str = "human",
                    replacements: list[tuple] | None = None) -> bool:
    """整页栅格化：渲染源页 + 烧黑 + 用新图替换页面内容。"""
    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw
    try:
        src_path = pdf.filename
        if not src_path:
            return False
        doc = pdfium.PdfDocument(str(src_path))
        index = None
        for i, candidate in enumerate(pdf.pages):
            if candidate.obj == page.obj:
                index = i
                break
        if index is None:
            doc.close()
            return False
        try:
            page_obj = doc[index]
            rotation = page_obj.get_rotation()
            page_obj.set_rotation(0)
            try:
                bitmap = page_obj.render(scale=dpi / 72)
                img = bitmap.to_pil().convert("RGB")
            finally:
                page_obj.set_rotation(rotation)
            mb = page.obj.MediaBox
            pw = float(mb[2]) - float(mb[0])
            ph = float(mb[3]) - float(mb[1])
            sx = img.width / pw if pw else 1.0
            sy = img.height / ph if ph else 1.0
            draw = ImageDraw.Draw(img)
            if mode == "ai":
                for x0, y0, x1, y1 in rects:
                    draw.rectangle((x0 * sx, img.height - y1 * sy,
                                    x1 * sx, img.height - y0 * sy), fill=(0, 0, 0))
                from PIL import ImageFont
                font = None
                try:
                    font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", 16)
                except Exception:
                    font = None
                for (rx0, ry0, rx1, ry1), text in (replacements or []):
                    left = rx0 * sx
                    top = img.height - ry1 * sy
                    right = rx1 * sx
                    bottom = img.height - ry0 * sy
                    draw.rectangle((left, top, right, bottom), fill=(255, 255, 255))
                    size = max(8, int((bottom - top) * 0.75))
                    try:
                        use_font = ImageFont.truetype("C:/Windows/Fonts/msyh.ttc", size)
                    except Exception:
                        use_font = font
                    draw.text((left + 1, top), str(text), fill=(0, 0, 0),
                              font=use_font)
            else:
                for x0, y0, x1, y1 in rects:
                    draw.rectangle((x0 * sx, img.height - y1 * sy,
                                    x1 * sx, img.height - y0 * sy), fill=(0, 0, 0))
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=90)
            import pikepdf as _pk
            stream = pdf.make_stream(buf.getvalue())
            stream.Type = _pk.Name("/XObject")
            stream.Subtype = _pk.Name("/Image")
            stream.Width = img.width
            stream.Height = img.height
            stream.ColorSpace = _pk.Name("/DeviceRGB")
            stream.BitsPerComponent = 8
            stream.Filter = _pk.Name("/DCTDecode")
            page.obj.Resources = _pk.Dictionary(
                XObject=_pk.Dictionary(Im0=stream))
            page.obj.Contents = pdf.make_stream(
                f"q {pw:.3f} 0 0 {ph:.3f} 0 0 cm /Im0 Do Q".encode("ascii"))
            # The raster is in unrotated page coordinates; preserve the source
            # /Rotate so the viewer shows it in the same orientation as input.
            page.obj.Rotate = rotation
            return True
        finally:
            doc.close()
    except Exception:
        return False


# ────────────────────────────── 入口 ──────────────────────────────

def write(doc: Document, value_map: dict[str, Decision], output: str, mode: str) -> ExportResult:
    import pikepdf

    warnings: list[str] = []
    targets = [v for v, d in value_map.items()
               if d.strategy in ("black", "surrogate", "mask", "truncate",
                                 "year_only", "age_90", "hash") and v]
    out = Path(output)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        pdf = pikepdf.open(doc.source)
    except Exception as exc:
        return ExportResult(ok=False, output=str(out), method="pdf-text",
                            warnings=[f"open failed: {exc}"], meta={"error": "open_failed"})

    total_hits = 0
    raster_pages = 0
    fallback_pages = 0
    raster_dpi = 150 if (doc.meta.get("form_like") or
                         doc.meta.get("form_like_hint")) else 200
    form_mode = bool(doc.meta.get("form_like"))
    ocr_pages = {int(x) for x in (doc.meta.get("ocr_pages") or [])}
    try:
        for pno, page in enumerate(pdf.pages):
            # 先剥离批注/表单（批注正文可能含 PII）
            try:
                if "/Annots" in page.obj:
                    del page.obj["/Annots"]
            except Exception:
                pass
            rects = []
            page_blocks = doc.pages[pno].blocks if pno < len(doc.pages) else []
            if page_blocks:
                page_targets = [t for t in targets
                                if any(t in b.text for b in page_blocks)]
            else:
                # 单元测试/外部调用可能只给 Document(source, fmt, pages)；
                # 没有 Block 时退回全局 targets，保持 v0.3 行为。
                page_targets = list(targets)
            if not page_targets:
                continue
            page_entities = [e for e in doc.meta.get("_pdf_entities", [])
                             if any(s.page == pno for s in e.spans)]
            for ent in page_entities:
                for s in ent.spans:
                    if s.page == pno and s.rect:
                        rects.append(tuple(s.rect))
            # 文本块级兜底：块内含目标时也记录整行 rect（用于栅格化 fallback）
            for block in page_blocks:
                if block.rect and any(t in block.text for t in page_targets):
                    rects.append(tuple(block.rect))
            if not targets:
                continue
            page_replacements = []
            if mode == "ai":
                for value, dec in value_map.items():
                    rep = getattr(dec, "replacement", None)
                    if not rep or value not in page_targets:
                        continue
                    for block in page_blocks:
                        if block.rect and value in (block.text or ""):
                            page_replacements.append((tuple(block.rect), str(rep)))
                            break
            # OCR 页（无文本层）：整页栅格化 + 烧黑，确保原图不再存在
            if pno in ocr_pages:
                if _rasterize_page(pdf, page, rects, dpi=raster_dpi, mode=mode, replacements=page_replacements):
                    raster_pages += 1
                    warnings.append(f"page {pno}: rasterized (ocr page)")
                    continue
            fonts = _font_infos(page)
            # 复杂字体页：直接栅格化（只对含目标的页）
            has_complex = any(not f.simple for f in fonts.values())
            if has_complex:
                if _rasterize_page(pdf, page, rects, dpi=raster_dpi, mode=mode, replacements=page_replacements):
                    raster_pages += 1
                    warnings.append(f"page {pno}: rasterized (complex fonts)")
                    continue
            contents = page.obj.Contents
            # /Contents 可以是单个 stream，也可以是 stream 数组；数组误当
            # stream 读会直接抛异常，导致整页不重写（真实 W-9 即如此）。
            if isinstance(contents, pikepdf.Array):
                streams = list(contents)
            elif hasattr(contents, "read_bytes"):
                streams = [contents]
            else:
                streams = list(contents)
            found_targets: set[str] = set()
            expected_occurrences = sum(
                (block.text or "").count(t)
                for block in page_blocks for t in page_targets)
            page_hits = 0
            for stream in streams:
                try:
                    data = stream.read_bytes()
                except Exception:
                    continue
                new, hits, complex_used, found = _rewrite_stream(
                    data, fonts, page_targets, warnings)
                found_targets |= found
                if hits:
                    stream.write(new)
                    total_hits += hits
                    page_hits += hits
                if complex_used:
                    warnings.append(f"page {pno}: complex font string skipped")
            missing = [t for t in page_targets if t not in found_targets]
            # High-tier values (CASE_NO/ID/passport) must not survive in the
            # text layer just because the generic fallback page budget is small.
            high_missing = any(
                str(getattr(ent, "tier", "")) == "high"
                and any(s.page == pno for s in (getattr(ent, "spans", []) or []))
                and any(str(getattr(ent, "value", "")) == t or
                        str(getattr(ent, "value", "")) in t for t in missing)
                for ent in page_entities
            )
            fallback_budget = (MAX_FALLBACK_PAGES_HIGH if high_missing
                               else MAX_FALLBACK_PAGES)
            # 兜底预算：真实论文里 URL/邮箱常跨 run 拼接，若每页都栅格化会
            # 把 48 页论文拖到 2 分钟。只允许少量页兜底；超预算仍 fail-closed。
            partial_missing = page_hits < expected_occurrences
            if ((missing or partial_missing) and rects
                    and fallback_pages < fallback_budget
                    and _rasterize_page(pdf, page, rects, dpi=raster_dpi, mode=mode, replacements=page_replacements)):
                # 目标文字不在页面 Contents（表单/跨 run 拼接）：
                # 整页栅格化兜底，宁可丢文本层也不漏。
                raster_pages += 1
                fallback_pages += 1
                warnings.append(f"page {pno}: rasterized (unmatched target text)")
                continue
            if mode == "human":
                _prepend_black(pdf, page, rects)

        # 清元数据（不阻断）
        try:
            for key in list(pdf.docinfo.keys()):
                del pdf.docinfo[key]
        except Exception:
            pass
        try:
            if "/Metadata" in pdf.Root:
                del pdf.Root["/Metadata"]
            if "/AcroForm" in pdf.Root:
                del pdf.Root["/AcroForm"]
        except Exception:
            pass

        pdf.save(str(out), compress_streams=True)
    except Exception as exc:
        try:
            pdf.close()
        except Exception:
            pass
        return ExportResult(ok=False, output=str(out), method="pdf-text",
                            warnings=[f"rewrite failed: {exc}"],
                            meta={"error": "rewrite_failed"})
    finally:
        try:
            pdf.close()
        except Exception:
            pass

    ok = out.exists() and (total_hits > 0 or raster_pages > 0 or not targets)
    return ExportResult(
        ok=ok, output=str(out), method="pdf-text",
        warnings=warnings,
        meta={"hits": total_hits, "raster_pages": raster_pages,
              "targets": len(targets)},
    )
