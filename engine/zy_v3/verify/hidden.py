"""隐藏数据检查：批注/修订/附件/XMP/EXIF/隐藏 sheet。

只报"会泄露内容"的项；普通 docinfo 作者字段记 warning，不单独判失败。
"""
from __future__ import annotations

import zipfile
from pathlib import Path


def check_pdf(path: str) -> tuple[list[str], dict]:
    import pikepdf
    reasons: list[str] = []
    details: dict = {}
    try:
        with pikepdf.open(path) as pdf:
            if "/Metadata" in pdf.Root:
                reasons.append("xmp_metadata")
            names = pdf.Root.get("/Names")
            if names is not None:
                try:
                    if "/EmbeddedFiles" in names:
                        reasons.append("embedded_files")
                except Exception:
                    pass
            page_annots = 0
            for page in pdf.pages:
                try:
                    annots = page.obj.get("/Annots")
                    if annots is not None:
                        page_annots += len(annots)
                except Exception:
                    pass
            if page_annots:
                reasons.append("pdf_annotations")
            details["annotations"] = page_annots
    except Exception as exc:
        reasons.append("hidden_check_failed")
        details["error"] = str(exc)
    return reasons, details


def check_docx(path: str) -> tuple[list[str], dict]:
    reasons: list[str] = []
    details: dict = {}
    try:
        with zipfile.ZipFile(path) as z:
            names = set(z.namelist())
            if "word/comments.xml" in names:
                reasons.append("docx_comments")
            if "word/people.xml" in names:
                details["people"] = True
            if "word/settings.xml" in names:
                try:
                    settings = z.read("word/settings.xml").decode("utf-8", "ignore")
                    if "trackChanges" in settings or "w:ins " in settings:
                        reasons.append("tracked_changes")
                except Exception:
                    pass
            if any(n.startswith("word/footnotes.xml") for n in names):
                details["footnotes"] = True
    except Exception as exc:
        reasons.append("hidden_check_failed")
        details["error"] = str(exc)
    return reasons, details


def check_xlsx(path: str) -> tuple[list[str], dict]:
    from openpyxl import load_workbook
    reasons: list[str] = []
    details: dict = {}
    try:
        wb = load_workbook(path)
    except Exception as exc:
        return ["hidden_check_failed"], {"error": str(exc)}
    try:
        for ws in wb.worksheets:
            if ws.sheet_state != "visible":
                nonempty = any(c.value not in (None, "") for row in ws.iter_rows() for c in row)
                if nonempty:
                    reasons.append("hidden_sheet_content")
                    details.setdefault("hidden_sheets", []).append(ws.title)
            for row in ws.iter_rows():
                for cell in row:
                    if getattr(cell, "comment", None) is not None:
                        reasons.append("xlsx_comments")
                        break
        if getattr(wb, "_external_links", None):
            reasons.append("external_links")
    finally:
        try:
            wb.close()
        except Exception:
            pass
    return list(dict.fromkeys(reasons)), details


def check_image(path: str) -> tuple[list[str], dict]:
    from PIL import Image
    reasons: list[str] = []
    details: dict = {}
    try:
        with Image.open(path) as img:
            exif = img.getexif() or {}
            if exif:
                # GPS / Artist / Make 等都可能泄露
                sensitive = {1: "make", 2: "model", 271: "make", 272: "model",
                             315: "artist", 34853: "gps"}
                found = [name for tag, name in sensitive.items() if tag in exif]
                if found:
                    reasons.append("exif_metadata")
                    details["exif"] = found
            info = img.info or {}
            if info.get("xmp") or info.get("XML:com.adobe.xmp"):
                reasons.append("xmp_metadata")
    except Exception as exc:
        reasons.append("hidden_check_failed")
        details["error"] = str(exc)
    return reasons, details


def check_eml(path: str) -> tuple[list[str], dict]:
    import email
    from email import policy
    reasons: list[str] = []
    details: dict = {}
    try:
        msg = email.message_from_bytes(Path(path).read_bytes(), policy=policy.default)
    except Exception as exc:
        return ["hidden_check_failed"], {"error": str(exc)}
    attachments = 0
    for part in msg.walk():
        if part.get_content_maintype() == "multipart":
            continue
        if part.get_filename() or (part.get("Content-Disposition") or "").startswith("attachment"):
            attachments += 1
    details["attachments"] = attachments
    if attachments:
        reasons.append("eml_attachments_present")
    return reasons, details


def check(path: str, fmt: str) -> tuple[list[str], dict]:
    fmt = (fmt or "").lower()
    if fmt == "pdf":
        return check_pdf(path)
    if fmt == "docx":
        return check_docx(path)
    if fmt == "xlsx":
        return check_xlsx(path)
    if fmt in ("image", "tiff"):
        return check_image(path)
    if fmt in ("eml", "msg"):
        return check_eml(path)
    return [], {}
