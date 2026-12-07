"""XLSX 解析（openpyxl）：所有 sheet（含隐藏 sheet）的非空单元格 -> Block。

契约（docs/CONTRACT.md §2）：

* ``load_workbook(data_only=False, read_only=False)``：**保留公式原文**，不把公式求值成数字；
* 遍历 **所有** worksheet（包括 ``hidden`` / ``veryHidden``），不允许只读活动 sheet；
* 一个非空单元格一个 ``Block``，``meta = {"sheet", "cell", "row", "col", "hidden"}``；
* 隐藏 sheet 的 Block ``kind="hidden"``（契约要求），并在 meta 里保留 ``sheet_state``；
* ``rect=None``，``Page.width/height=0``；每个 worksheet 一个 ``Page``（``index`` 为
  sheet 顺序），便于按 sheet 判断 ``has_text``；
* ``Document.handle`` 保存打开中的 ``openpyxl.Workbook``（redact 可直接复用），
  ``Document.meta["handle"]`` 标注类型；用完应 ``handle.close()``。
"""
from __future__ import annotations

import os
import zipfile
from typing import Any

import openpyxl
from openpyxl.utils.exceptions import InvalidFileException

from zy_v3.contracts import Block, Document, Page
from zy_v3.errors import CorruptDocument, EncryptedDocument

__all__ = ["parse"]

# OLE2/CFB 复合文档头：加密的 OOXML（Office 加密容器）不是 zip 包，会以这个头开始。
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str) -> Document:
    """解析 XLSX，返回 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    workbook = _open_workbook(source)

    pages: list[Page] = []
    sheets_meta: list[dict[str, Any]] = []
    try:
        for sheet_index, worksheet in enumerate(workbook.worksheets):
            sheet_state = str(getattr(worksheet, "sheet_state", "visible") or "visible")
            hidden = sheet_state != "visible"
            blocks = _extract_sheet(worksheet, sheet_index, hidden)
            pages.append(
                Page(
                    index=sheet_index,
                    width=0.0,
                    height=0.0,
                    blocks=blocks,
                    has_text=any(block.text.strip() for block in blocks),
                    image_area_ratio=0.0,
                )
            )
            sheets_meta.append(
                {
                    "name": worksheet.title,
                    "state": sheet_state,
                    "hidden": hidden,
                    "blocks": len(blocks),
                }
            )
    except BaseException:
        _close_quietly(workbook)
        raise

    meta: dict[str, Any] = {
        "parser": "openpyxl",
        "sheet_count": len(pages),
        "sheets": sheets_meta,
        "data_only": False,
        "read_only": False,
        "warnings": [],
        "handle": "openpyxl.Workbook",
        "handle_note": "Document.handle is an open openpyxl Workbook; close it when done",
        "ocr_used": False,
    }
    return Document(source=source, fmt="xlsx", pages=pages, meta=meta, handle=workbook)


def _open_workbook(source: str) -> openpyxl.Workbook:
    magic = _read_magic(source)
    if magic is not None and magic.startswith(_OLE_SIGNATURE):
        raise EncryptedDocument(
            "XLSX is an encrypted OOXML container (OLE2/CFB); password required",
            detail={"path": source},
        )
    try:
        return openpyxl.load_workbook(source, data_only=False, read_only=False)
    except FileNotFoundError as exc:
        raise CorruptDocument(
            "XLSX file not found",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
    except (InvalidFileException, zipfile.BadZipFile, OSError) as exc:
        raise CorruptDocument(
            "XLSX could not be opened",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
    except (KeyError, ValueError, TypeError) as exc:
        raise CorruptDocument(
            "XLSX content is corrupt",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc


def _read_magic(source: str, size: int = 8) -> bytes | None:
    try:
        with open(source, "rb") as handle:
            return handle.read(size)
    except OSError:
        return None


def _close_quietly(obj: object) -> None:
    close = getattr(obj, "close", None)
    if callable(close):
        try:
            close()
        except Exception:  # pragma: no cover
            pass


# ────────────────────────────── 单元格 -> Block ──────────────────────────────

def _extract_sheet(
    worksheet: openpyxl.worksheet.worksheet.Worksheet,
    sheet_index: int,
    hidden: bool,
) -> list[Block]:
    blocks: list[Block] = []
    for row in worksheet.iter_rows():
        for cell in row:
            value = cell.value
            if value is None:
                continue
            if isinstance(value, str) and value == "":
                continue
            text = value if isinstance(value, str) else _value_to_text(value)
            meta: dict[str, Any] = {
                "sheet": worksheet.title,
                "cell": cell.coordinate,
                "row": int(cell.row),
                "col": int(cell.column),
                "hidden": hidden,
                "sheet_state": str(getattr(worksheet, "sheet_state", "visible")),
                # 写回（redact）需要知道原始类型/公式；text 永远是字符串。
                "data_type": getattr(cell, "data_type", None),
                "value_type": type(value).__name__,
            }
            blocks.append(
                Block(
                    id=f"sheet{sheet_index}:{cell.coordinate}",
                    text=text,
                    page=sheet_index,
                    kind="hidden" if hidden else "table_cell",
                    rect=None,
                    meta=meta,
                )
            )
    return blocks


def _value_to_text(value: Any) -> str:
    """非字符串单元格转成检测/展示用文本；公式（str）原样保留。"""
    try:
        return str(value)
    except Exception:  # pragma: no cover - 极端对象
        return repr(value)
