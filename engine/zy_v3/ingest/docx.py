"""DOCX 解析（python-docx）：body / 表格 / 页眉 / 页脚 / 脚注 / 批注。

契约（docs/CONTRACT.md §1/§2）：

* 一个 run 一个 ``Block``（``rect=None``），``meta`` 至少包含
  ``{"part": "body|header|footer|footnote|comment", "run": i, "para": j}``；
* body、header、footer、footnote、comment **全覆盖**；同时穿透：
  - 内容控件 ``w:sdt`` / 块级 ``w:ins``、``w:del`` 包装（python-docx 的
    ``iter_inner_content`` 不覆盖），
  - 文本框 ``w:txbxContent``（DrawingML/VML），``meta["textbox"]=True``；
* 隐藏文本（``w:vanish`` / ``w:specVanish`` / 隐藏样式）不得丢弃，须进 Block 并标
  ``meta["hidden"]=True``、``kind="hidden"``；
* 修订（``w:ins``/``w:del``）里的文本也尽量提取：``w:delText`` 标 ``meta["deleted"]=True``
  且 ``kind="hidden"``（交付前必须清理，ingest 不静默丢掉，否则检测不到）。

Block id：

* body 段落 ``body:p{para}:r{run}``；body 表格 ``table:t{t}:r{row}:c{col}:p{para}:r{run}``；
* 页眉/页脚 ``header|footer:s{section}:{variant}:p{para}:r{run}``；
* 脚注 ``footnote:{id}:p{para}:r{run}``；批注 ``comment:{id}:p{para}:r{run}``；
* 文本框在所在段落前缀后追加 ``:txbx{n}``。

``Document.handle`` 保存打开中的 ``docx.document.Document``（redact 可复用），
``Document.meta["handle"]`` 标注类型。
"""
from __future__ import annotations

import os
import zipfile
from typing import Any, Iterator

from docx import Document as _DocxDocument
from docx.opc.exceptions import PackageNotFoundError
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph

from zy_v3.contracts import Block, Document, Page
from zy_v3.errors import CorruptDocument, EncryptedDocument

__all__ = ["parse"]

# OLE2/CFB 复合文档头：加密的 OOXML（Office 加密容器）不是 zip 包，会以这个头开始。
_OLE_SIGNATURE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

#: (part, 容器属性名, 变体名)；同一 section 的六个页眉/页脚容器
_HEADER_FOOTER_VARIANTS = (
    ("header", "header", "default"),
    ("header", "first_page_header", "first"),
    ("header", "even_page_header", "even"),
    ("footer", "footer", "default"),
    ("footer", "first_page_footer", "first"),
    ("footer", "even_page_footer", "even"),
)

# 计数 key 与 part 一致；hidden 单独计数（隐藏 run 可能出现在任一 part）。
_COUNT_PARTS = ("body", "header", "footer", "footnote", "comment")


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str) -> Document:
    """解析 DOCX，返回 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    document = _open_document(source)

    blocks: list[Block] = []
    warnings: list[str] = []
    counts: dict[str, int] = {part: 0 for part in _COUNT_PARTS}
    counts["hidden"] = 0
    parts: dict[str, Any] = {"headers": [], "footers": [], "footnotes": False, "comments": False}

    _extract_body(document, blocks, counts, warnings)
    _extract_header_footer(document, blocks, counts, warnings, parts)

    footnotes_part = _find_package_part(document, "footnotes.xml")
    if footnotes_part is not None:
        parts["footnotes"] = True
        _extract_footnotes(document, footnotes_part, blocks, counts, warnings)

    comments_part = _find_package_part(document, "comments.xml")
    if comments_part is not None:
        parts["comments"] = True
        _extract_comments(document, comments_part, blocks, counts, warnings)

    has_text = any(block.text.strip() for block in blocks)
    page = Page(index=0, width=0.0, height=0.0, blocks=blocks, has_text=has_text,
                image_area_ratio=0.0)
    meta: dict[str, Any] = {
        "parser": "python-docx",
        "counts": counts,
        "warnings": warnings,
        "parts": parts,
        "handle": "docx.document.Document",
        "handle_note": "Document.handle is the python-docx Document (do not save it as-is)",
        "ocr_used": False,
    }
    return Document(source=source, fmt="docx", pages=[page], meta=meta, handle=document)


def _open_document(source: str) -> _DocxDocument:
    magic = _read_magic(source)
    if magic is not None and magic.startswith(_OLE_SIGNATURE):
        raise EncryptedDocument(
            "DOCX is an encrypted OOXML container (OLE2/CFB); password required",
            detail={"path": source},
        )
    try:
        return _DocxDocument(source)
    except PackageNotFoundError as exc:
        raise CorruptDocument(
            "DOCX package could not be opened (missing or not a valid OOXML package)",
            detail={"path": source, "reason": str(exc)},
        ) from exc
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as exc:
        raise CorruptDocument(
            "DOCX could not be read",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc


def _read_magic(source: str, size: int = 8) -> bytes | None:
    try:
        with open(source, "rb") as handle:
            return handle.read(size)
    except OSError:
        return None


# ────────────────────────────── body / 表格 ──────────────────────────────

def _iter_container_items(element: Any) -> Iterator[tuple[str, Any]]:
    """按顺序产出容器内的块级元素 ``("paragraph", w:p)`` / ``("table", w:tbl)``。

    递归穿透 ``w:sdt``（内容控件）/ ``w:ins`` / ``w:del`` / ``w:customXml`` 等块级包装
    元素（python-docx 的 ``iter_inner_content`` 不覆盖它们）；不进入 ``w:p``（文本框内
    段落由 :func:`_emit_paragraph` 处理），也不进入 ``w:tbl``（单元格由
    :func:`_emit_table` 处理）。
    """
    for child in element.iterchildren():
        tag = child.tag
        if tag == qn("w:p"):
            yield "paragraph", child
        elif tag == qn("w:tbl"):
            yield "table", child
        else:
            yield from _iter_container_items(child)


def _extract_body(
    document: _DocxDocument,
    blocks: list[Block],
    counts: dict[str, int],
    warnings: list[str],
) -> None:
    parent = document._body
    paragraph_index = 0
    table_index = 0
    try:
        for kind, element in _iter_container_items(document.element.body):
            if kind == "table":
                _emit_table(document, Table(element, parent), f"table:t{table_index}",
                            "body", table_index, blocks, counts)
                table_index += 1
            else:
                _emit_paragraph(document, Paragraph(element, parent), "body", "body",
                                paragraph_index, blocks, counts)
                paragraph_index += 1
    except Exception as exc:  # pragma: no cover - 损坏的文档树
        warnings.append(f"body: extraction failed: {type(exc).__name__}: {exc}")


def _emit_table(
    document: _DocxDocument,
    table: Table,
    prefix: str,
    part: str,
    table_index: int,
    blocks: list[Block],
    counts: dict[str, int],
    seen_tcs: list[Any] | None = None,
) -> None:
    """按行/列展开表格；合并单元格按底层 ``w:tc`` 去重，避免同一 run 出多个 Block。"""
    if seen_tcs is None:
        seen_tcs = []
    for row_index, row in enumerate(table.rows):
        for col_index, cell in enumerate(row.cells):
            tc = getattr(cell, "_tc", None)
            if tc is not None:
                if any(tc is seen for seen in seen_tcs):
                    continue
                seen_tcs.append(tc)
            cell_prefix = f"{prefix}:r{row_index}:c{col_index}"
            extra_meta = {"table": table_index, "row": row_index, "col": col_index}
            force_kind = "table_cell" if part == "body" else None
            paragraph_index = 0
            nested_index = 0
            content_element = tc if tc is not None else cell._tc
            for kind, element in _iter_container_items(content_element):
                if kind == "table":
                    _emit_table(document, Table(element, cell),
                                f"{cell_prefix}:t{nested_index}", part, table_index,
                                blocks, counts, seen_tcs)
                    nested_index += 1
                else:
                    _emit_paragraph(document, Paragraph(element, cell), part,
                                    cell_prefix, paragraph_index, blocks, counts,
                                    extra_meta=extra_meta, force_kind=force_kind)
                    paragraph_index += 1


# ────────────────────────────── 页眉 / 页脚 ──────────────────────────────

def _extract_header_footer(
    document: _DocxDocument,
    blocks: list[Block],
    counts: dict[str, int],
    warnings: list[str],
    parts: dict[str, Any],
) -> None:
    try:
        sections = list(document.sections)
    except Exception as exc:  # pragma: no cover
        warnings.append(f"sections: cannot read sections: {type(exc).__name__}: {exc}")
        return

    seen_partnames: set[str] = set()
    for section_index, section in enumerate(sections):
        for part, attribute, variant in _HEADER_FOOTER_VARIANTS:
            try:
                container = getattr(section, attribute)
                # is_linked_to_previous 必须在访问 .part/.paragraphs 之前判断：
                # 访问 linked 容器会凭空创建空的 header/footer part。
                if container.is_linked_to_previous:
                    continue
                partname = str(container.part.partname)
            except Exception as exc:
                warnings.append(
                    f"{part}[section={section_index},variant={variant}]: cannot access: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue
            if partname in seen_partnames:
                continue
            seen_partnames.add(partname)
            parts["headers" if part == "header" else "footers"].append(partname)

            prefix = f"{part}:s{section_index}:{variant}"
            extra_meta = {"section": section_index, "variant": variant}
            try:
                paragraph_index = 0
                table_index = 0
                for kind, element in _iter_container_items(container._element):
                    if kind == "table":
                        _emit_table(document, Table(element, container),
                                    f"{prefix}:t{table_index}", part, table_index,
                                    blocks, counts)
                        table_index += 1
                    else:
                        _emit_paragraph(document, Paragraph(element, container), part,
                                        prefix, paragraph_index, blocks, counts,
                                        extra_meta=extra_meta)
                        paragraph_index += 1
            except Exception as exc:  # pragma: no cover
                warnings.append(
                    f"{part}[section={section_index},variant={variant}]: extraction failed: "
                    f"{type(exc).__name__}: {exc}"
                )


# ────────────────────────────── 脚注 / 批注 ──────────────────────────────

def _find_package_part(document: _DocxDocument, suffix: str) -> Any | None:
    try:
        for part in document.part.package.iter_parts():
            if str(part.partname).lower().endswith(suffix.lower()):
                return part
    except Exception:  # pragma: no cover - 包关系异常时跳过（并会被调用方记 warning? 否）
        return None
    return None


def _extract_footnotes(
    document: _DocxDocument,
    part: Any,
    blocks: list[Block],
    counts: dict[str, int],
    warnings: list[str],
) -> None:
    try:
        root = parse_xml(part.blob)
    except Exception as exc:
        warnings.append(f"footnotes: cannot parse footnotes.xml: {type(exc).__name__}: {exc}")
        return
    try:
        for footnote in root.iter(qn("w:footnote")):
            footnote_type = footnote.get(qn("w:type"))
            if footnote_type in ("separator", "continuationSeparator", "continuationNotice"):
                continue
            footnote_id = footnote.get(qn("w:id"))
            if footnote_id is not None:
                try:
                    if int(footnote_id) <= 0:
                        continue
                except ValueError:
                    pass
            prefix = f"footnote:{footnote_id}"
            for paragraph_index, paragraph in enumerate(footnote.iter(qn("w:p"))):
                _emit_xml_paragraph(
                    document, paragraph, "footnote", prefix, paragraph_index,
                    blocks, counts, {"footnote": footnote_id},
                )
    except Exception as exc:  # pragma: no cover
        warnings.append(f"footnotes: extraction failed: {type(exc).__name__}: {exc}")


def _extract_comments(
    document: _DocxDocument,
    part: Any,
    blocks: list[Block],
    counts: dict[str, int],
    warnings: list[str],
) -> None:
    try:
        root = parse_xml(part.blob)
    except Exception as exc:
        warnings.append(f"comments: cannot parse comments.xml: {type(exc).__name__}: {exc}")
        return
    try:
        for comment in root.iter(qn("w:comment")):
            comment_id = comment.get(qn("w:id"))
            author = comment.get(qn("w:author")) or ""
            prefix = f"comment:{comment_id}"
            extra_meta = {"comment": comment_id, "author": author}
            for paragraph_index, paragraph in enumerate(comment.iter(qn("w:p"))):
                _emit_xml_paragraph(
                    document, paragraph, "comment", prefix, paragraph_index,
                    blocks, counts, extra_meta,
                )
    except Exception as exc:  # pragma: no cover
        warnings.append(f"comments: extraction failed: {type(exc).__name__}: {exc}")


# ────────────────────────────── run -> Block ──────────────────────────────

def _emit_paragraph(
    document: _DocxDocument,
    paragraph: Paragraph,
    part: str,
    prefix: str,
    paragraph_index: int,
    blocks: list[Block],
    counts: dict[str, int],
    extra_meta: dict[str, Any] | None = None,
    force_kind: str | None = None,
) -> None:
    try:
        paragraph_hidden = _style_is_hidden(getattr(paragraph, "style", None))
        paragraph_element = paragraph._p
    except Exception:  # pragma: no cover
        return
    for run_index, run_element in enumerate(_iter_run_elements(paragraph_element)):
        text = _element_run_text(run_element)
        if not text:
            continue
        flags = _element_run_flags(run_element)
        if paragraph_hidden:
            flags["hidden"] = True
        if _run_style_is_hidden(document, run_element):
            flags["hidden"] = True
        _append_block(blocks, counts, prefix=prefix, part=part,
                      paragraph_index=paragraph_index, run_index=run_index,
                      text=text, flags=flags, extra_meta=extra_meta,
                      force_kind=force_kind)

    # 文本框（DrawingML / VML 均落在 w:txbxContent 里）的段落不经过 body 块级遍历，
    # 这里单独提取，否则文本框里的 PII 会漏检（redact 是按 value_map 删除的）。
    for textbox_index, textbox_paragraph in enumerate(
        _iter_textbox_paragraphs(paragraph_element)
    ):
        textbox_meta = dict(extra_meta or {})
        textbox_meta["textbox"] = True
        _emit_xml_paragraph(
            document, textbox_paragraph, part,
            f"{prefix}:txbx{textbox_index}", 0,
            blocks, counts, textbox_meta,
        )


def _iter_textbox_paragraphs(paragraph_element: Any) -> Iterator[Any]:
    """产出段落子树中文本框（``w:txbxContent``）内的全部 ``w:p``（含嵌套文本框）。"""
    seen: list[Any] = []
    for textbox in paragraph_element.iter(qn("w:txbxContent")):
        for nested in textbox.iter(qn("w:p")):
            if any(nested is previous for previous in seen):
                continue
            seen.append(nested)
            yield nested


def _emit_xml_paragraph(
    document: _DocxDocument,
    paragraph_element: Any,
    part: str,
    prefix: str,
    paragraph_index: int,
    blocks: list[Block],
    counts: dict[str, int],
    extra_meta: dict[str, Any] | None = None,
) -> None:
    for run_index, run_element in enumerate(_iter_run_elements(paragraph_element)):
        text = _element_run_text(run_element)
        if not text:
            continue
        flags = _element_run_flags(run_element)
        if _run_style_is_hidden(document, run_element):
            flags["hidden"] = True
        _append_block(blocks, counts, prefix=prefix, part=part,
                      paragraph_index=paragraph_index, run_index=run_index,
                      text=text, flags=flags, extra_meta=extra_meta)


def _append_block(
    blocks: list[Block],
    counts: dict[str, int],
    *,
    prefix: str,
    part: str,
    paragraph_index: int,
    run_index: int,
    text: str,
    flags: dict[str, bool],
    extra_meta: dict[str, Any] | None,
    force_kind: str | None = None,
) -> None:
    kind = force_kind or _KIND_BY_PART.get(part, "text")
    hidden = bool(flags.get("hidden"))
    deleted = bool(flags.get("deleted"))
    if hidden or deleted:
        kind = "hidden"
    meta: dict[str, Any] = {"part": part, "run": run_index, "para": paragraph_index}
    if extra_meta:
        meta.update(extra_meta)
    if hidden:
        meta["hidden"] = True
    if deleted:
        meta["deleted"] = True
    blocks.append(
        Block(
            id=f"{prefix}:p{paragraph_index}:r{run_index}",
            text=text,
            page=0,
            kind=kind,
            rect=None,
            meta=meta,
        )
    )
    counts[part] = counts.get(part, 0) + 1
    if hidden or deleted:
        counts["hidden"] += 1


_KIND_BY_PART = {
    "body": "text",
    "header": "header",
    "footer": "footer",
    "footnote": "text",
    "comment": "comment",
}


def _iter_run_elements(element: Any) -> Iterator[Any]:
    """按 XML 顺序产出一个段落内的 ``w:r`` 元素。

    递归穿透 ``w:ins`` / ``w:del`` / ``w:hyperlink`` / ``w:smartTag`` / ``w:sdt`` /
    ``w:fldSimple`` 等包装元素；不进入嵌套的 ``w:p``（文本框段落另算）也不进入
    ``w:r`` 自身（避免把 drawing 里的内容误当正文）。
    """
    for child in element.iterchildren():
        tag = child.tag
        if tag == qn("w:r"):
            yield child
        elif tag == qn("w:p"):
            continue
        elif tag in (qn("w:rPr"), qn("w:pPr")):
            continue
        else:
            yield from _iter_run_elements(child)


def _element_run_text(run_element: Any) -> str:
    parts: list[str] = []
    for child in run_element:
        tag = child.tag
        if tag in (qn("w:t"), qn("w:delText")):
            parts.append(child.text or "")
        elif tag == qn("w:tab"):
            parts.append("\t")
        elif tag in (qn("w:br"), qn("w:cr")):
            parts.append("\n")
        elif tag == qn("w:noBreakHyphen"):
            parts.append("-")
        elif tag == qn("w:softHyphen"):
            parts.append("\u00ad")
    return "".join(parts)


def _element_run_flags(run_element: Any) -> dict[str, bool]:
    hidden = False
    deleted = False
    try:
        run_properties = run_element.find(qn("w:rPr"))
        if run_properties is not None:
            if run_properties.find(qn("w:vanish")) is not None:
                hidden = True
            if run_properties.find(qn("w:specVanish")) is not None:
                hidden = True
        if run_element.find(qn("w:delText")) is not None:
            deleted = True
        parent = run_element.getparent()
        if parent is not None and parent.tag in (qn("w:del"), qn("w:moveFrom")):
            deleted = True
    except Exception:  # pragma: no cover - lxml 异常时按可见处理
        pass
    return {"hidden": hidden, "deleted": deleted}


def _run_style_is_hidden(document: _DocxDocument, run_element: Any) -> bool:
    try:
        run_properties = run_element.find(qn("w:rPr"))
        if run_properties is None:
            return False
        style_reference = run_properties.find(qn("w:rStyle"))
        if style_reference is None:
            return False
        style_id = style_reference.get(qn("w:val"))
        if not style_id:
            return False
        return _style_is_hidden(document.styles[style_id])
    except Exception:  # pragma: no cover - 样式缺失时无法判定
        return False


def _style_is_hidden(style: Any) -> bool:
    """沿样式继承链判断 ``font.hidden``。"""
    if style is None:
        return False
    seen: set[int] = set()
    current = style
    while current is not None:
        marker = id(current)
        if marker in seen:
            break
        seen.add(marker)
        try:
            if bool(getattr(current, "font", None) and current.font.hidden):
                return True
        except Exception:  # pragma: no cover
            pass
        try:
            current = current.base_style
        except Exception:  # pragma: no cover
            break
    return False
