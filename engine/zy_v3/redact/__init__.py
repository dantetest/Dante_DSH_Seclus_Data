"""redact 分发：按 Document.fmt 选择导出器。

约定：
- `doc.meta["value_map"]` 是 {原值: Decision}，由 pipeline 填好；
- 每个导出器签名 `write(doc, value_map, output, mode) -> ExportResult`；
- 未覆盖格式返回 ok=False，绝不复制原文件。
"""
from __future__ import annotations

from ..contracts import Decision, Document, ExportResult


def write(doc: Document, decisions: dict[str, Decision], output: str,
          mode: str) -> ExportResult:
    value_map = dict(doc.meta.get("value_map") or {})
    if not value_map:
        # 兼容直接传 value->Decision
        value_map = dict(decisions or {})

    fmt = (doc.fmt or "").lower()
    if fmt == "pdf":
        pages = doc.pages or []
        if pages and all(not p.has_text for p in pages):
            from .pdf_scan import write as scan_write
            return scan_write(doc, value_map, output, mode)
        from .pdf_text import write as text_write
        return text_write(doc, value_map, output, mode)
    if fmt in ("docx", "xlsx"):
        from .office import write as office_write
        return office_write(doc, value_map, output, mode)
    if fmt == "pptx":
        from .pptx import write as pptx_write
        return pptx_write(doc, value_map, output, mode)
    if fmt in ("text", "csv", "md", "tsv", "log"):
        from .text import write as text_file_write
        return text_file_write(doc, value_map, output, mode)
    if fmt == "image":
        from .image import write as image_write
        return image_write(doc, value_map, output, mode)
    if fmt in ("eml", "msg"):
        from .eml import write as eml_write
        return eml_write(doc, value_map, output, mode)
    if fmt == "tiff":
        from .tiff import write as tiff_write
        return tiff_write(doc, value_map, output, mode)
    if fmt == "mesh":
        from .mesh import write as mesh_write
        return mesh_write(doc, value_map, output, mode)
    return ExportResult(ok=False, output=str(output), method="unsupported",
                        warnings=[f"unsupported format: {fmt}"],
                        meta={"reason": "unsupported_format"})
