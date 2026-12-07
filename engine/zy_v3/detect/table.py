"""Header/label-aware table detection.

Why: generic text rules see CSV/XLSX/DOCX table values but not the column header
or adjacent cell label. A name in a "姓名" column has no "Name:" prefix, so it is
missed. This detector maps sensitive headers/labels to the value cell.

Supported:
- text: CSV/TSV-like header row + data rows
- xlsx: table_cell blocks with sheet/row/col metadata + a header row
- docx: table_cell blocks with row/col metadata + label/value cell pairs
"""
from __future__ import annotations

import re
from collections import defaultdict

from ..contracts import Block, Document, Entity, Span

# order matters: more specific first
_HEADER_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("身份证", "证件号", "准考证号"), "ID_NUMBER"),
    (("银行卡号", "银行账号", "银行卡", "卡号"), "CARD"),
    (("手机号", "手机", "电话", "联系方式"), "PHONE"),
    (("邮箱", "e-mail", "email"), "EMAIL"),
    (("出生日期", "出生年月", "生日"), "DATE"),
    (("地址", "住址"), "ADDRESS"),
    (("姓名", "名字", "联系人", "客户名"), "PERSON"),
    (("\u62db\u5f55\u673a\u5173", "\u62db\u5f55\u673a\u5173\u540d\u79f0", "\u62db\u5f55\u5355\u4f4d"), "ORG"),
    (("\u6bd5\u4e1a\u9662\u6821", "\u6bd5\u4e1a\u5b66\u6821", "\u9662\u6821", "\u5b66\u6821"), "ORG"),
)


def _norm_header(value: str) -> str:
    return re.sub(r"[\s_\-：:()（）\[\]【】]+", "", str(value)).casefold()


_EXACT_HEADERS = {key.casefold() for keys, _etype in _HEADER_MAP for key in keys}


def _etype_for_header_exact(value: str) -> str | None:
    low = _norm_header(value)
    if low not in _EXACT_HEADERS:
        return None
    return _etype_for_header(value)


def _etype_for_header(value: str) -> str | None:
    low = _norm_header(value)
    for keys, etype in _HEADER_MAP:
        if any(key.casefold() in low for key in keys):
            return etype
    return None


def _entity(block: Block, etype: str, value: str, start: int, end: int,
            rule: str) -> Entity:
    return Entity(
        etype=etype, value=value,
        spans=[Span(block_id=block.id, start=start, end=end,
                    page=block.page, rect=block.rect)],
        tier="general", confidence=0.85, origin="rule",
        status="accepted", rule_id=rule,
    )


def _text_tables(doc: Document) -> list[Entity]:
    out: list[Entity] = []
    header: list[str] | None = None
    for block in doc.blocks():
        if block.kind != "text" or not block.text.strip():
            continue
        parts = block.text.split(",")
        mapped = [(idx, _etype_for_header(part))
                  for idx, part in enumerate(parts) if _etype_for_header(part)]
        if header is None:
            if len(parts) >= 3 and mapped:
                header = parts
            continue
        if len(parts) != len(header):
            continue
        offset = 0
        for idx, part in enumerate(parts):
            if idx < len(header):
                etype = _etype_for_header(header[idx])
                value = part.strip().strip('"')
                if etype and value:
                    start = offset + (len(part) - len(part.lstrip()))
                    out.append(_entity(block, etype, value, start,
                                       start + len(value), "table.header"))
            offset += len(part) + 1
    return out


def _xlsx_tables(doc: Document) -> list[Entity]:
    cells: dict[tuple[str, int, int], Block] = {}
    sheets: set[str] = set()
    for block in doc.blocks():
        meta = block.meta or {}
        if block.kind != "table_cell" or "sheet" not in meta:
            continue
        sheet = str(meta["sheet"])
        sheets.add(sheet)
        try:
            row, col = int(meta["row"]), int(meta["col"])
        except (KeyError, TypeError, ValueError):
            continue
        cells[(sheet, row, col)] = block

    out: list[Entity] = []
    for sheet in sheets:
        sheet_cells = {k: v for k, v in cells.items() if k[0] == sheet}
        rows = defaultdict(dict)
        for (_s, row, col), block in sheet_cells.items():
            rows[row][col] = block
        header_row = None
        header_map: dict[int, str] = {}
        for row in sorted(rows):
            mapping = {col: _etype_for_header(block.text)
                       for col, block in rows[row].items()}
            mapping = {c: e for c, e in mapping.items() if e}
            if len(mapping) >= 1:
                header_row, header_map = row, mapping
                break
        if header_row is None:
            continue
        for row in sorted(rows):
            if row <= header_row:
                continue
            for col, etype in header_map.items():
                block = rows[row].get(col)
                if block is None:
                    continue
                value = block.text.strip()
                if value and _etype_for_header(value) is None:
                    out.append(_entity(block, etype, value, 0, len(block.text),
                                       "table.header"))
        # label cell -> right-side value cell (手机 | 139..., 银行卡 | 622...)
        for (_s, row, col), block in sheet_cells.items():
            etype = _etype_for_header(block.text)
            if etype is None:
                continue
            for next_col in range(col + 1, col + 4):
                vb = sheet_cells.get((_s, row, next_col))
                if vb is None or not vb.text.strip():
                    continue
                val = vb.text.strip()
                if _etype_for_header(val) is not None:
                    continue
                out.append(_entity(vb, etype, val, 0, len(vb.text),
                                   "table.header"))
                break
    return out


def _pdf_tables(doc: Document) -> list[Entity]:
    """OCR/native PDF blocks: header cell + vertical column by x geometry."""
    out: list[Entity] = []
    for page in doc.pages:
        blocks = [b for b in page.blocks if b.text.strip() and b.rect]
        for header in blocks:
            etype = _etype_for_header_exact(header.text.strip())
            if etype is None or len(header.text.strip()) > 12:
                continue
            hx0, hy0, hx1, hy1 = (float(v) for v in header.rect)
            tol = max(10.0, (hx1 - hx0) * 0.45)
            values = []
            for block in blocks:
                if block is header:
                    continue
                vx0, vy0, vx1, vy1 = (float(v) for v in block.rect)
                if vy1 >= hy0:          # must be below the header
                    continue
                if vx1 < hx0 - tol or vx0 > hx1 + tol:
                    continue
                value = block.text.strip()
                if not value or len(value) > 20:
                    continue
                if _etype_for_header(value) is not None:
                    continue
                values.append(block)
            if len(values) < 2:
                continue
            for block in values:
                value = block.text.strip()
                out.append(_entity(block, etype, value, 0, len(block.text),
                                   "table.pdf_column"))
    # de-duplicate exact (etype,value,block)
    seen: set[tuple] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, entity.value,
               entity.spans[0].block_id if entity.spans else "")
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique


def _docx_tables(doc: Document) -> list[Entity]:
    cells: dict[tuple[int, int, int], Block] = {}
    for block in doc.blocks():
        meta = block.meta or {}
        if block.kind != "table_cell" or "table" not in meta:
            continue
        try:
            key = (int(meta["table"]), int(meta["row"]), int(meta["col"]))
        except (KeyError, TypeError, ValueError):
            continue
        cells[key] = block

    out: list[Entity] = []
    tables: dict[int, dict[int, dict[int, Block]]] = defaultdict(lambda: defaultdict(dict))
    for (table, row, col), block in cells.items():
        tables[table][row][col] = block

    # Header-column pass: a sensitive header (e.g. 姓名) plus values below it.
    for table, row_map in tables.items():
        header_row = None
        header_map: dict[int, str] = {}
        for row in sorted(row_map):
            mapping = {col: _etype_for_header(block.text)
                       for col, block in row_map[row].items()}
            mapping = {c: e for c, e in mapping.items() if e}
            if mapping:
                header_row, header_map = row, mapping
                break
        if header_row is None:
            continue
        seen_values: set[tuple[int, str]] = set()
        for row in sorted(row_map):
            if row <= header_row:
                continue
            for col, etype in header_map.items():
                block = row_map[row].get(col)
                if block is None:
                    continue
                value = block.text.strip()
                if not value or _etype_for_header(value) is not None:
                    continue
                key = (col, value.casefold())
                if key in seen_values:
                    continue
                seen_values.add(key)
                out.append(_entity(block, etype, value, 0, len(block.text),
                                   "table.header_column"))

    for (table, row, col), block in cells.items():
        etype = _etype_for_header(block.text)
        if etype is None:
            continue
        # label cell -> next non-empty cell in the same row
        for next_col in range(col + 1, col + 4):
            value_block = cells.get((table, row, next_col))
            if value_block is None or not value_block.text.strip():
                continue
            value = value_block.text.strip()
            out.append(_entity(value_block, etype, value, 0,
                               len(value_block.text), "table.label"))
            break
    return out


def detect_table(doc: Document) -> list[Entity]:
    fmt = (doc.fmt or "").lower()
    if fmt == "text":
        return _text_tables(doc)
    if fmt == "xlsx":
        return _xlsx_tables(doc)
    if fmt == "docx":
        return _docx_tables(doc)
    if fmt == "pdf":
        return _pdf_tables(doc)
    return []
