"""``zy_v3.ingest`` —— 把支持的文件格式解析成 UDM（``Document``/``Page``/``Block``）。

契约见 ``docs/CONTRACT.md`` §2::

    ingest(path) -> Document
    supported() -> dict[str, str]      # ext -> fmt

本包只做“文件 -> 文档模型”，不做检测、不做替换、不访问网络。
不支持的扩展名抛 :class:`zy_v3.errors.UnsupportedFormat`；文件损坏 / 无法解析抛
:class:`zy_v3.errors.CorruptDocument`；加密文档抛
:class:`zy_v3.errors.EncryptedDocument`（密码保护的 PDF、OLE2 加密的 DOCX/XLSX）。

注意（给下游模块）：

* ``Document.handle`` 是 ingest 私有的解析句柄：
  - PDF: 打开中的 ``pypdfium2.PdfDocument``（用完应 ``handle.close()``）；
  - DOCX: ``docx.document.Document``；
  - XLSX: ``openpyxl.Workbook``（``data_only=False``，用完应 ``handle.close()``）；
  - TXT/CSV/MD: ``None``。
  ``Document.meta["handle"]`` 里记录了句柄类型，便于调用方知道要释放什么。
* ``Block.rect``：PDF 才有值（页面坐标系，原点左下，单位 pt，字符框并集）；
  Office / 文本为 ``None``。
"""
from __future__ import annotations

import os

from zy_v3.contracts import Document
from zy_v3.errors import CorruptDocument, UnsupportedFormat, V3Error

__all__ = ["ingest", "supported"]

#: 支持的后缀（小写、含点）-> ``Document.fmt``
#:
#: ``fmt`` 取值必须是契约 §1 的枚举：pdf / docx / xlsx / text / image。
#: TXT、CSV、MD 共用 ``text`` 解析器与导出路径。
SUPPORTED: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".xlsx": "xlsx",
    ".pptx": "pptx",
    ".txt": "text",
    ".csv": "text",
    ".md": "text",
    ".markdown": "text",
    ".png": "image",
    ".jpg": "image",
    ".jpeg": "image",
    ".bmp": "image",
    ".webp": "image",
    ".eml": "eml",
    ".msg": "msg",
    ".tif": "tiff",
    ".tiff": "tiff",
    ".obj": "mesh",
    ".ply": "mesh",
    ".stl": "mesh",
    ".glb": "mesh",
}


def supported() -> dict[str, str]:
    """返回支持矩阵 ``{扩展名: fmt}``（扩展名小写、含点，返回副本）。"""
    return dict(SUPPORTED)


def ingest(path: str, locale: str = "en-US") -> Document:
    """按扩展名分发到对应解析器，返回 :class:`zy_v3.contracts.Document`。

    Raises:
        UnsupportedFormat: 扩展名不在 :func:`supported` 中。
        CorruptDocument: 文件不存在 / 无权限 / 内容损坏 / 无法解析。
        EncryptedDocument: 加密的 PDF（pypdfium2 无法用空密码打开）。
    """
    source = os.fspath(path)
    ext = os.path.splitext(source)[1].lower()
    fmt = SUPPORTED.get(ext)
    if fmt is None:
        raise UnsupportedFormat(
            f"unsupported file extension: {ext or '<none>'}",
            detail={"path": source, "ext": ext, "supported": sorted(SUPPORTED)},
        )

    # 延迟导入：只加载实际需要的解析库（启动预算 ≤1s，PDFium 较重）。
    # OCR 相关格式接收 locale；Office/文本/EML 与语言无关，不传。
    ocr_locale_fmt = fmt in ("pdf", "image", "tiff")
    if fmt == "pdf":
        from .pdf import parse
    elif fmt == "docx":
        from .docx import parse
    elif fmt == "xlsx":
        from .xlsx import parse
    elif fmt == "pptx":
        from .pptx import parse
    elif fmt == "text":
        from .text import parse
    elif fmt == "image":
        from .image import parse
    elif fmt == "eml":
        from .eml import parse
    elif fmt == "msg":
        from .msg import parse
    elif fmt == "tiff":
        from .tiff import parse
    elif fmt == "mesh":
        from .mesh import parse
    else:  # pragma: no cover - SUPPORTED 与分支必须保持一致
        raise UnsupportedFormat(
            f"no parser registered for fmt: {fmt}",
            detail={"path": source, "ext": ext, "fmt": fmt},
        )

    document = _dispatch(parse, source, locale if ocr_locale_fmt else None)
    if not isinstance(document, Document):  # pragma: no cover - 防御内部错误
        raise TypeError(f"{parse.__module__}.parse() did not return a Document")
    return document


def _dispatch(parse, source: str, locale: str | None = None):
    """调用具体解析器；任何非 V3 异常统一映射为 CorruptDocument（契约 §2）。"""
    try:
        return parse(source, locale=locale) if locale is not None else parse(source)
    except V3Error:
        raise
    except Exception as exc:  # noqa: BLE001 - 边界兜底：解析失败一律 CorruptDocument
        raise CorruptDocument(
            "file could not be parsed",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
