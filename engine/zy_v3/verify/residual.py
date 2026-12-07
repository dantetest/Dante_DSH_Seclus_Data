"""residual：用**真实原值**检查成品是否还能提取到原文（不是 Entity.id）。"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

_WS = re.compile(r"\s+")


def _norm(s: str) -> str:
    return _WS.sub("", s or "")


def _pdf_text(path: str) -> str:
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    try:
        return "\n".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    finally:
        doc.close()


def _docx_text(path: str) -> str:
    """从 docx 包内所有 word/*.xml 提取文本节点（body/header/footer/footnote/comment）。"""
    import xml.etree.ElementTree as ET
    parts: list[str] = []
    try:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if not (name.startswith("word/") and name.endswith(".xml")):
                    continue
                try:
                    root = ET.fromstring(z.read(name))
                except Exception:
                    continue
                for elem in root.iter():
                    tag = elem.tag.rsplit("}", 1)[-1]
                    if tag in ("t", "delText", "instrText") and elem.text:
                        parts.append(elem.text)
    except Exception:
        return ""
    return "\n".join(parts)


def _xlsx_text(path: str) -> str:
    """Fast XLSX text extraction directly from ZIP XML.

    Avoids a second openpyxl load/save cycle during residual verification.
    """
    import html
    import re
    import zipfile
    try:
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist()
                     if n == "xl/sharedStrings.xml"
                     or n.startswith("xl/worksheets/") and n.endswith(".xml")]
            parts = []
            for name in names:
                try:
                    raw = zf.read(name).decode("utf-8", "replace")
                except Exception:
                    continue
                for match in re.finditer(r"<(?:t|f)[^>]*>(.*?)</(?:t|f)>", raw, re.S):
                    text = re.sub(r"<[^>]+>", "", match.group(1))
                    text = html.unescape(text).strip()
                    if text:
                        parts.append(text)
            return "\n".join(parts)
    except Exception:
        return ""

def _text_file(path: str) -> str:
    data = Path(path).read_bytes()
    for enc in ("utf-8-sig", "utf-16", "gb18030", "utf-8", "latin-1"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def _eml_text(path: str) -> str:
    import email
    from email import policy
    try:
        msg = email.message_from_bytes(Path(path).read_bytes(), policy=policy.default)
    except Exception:
        return ""
    parts: list[str] = []
    for key, value in msg.items():
        parts.append(f"{key}: {value}")
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        if part.get_filename():
            continue  # 附件应被剥离；不把附件内容当正文
        try:
            parts.append(str(part.get_content()))
        except Exception:
            continue
    return "\n".join(parts)


def extract_text(path: str, fmt: str) -> str:
    fmt = (fmt or "").lower()
    if fmt == "pdf":
        return _pdf_text(path)
    if fmt == "docx":
        return _docx_text(path)
    if fmt == "xlsx":
        return _xlsx_text(path)
    if fmt in ("eml", "msg"):
        return _eml_text(path)
    if fmt in ("text", "csv", "md", "tsv", "log"):
        return _text_file(path)
    return ""


def find_residual(path: str, fmt: str, values: list[str]) -> list[str]:
    text = extract_text(path, fmt)
    if not text:
        return []
    compact = _norm(text)
    hits: list[str] = []
    for value in values:
        v = _norm(value)
        if v and (v in compact or (value and value in text)):
            hits.append(value)
    return list(dict.fromkeys(hits))


def extract_text_ocr(path: str, fmt: str, dpi: int = 150,
                     locale: str | None = None,
                     pages: list[int] | None = None) -> str:
    """OCR 文本（用于扫描件/图片的 residual 复检）。"""
    try:
        from .. import ocr
        if not ocr.available():
            return ""
    except Exception:
        return ""
    if fmt == "image":
        try:
            return "\n".join(line.text for line in ocr.ocr_path(path, locale=locale))
        except Exception:
            return ""
    if fmt == "tiff":
        from PIL import Image
        parts: list[str] = []
        try:
            with Image.open(path) as img:
                for index in range(getattr(img, "n_frames", 1)):
                    img.seek(index)
                    frame = img.convert("RGB")
                    parts.extend(line.text for line in ocr.ocr_image(frame, locale=locale))
        except Exception:
            return "\n".join(parts)
        return "\n".join(parts)
    if fmt != "pdf":
        return ""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(path)
    parts: list[str] = []
    try:
        indices = range(len(doc)) if pages is None else pages
        for index in indices:
            page = doc[index]
            try:
                lines, _ = ocr.ocr_pdf_page(page, dpi=dpi, locale=locale)
                parts.extend(line.text for line in lines)
            finally:
                try:
                    page.close()
                except Exception:
                    pass
    except Exception:
        return "\n".join(parts)
    finally:
        doc.close()
    return "\n".join(parts)


def find_residual_ocr(path: str, fmt: str, values: list[str],
                      locale: str | None = None,
                      pages: list[int] | None = None) -> list[str]:
    text = extract_text_ocr(path, fmt, locale=locale, pages=pages)
    if not text:
        return []
    compact = _norm(text)
    hits = []
    for value in values:
        v = _norm(value)
        if v and v in compact:
            hits.append(value)
    return list(dict.fromkeys(hits))
