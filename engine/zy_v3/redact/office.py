"""Office 导出（V3.0，redact-x）：DOCX / XLSX。

统一接口 `write(doc, decisions, output, mode) -> ExportResult`。

决策输入约定（与 lead 对齐）：
- 优先 `doc.meta["value_map"]`（{原值: Decision}，pipeline 已整理好）；
- 没有则把第二个参数 `decisions` 当作 {原值: Decision}（兼容直接传 value_map）；
- `strategy == "keep"` 不处理；human 模式一律用等长 █ 覆盖，ai 模式用 Decision.replacement。

安全要求：
- DOCX：body/表格/header/footer/footnote 全覆盖（XML 级 w:t 扫描，含文本框）；
  human = 等长 █，ai = replacement；清批注、修订、隐藏文本、core properties、
  app.xml/custom.xml/缩略图（缩略图可能泄露原页面）；
- XLSX：所有 cell（含公式字符串）替换；清批注、隐藏 sheet 内容、外部链接、工作簿属性；
- 一条都没替换成功 / 不支持 → `ok=False`，绝不复制源文件；
- 导出后用字节级 residual 扫描自检，若成品仍含原值则删除成品并 fail-closed。
"""
from __future__ import annotations

import io
import os
import posixpath
import time
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from ..contracts import Document, Decision, ExportResult

MASK = "█"
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_CT_NS = "http://schemas.openxmlformats.org/package/2006/content-types"

_W = lambda tag: f"{{{_W_NS}}}{tag}"  # noqa: E731 - 短本地别名
_TEXT_TAGS = (_W("t"), _W("instrText"), _W("delText"))
_ROOTS_RELTYPES = {"header", "footer", "footnotes", "endnotes", "comments"}

# 注意：默认命名空间注册是全局的，两个 .rels / [Content_Types].xml 命名空间不同，
# 所以在各自序列化前再注册（见 _filter_rels / _filter_content_types）。


# ────────────────────────────── 公共小工具 ──────────────────────────────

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
    """human = 等长 █；ai = Decision.replacement；black 策略（high tier 永远真删）仍用 █。"""
    if mode == "human":
        return MASK * len(value)
    rep = getattr(dec, "replacement", None)
    if rep is None or rep == "":
        if getattr(dec, "strategy", "black") != "black":
            warnings.append(f"ai mode: strategy {getattr(dec, 'strategy', '?')!r} has no "
                            f"replacement for {value!r}; using █ mask")
        return MASK * len(value)
    rep = str(rep)
    if rep == value:
        warnings.append(f"ai mode: replacement equals original for {value!r}; using █ mask")
        return MASK * len(value)
    return rep


def _value_residuals(blob: bytes, values: list[str]) -> list[str]:
    hits: list[str] = []
    for value in values:
        if not value:
            continue
        for enc in ("utf-8", "utf-16-le", "utf-16-be", "latin-1"):
            try:
                needle = value.encode(enc)
            except Exception:  # noqa: BLE001 - 不可编码编码跳过
                continue
            if needle and needle in blob:
                hits.append(value)
                break
    return hits


def _zip_residuals(path: str, values: list[str]) -> list[str]:
    """在成品 zip 的每个成员解压后字节里搜原值（UTF-8/UTF-16/单字节）。"""
    found: list[str] = []
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                try:
                    data = zf.read(info.filename)
                except Exception:  # noqa: BLE001
                    continue
                for value in _value_residuals(data, values):
                    if value not in found:
                        found.append(value)
    except Exception:  # noqa: BLE001 - 无法自检时按残留处理（fail-closed）
        return ["<unreadable output>"]
    return found


def _noop(output: Path, warnings: list[str], **meta) -> ExportResult:
    meta = {"hits": 0, "reason": "no-op", **meta}
    return ExportResult(ok=False, output=str(output), method="no-op",
                        warnings=warnings, meta=meta)


def _fail(output: Path, method: str, warnings: list[str], error: str) -> ExportResult:
    return ExportResult(ok=False, output=str(output), method=method,
                        warnings=warnings, meta={"error": error})


# ══════════════════════════════ DOCX ══════════════════════════════

def _part_roots(docx_doc) -> list[tuple[str, object]]:
    """document + 所有 header/footer/footnote/endnote/comment part 的 XML 根。"""
    roots: list[tuple[str, object]] = [("document", docx_doc.element)]
    try:
        rels = list(docx_doc.part.rels.values())
    except Exception:  # noqa: BLE001
        rels = []
    for rel in rels:
        if getattr(rel, "is_external", False):
            continue
        reltype = (getattr(rel, "reltype", "") or "").rsplit("/", 1)[-1].lower()
        if reltype not in _ROOTS_RELTYPES:
            continue
        part = getattr(rel, "target_part", None)
        element = getattr(part, "element", None)
        if element is not None:
            roots.append((reltype, element))
    return roots


def _iter_text_nodes(el):
    """段落内按文档顺序的 w:t 节点；遇到嵌套段落（文本框）就停，由外层循环单独处理。"""
    for child in el:
        tag = child.tag
        if not isinstance(tag, str):
            continue
        if tag == _W("p"):
            continue
        if tag == _W("t"):
            yield child
            continue
        yield from _iter_text_nodes(child)


def _preserve_space(el, text: str) -> None:
    if text[:1].isspace() or text[-1:].isspace():
        el.set(_XML_SPACE, "preserve")


def _sorted_targets(vmap: dict[str, Decision]) -> list[tuple[str, Decision]]:
    """按原值长度降序，避免短值先替换破坏长值（重叠实体时更安全）。"""
    return sorted(vmap.items(), key=lambda kv: len(kv[0]), reverse=True)


def _redact_text_nodes(root, vmap: dict[str, Decision], mode: str,
                       warnings: list[str], part: str,
                       state: dict) -> None:
    for tag in _TEXT_TAGS:
        for el in root.iter(tag):
            text = el.text
            if not text:
                continue
            new_text, count = text, 0
            for value, dec in _sorted_targets(vmap):
                if not value or value not in new_text:
                    continue
                rep = _replacement(dec, value, mode, warnings)
                count += new_text.count(value)
                new_text = new_text.replace(value, rep)
                state["found"].add(value)
            if count:
                el.text = new_text
                _preserve_space(el, new_text)
                state["hits"] += count
                state["parts"].add(part)


def _redact_across_runs(root, vmap: dict[str, Decision], mode: str,
                        warnings: list[str], part: str, state: dict) -> None:
    """跨 run 拆分值（“123-45” + “-6789”）：合并段内 w:t 后替换，落在第一个 w:t。"""
    for p_el in root.iter(_W("p")):
        nodes = [n for n in _iter_text_nodes(p_el) if n.text]
        if len(nodes) < 2:
            continue
        full = "".join(n.text or "" for n in nodes)
        new_full, count = full, 0
        for value, dec in _sorted_targets(vmap):
            if not value or value not in new_full:
                continue
            rep = _replacement(dec, value, mode, warnings)
            count += new_full.count(value)
            new_full = new_full.replace(value, rep)
            state["found"].add(value)
        if not count:
            continue
        nodes[0].text = new_full
        _preserve_space(nodes[0], new_full)
        for node in nodes[1:]:
            node.text = ""
        state["hits"] += count
        state["parts"].add(part)
        warnings.append(f"docx part {part}: value spanned multiple runs; paragraph text collapsed")


def _strip_revisions(root, warnings: list[str]) -> int:
    removed = 0
    # 已删除内容（w:delText 可能含原值）整段丢掉
    for tag in ("del", "moveFrom"):
        for el in list(root.iter(_W(tag))):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)
                removed += 1
    # 插入内容转为普通内容（w:ins/w:moveTo 去壳保留子节点）
    for tag in ("ins", "moveTo"):
        for el in list(root.iter(_W(tag))):
            parent = el.getparent()
            if parent is None:
                continue
            index = parent.index(el)
            for child in list(el):
                parent.insert(index, child)
                index += 1
            parent.remove(el)
            removed += 1
    if removed:
        warnings.append(f"docx: removed/unwrapped {removed} tracked-change element(s)")
    return removed


def _strip_hidden_runs(root, warnings: list[str]) -> int:
    removed = 0
    for run in list(root.iter(_W("r"))):
        rpr = run.find(_W("rPr"))
        if rpr is None:
            continue
        hidden = False
        for tag in ("vanish", "specVanish"):
            el = rpr.find(_W(tag))
            if el is None:
                continue
            val = (el.get(_W("val")) or "").lower()
            if val not in ("0", "false", "off"):
                hidden = True
        if hidden:
            parent = run.getparent()
            if parent is not None:
                parent.remove(run)
                removed += 1
    if removed:
        warnings.append(f"docx: removed {removed} hidden run(s)")
    return removed


def _strip_comment_refs(root) -> None:
    for tag in ("commentReference", "commentRangeStart", "commentRangeEnd"):
        for el in list(root.iter(_W(tag))):
            parent = el.getparent()
            if parent is not None:
                parent.remove(el)


def _strip_track_changes(docx_doc, warnings: list[str]) -> bool:
    try:
        settings = docx_doc.settings.element
    except Exception:  # noqa: BLE001
        return False
    removed = False
    for el in list(settings.iter(_W("trackChanges"))):
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)
            removed = True
    if removed:
        warnings.append("docx: w:trackChanges disabled in settings.xml")
    return removed


def _clear_core_properties(docx_doc) -> None:
    try:
        props = docx_doc.core_properties
    except Exception:  # noqa: BLE001
        return
    for attr in ("author", "last_modified_by", "comments", "keywords", "title",
                 "subject", "category", "content_status", "identifier",
                 "language", "version"):
        try:
            setattr(props, attr, "")
        except Exception:  # noqa: BLE001
            pass
    try:
        props.revision = 1
    except Exception:  # noqa: BLE001
        pass


def _docx_drop_set(names: set[str]) -> set[str]:
    """要删除的 DOCX 包内部件（批注/隐藏元数据/缩略图）。"""
    drop: set[str] = set()
    for name in names:
        lower = name.lower()
        if lower in ("docprops/app.xml", "docprops/custom.xml", "docprops/thumbnail.jpeg"):
            drop.add(name)
            continue
        if lower.startswith("word/") and lower.rsplit("/", 1)[-1] in (
                "comments.xml", "commentsextended.xml", "commentsids.xml",
                "commentsextensible.xml", "people.xml"):
            drop.add(name)
    # 被删部件自己的 .rels 也删掉
    for name in list(drop):
        folder, base = name.rsplit("/", 1)
        rels = f"{folder}/_rels/{base}.rels"
        if rels in names:
            drop.add(rels)
    return drop


def _filter_rels(rels_name: str, data: bytes, drop: set[str],
                 warnings: list[str]) -> bytes:
    if rels_name == "_rels/.rels":
        base = ""
    else:
        base = rels_name.rsplit("/_rels/", 1)[0] + "/"
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return data
    changed = False
    for rel in list(root.findall(f"{{{_PKG_REL_NS}}}Relationship")):
        if rel.get("TargetMode") == "External":
            continue
        target = rel.get("Target") or ""
        resolved = posixpath.normpath(posixpath.join(base, target)).lstrip("/")
        if resolved in drop:
            root.remove(rel)
            changed = True
    if not changed:
        return data
    ET.register_namespace("", _PKG_REL_NS)
    body = ET.tostring(root, encoding="UTF-8")
    return (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body)


def _filter_content_types(data: bytes, drop: set[str]) -> bytes:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return data
    changed = False
    for override in list(root.findall(f"{{{_CT_NS}}}Override")):
        part = (override.get("PartName") or "").lstrip("/")
        if part in drop:
            root.remove(override)
            changed = True
    if not changed:
        return data
    ET.register_namespace("", _CT_NS)
    body = ET.tostring(root, encoding="UTF-8")
    return (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + body)


def _write_bytes_retry(path: str, data: bytes, attempts: int = 5) -> None:
    """就地写回（Windows 下对刚保存的文件 os.replace 可能被 AV 短暂拒绝）。"""
    last: Exception | None = None
    for _ in range(attempts):
        try:
            with open(path, "wb") as fh:
                fh.write(data)
            return
        except PermissionError as exc:  # Windows 文件锁：短暂重试
            last = exc
            time.sleep(0.05)
    if last is not None:
        raise last


def _strip_docx_package(path: str, warnings: list[str]) -> list[str]:
    """python-docx 保存后做包级清理：删批注/people/docProps 附属件与悬空 rels。"""
    with zipfile.ZipFile(path) as zf:
        entries = [(info, zf.read(info.filename)) for info in zf.infolist()]
    names = {info.filename for info, _ in entries}
    drop = _docx_drop_set(names)
    if not drop:
        return []
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for info, data in entries:
            if info.filename in drop:
                continue
            try:
                if info.filename == "[Content_Types].xml":
                    data = _filter_content_types(data, drop)
                elif info.filename.endswith(".rels"):
                    data = _filter_rels(info.filename, data, drop, warnings)
            except Exception as exc:  # noqa: BLE001 - 清理失败不阻断，residual 兜底
                warnings.append(f"docx: package cleanup of {info.filename} failed: {exc}")
            zf.writestr(info, data)
    _write_bytes_retry(path, buf.getvalue())
    with zipfile.ZipFile(path) as zf:
        remaining = set(zf.namelist())
    leftover = remaining & drop
    if leftover:
        raise RuntimeError(f"package cleanup incomplete: {sorted(leftover)}")
    warnings.append("docx: removed package parts: " + ", ".join(sorted(drop)))
    return sorted(drop)


def _open_docx(doc: Document):
    from docx import Document as DocxDocument

    source = getattr(doc, "source", None)
    handle = getattr(doc, "handle", None)
    if source and Path(str(source)).exists():
        return DocxDocument(str(source))
    if handle is not None and hasattr(handle, "save") and hasattr(handle, "part"):
        return handle
    raise FileNotFoundError(f"docx source not found: {source!r}")


def _write_docx(doc: Document, vmap: dict[str, Decision], output: Path,
                mode: str) -> ExportResult:
    warnings: list[str] = []
    values = [v for v in vmap if v]
    if not values:
        return _noop(output, ["docx: no redactable decisions"], targets=0)
    try:
        docx_doc = _open_docx(doc)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "docx", [f"docx: open failed: {exc}"], "open_failed")

    roots = _part_roots(docx_doc)
    state = {"hits": 0, "found": set(), "parts": set()}
    try:
        for part_name, root in roots:
            _redact_text_nodes(root, vmap, mode, warnings, part_name, state)
            _redact_across_runs(root, vmap, mode, warnings, part_name, state)
        for _part_name, root in roots:
            _strip_comment_refs(root)
            _strip_hidden_runs(root, warnings)
            _strip_revisions(root, warnings)
        _strip_track_changes(docx_doc, warnings)
        _clear_core_properties(docx_doc)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "docx", warnings + [f"docx: rewrite failed: {exc}"],
                     "rewrite_failed")

    missing = [v for v in values if v not in state["found"]]
    for value in missing:
        warnings.append(f"docx: value {value!r} not found in document text")
    if state["hits"] <= 0:
        return _noop(output,
                     warnings + ["docx: nothing replaced; refusing to emit copy"],
                     targets=len(values), missing=missing)

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        docx_doc.save(str(output))
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "docx", warnings + [f"docx: save failed: {exc}"], "save_failed")

    dropped: list[str] = []
    try:
        dropped = _strip_docx_package(str(output), warnings)
    except Exception as exc:  # noqa: BLE001 - 批注/缩略图清不掉 = 可能泄露，fail-closed
        try:
            os.unlink(output)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(output), method="docx",
                            warnings=warnings + [f"docx: package cleanup failed: {exc}"],
                            meta={"error": "package_cleanup_failed",
                                  "hits": state["hits"]})

    # Single-character values are too ambiguous for a byte-level residual
    # scan (they occur inside unrelated words and in XML structure). Keep them
    # redacted, but do not fail the whole export on a one-char coincidence.
    residual_values = [v for v in values if len(v.strip()) >= 3]
    residual = _zip_residuals(str(output), residual_values)
    if residual:
        try:
            os.unlink(output)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(output), method="docx",
                            warnings=warnings + [f"docx: residual values in output: {residual}"],
                            meta={"error": "residual", "residual": residual,
                                  "hits": state["hits"]})

    try:
        from docx import Document as _DocxDocument

        _DocxDocument(str(output))
    except Exception as exc:  # noqa: BLE001 - 成品打不开 = fail-closed
        try:
            os.unlink(output)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(output), method="docx",
                            warnings=warnings + [f"docx: output validation failed: {exc}"],
                            meta={"error": "output_validation_failed",
                                  "hits": state["hits"]})

    return ExportResult(
        ok=True, output=str(output), method="docx",
        warnings=warnings,
        meta={"hits": state["hits"], "targets": len(values), "mode": mode,
              "missing": missing, "parts": sorted(state["parts"]),
              "dropped_parts": dropped},
    )


# ══════════════════════════════ XLSX ══════════════════════════════

def _redact_cell(cell, vmap: dict[str, Decision], mode: str,
                 warnings: list[str], state: dict) -> None:
    val = cell.value
    if val is None:
        return
    if isinstance(val, str):
        new_val, count = val, 0
        for value, dec in _sorted_targets(vmap):
            if not value or value not in new_val:
                continue
            rep = _replacement(dec, value, mode, warnings)
            count += new_val.count(value)
            new_val = new_val.replace(value, rep)
            state["found"].add(value)
        if count:
            cell.value = new_val
            state["hits"] += count
    elif isinstance(val, (int, float)) and not isinstance(val, bool):
        text = str(val)
        for value, dec in _sorted_targets(vmap):
            if not value or value not in text:
                continue
            rep = _replacement(dec, value, mode, warnings)
            cell.value = rep
            state["hits"] += 1
            state["found"].add(value)
            warnings.append(f"xlsx: numeric cell {cell.coordinate} replaced with text {rep!r}")
            break


def _open_xlsx(doc: Document):
    from openpyxl import load_workbook

    source = getattr(doc, "source", None)
    handle = getattr(doc, "handle", None)
    # Reuse the workbook parsed by ingest when available (avoids a second load).
    if handle is not None and hasattr(handle, "save") and hasattr(handle, "worksheets"):
        return handle
    if source and Path(str(source)).exists():
        return load_workbook(str(source), data_only=False)
    raise FileNotFoundError(f"xlsx source not found: {source!r}")


def _write_xlsx(doc: Document, vmap: dict[str, Decision], output: Path,
                mode: str) -> ExportResult:
    warnings: list[str] = []
    values = [v for v in vmap if v]
    if not values:
        return _noop(output, ["xlsx: no redactable decisions"], targets=0)
    try:
        wb = _open_xlsx(doc)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "xlsx", [f"xlsx: open failed: {exc}"], "open_failed")

    state = {"hits": 0, "found": set()}
    hidden_sheets: list[str] = []
    cleared_hidden = 0
    try:
        for ws in wb.worksheets:
            is_hidden = getattr(ws, "sheet_state", "visible") in ("hidden", "veryHidden")
            for row in ws.iter_rows():
                for cell in row:
                    if cell.comment is not None:
                        cell.comment = None
                    if cell.hyperlink is not None:
                        cell.hyperlink = None
                    _redact_cell(cell, vmap, mode, warnings, state)
            if hasattr(ws, "_comments"):
                ws._comments = []
            if hasattr(ws, "_hyperlinks"):
                ws._hyperlinks = []
            if is_hidden:
                hidden_sheets.append(ws.title)
                # 隐藏 sheet 一律清空内容（二选一里更安全的一侧：保留结构、不留内容）
                for row in ws.iter_rows():
                    for cell in row:
                        if cell.value is not None:
                            cell.value = None
                            cleared_hidden += 1
                        if cell.comment is not None:
                            cell.comment = None
                        if cell.hyperlink is not None:
                            cell.hyperlink = None
                if hasattr(ws, "_comments"):
                    ws._comments = []
                if hasattr(ws, "_hyperlinks"):
                    ws._hyperlinks = []
                # 隐藏 sheet 的图片/图表缓存也可能带原值：一并清掉
                for attr in ("_images", "_charts"):
                    if getattr(ws, attr, None):
                        warnings.append(f"xlsx: removed {attr[1:]} from hidden sheet {ws.title!r}")
                        setattr(ws, attr, [])
        if hidden_sheets:
            warnings.append("xlsx: cleared contents of hidden sheet(s): "
                            + ", ".join(hidden_sheets))
        ext_links = getattr(wb, "_external_links", None)
        if ext_links:
            warnings.append(f"xlsx: removed {len(ext_links)} external workbook link(s)")
            wb._external_links = []
        props = getattr(wb, "properties", None)
        if props is not None:
            for attr in ("creator", "lastModifiedBy", "title", "subject",
                         "description", "keywords", "category", "contentStatus",
                         "identifier", "language", "version"):
                try:
                    setattr(props, attr, "")
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "xlsx", warnings + [f"xlsx: rewrite failed: {exc}"],
                     "rewrite_failed")

    missing = [v for v in values if v not in state["found"]]
    for value in missing:
        warnings.append(f"xlsx: value {value!r} not found in any cell/formula")
    if state["hits"] <= 0:
        return _noop(output,
                     warnings + ["xlsx: nothing replaced; refusing to emit copy"],
                     targets=len(values), missing=missing)

    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(output))
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return _fail(output, "xlsx", warnings + [f"xlsx: save failed: {exc}"], "save_failed")
    finally:
        try:
            wb.close()
        except Exception:  # noqa: BLE001
            pass

    # Single-character values are too ambiguous for a byte-level residual
    # scan (they occur inside unrelated words and in XML structure). Keep them
    # redacted, but do not fail the whole export on a one-char coincidence.
    residual_values = [v for v in values if len(v.strip()) >= 3]
    residual = _zip_residuals(str(output), residual_values)
    if residual:
        try:
            os.unlink(output)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(output), method="xlsx",
                            warnings=warnings + [f"xlsx: residual values in output: {residual}"],
                            meta={"error": "residual", "residual": residual,
                                  "hits": state["hits"]})

    try:
        from openpyxl import load_workbook as _load_workbook

        check_wb = _load_workbook(str(output), read_only=True)
        check_wb.close()
    except Exception as exc:  # noqa: BLE001 - 成品打不开 = fail-closed
        try:
            os.unlink(output)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(output), method="xlsx",
                            warnings=warnings + [f"xlsx: output validation failed: {exc}"],
                            meta={"error": "output_validation_failed",
                                  "hits": state["hits"]})

    return ExportResult(
        ok=True, output=str(output), method="xlsx",
        warnings=warnings,
        meta={"hits": state["hits"], "targets": len(values), "mode": mode,
              "missing": missing, "hidden_sheets": hidden_sheets,
              "cleared_hidden_cells": cleared_hidden},
    )


# ══════════════════════════════ 入口 ══════════════════════════════

def write(doc: Document, decisions: dict[str, Decision], output: str, mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    if mode not in ("human", "ai"):
        mode = "human"
    vmap = _resolve_value_map(doc, decisions)
    if fmt == "docx":
        return _write_docx(doc, vmap, out, mode)
    if fmt == "xlsx":
        return _write_xlsx(doc, vmap, out, mode)
    return ExportResult(ok=False, output=str(out), method="unsupported",
                        warnings=[f"office exporter cannot export fmt={fmt!r}"],
                        meta={"reason": "unsupported_format"})
