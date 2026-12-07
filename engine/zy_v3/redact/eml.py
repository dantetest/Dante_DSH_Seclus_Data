"""EML / MSG 导出：重写邮件头与正文，附件**一律剥离**。

统一接口 ``write(doc, decisions, output, mode) -> ExportResult``（契约 §4）。

决策输入约定（与其它 redactor 一致）：
- 优先 ``doc.meta["value_map"]``（``{原值: Decision}``，pipeline 已整理好）；
- 否则把第二个参数 ``decisions`` 当作 ``{原值: Decision}``；
- ``strategy == "keep"`` 不处理；human 一律**等长** ``█``，ai 用 ``Decision.replacement``
  （缺失时退回 ``█`` 并 warning）。

安全策略：
- **所有附件/非正文 MIME part 一律剥离**，绝不原样保留（数量记入 warnings 与 meta）；
- 重建 ``EmailMessage``：头逐条按解码后的值替换后重新编码（不复制原始字节/原始 MIME part），
  正文只保留 text/plain 与 text/html（各自替换原值）；
- 输出后**重新解析成品自检**：头/正文不得残留任何目标原值、附件数必须为 0；
  失败则删除成品并 ``ok=False``（fail-closed，不交付可能泄露的文件）；
- 一条都没替换成功 → ``ok=False``、不写文件、绝不复制源文件。

MSG 说明：``extract-msg`` 只读，没有 .msg 写回；因此 ``fmt="msg"`` 的文档经
:func:`zy_v3.ingest.msg.load_email_bytes` 转成 RFC822 后输出 **.eml**，
并在 warnings 中明确说明格式转换（meta ``output_format="eml"``）。
"""
from __future__ import annotations

import os
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path

from ..contracts import Decision, Document, ExportResult
from ..errors import V3Error

MASK = "█"
_SUPPORTED = {"eml", "msg"}
#: 重建邮件时丢弃的 MIME 结构头（内容/CTE 等由新 body 重新生成）。
_STRIP_HEADERS = frozenset({"mime-version", "lines", "content-length"})
_BODY_TYPES = frozenset({"text/plain", "text/html"})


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


def _replace_text(text: str, vmap: dict[str, Decision], mode: str,
                  warnings: list[str], *, ascii_only: bool = False
                  ) -> tuple[str, int, set[str]]:
    """替换一段文本中的所有目标值；返回 ``(new_text, hits, found_values)``.

    ``ascii_only`` 用于邮件头：非 ASCII 替换字符（human 的 █）会破坏
    EmailMessage 序列化，头部改用等长 'X'（正文仍用 █）。
    """
    hits = 0
    found: set[str] = set()
    for value, dec in sorted(vmap.items(), key=lambda kv: len(kv[0]), reverse=True):
        if not value or value not in text:
            continue
        replacement = _replacement(dec, value, mode, warnings)
        if ascii_only:
            try:
                replacement.encode("ascii")
            except UnicodeEncodeError:
                replacement = "X" * max(1, len(value))
        count = text.count(value)
        if count <= 0:  # pragma: no cover - 上面 in 判断已保证
            continue
        text = text.replace(value, replacement)
        hits += count
        found.add(value)
    return text, hits, found


# ────────────────────────────── MIME 遍历 ──────────────────────────────

def _leaf_parts(msg):
    for part in msg.walk():
        if part.is_multipart():
            continue
        yield part


def _filename(part) -> str | None:
    try:
        value = part.get_filename()
    except Exception:  # noqa: BLE001
        value = None
    return str(value) if value else None


def _is_attachment_part(part) -> bool:
    """附件判定：有文件名 / Content-Disposition=attachment / 非 text/* → 剥离。"""
    if _filename(part):
        return True
    try:
        disposition = (part.get_content_disposition() or "").lower()
    except Exception:  # noqa: BLE001
        disposition = ""
    if disposition == "attachment":
        return True
    try:
        main_type = (part.get_content_maintype() or "").lower()
    except Exception:  # noqa: BLE001
        main_type = ""
    return main_type != "text"


def _part_text(part) -> tuple[str, str]:
    """取 MIME part 的文本与 charset；坏 charset 逐个回退。"""
    try:
        charset = (part.get_content_charset() or "").strip().lower() or "utf-8"
    except Exception:  # noqa: BLE001
        charset = "utf-8"
    try:
        content = part.get_content()
    except Exception:  # noqa: BLE001
        content = None
    if isinstance(content, str):
        return content, charset
    if isinstance(content, bytes):
        data = content
    else:
        try:
            payload = part.get_payload(decode=True)
        except Exception:  # noqa: BLE001
            payload = None
        data = payload if isinstance(payload, bytes) else b""
    for encoding in (charset, "utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace"), "utf-8"


def _safe_charset(text: str, preferred: str) -> str:
    """替换后的文本得能用该 charset 编码（█ 常超出 ascii）；不行就退回 utf-8。"""
    candidate = (preferred or "").strip().lower()
    if candidate in ("", "unknown-8bit", "x-unknown"):
        candidate = "utf-8"
    for encoding in (candidate, "utf-8"):
        if not encoding:
            continue
        try:
            text.encode(encoding)
            return encoding
        except (UnicodeEncodeError, LookupError):
            continue
    return "utf-8"


def _set_bodies(out_msg: EmailMessage, plain: tuple[str, str] | None,
                html: tuple[str, str] | None, warnings: list[str]) -> None:
    """用替换后的正文重建消息体（plain/html 都在时用 multipart/alternative）。"""
    if plain is None and html is None:
        return
    if plain is not None and html is not None:
        out_msg.set_content(plain[0], subtype="plain",
                            charset=_safe_charset(plain[0], plain[1]))
        try:
            out_msg.add_alternative(html[0], subtype="html",
                                    charset=_safe_charset(html[0], html[1]))
        except Exception:  # noqa: BLE001 - alternative 失败退回纯文本，绝不保留原值
            warnings.append("eml: html alternative could not be rebuilt; plain text only")
    elif plain is not None:
        out_msg.set_content(plain[0], subtype="plain",
                            charset=_safe_charset(plain[0], plain[1]))
    else:
        assert html is not None
        out_msg.set_content(html[0], subtype="html",
                            charset=_safe_charset(html[0], html[1]))


# ────────────────────────────── 成品自检 ──────────────────────────────

def _norm(value: str) -> str:
    return "".join(str(value or "").split())


def _all_decoded_text(msg) -> str:
    chunks: list[str] = []
    try:
        for _name, value in msg.items():
            chunks.append(str(value))
    except Exception:  # noqa: BLE001
        pass
    for part in _leaf_parts(msg):
        ctype = ""
        try:
            ctype = (part.get_content_type() or "").lower()
        except Exception:  # noqa: BLE001
            pass
        if ctype.startswith("text/"):
            try:
                text, _encoding = _part_text(part)
            except Exception:  # noqa: BLE001
                continue
            chunks.append(text)
    return "\n".join(chunks)


def _find_residual(msg, values: list[str]) -> list[str]:
    text = _all_decoded_text(msg)
    compact = _norm(text)
    hits: list[str] = []
    for value in values:
        needle = _norm(value)
        if needle and (needle in compact or value in text):
            hits.append(value)
    return list(dict.fromkeys(hits))


def _attachment_count(msg) -> int:
    count = 0
    for part in _leaf_parts(msg):
        if _is_attachment_part(part):
            count += 1
    return count


# ────────────────────────────── 入口 ──────────────────────────────

def write(doc: Document, decisions: dict[str, Decision], output: str,
          mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    warnings: list[str] = []
    if fmt not in _SUPPORTED:
        return ExportResult(ok=False, output=str(out), method="unsupported",
                            warnings=[f"eml exporter cannot export fmt={fmt!r}"],
                            meta={"reason": "unsupported_format"})
    if mode not in ("human", "ai"):
        mode = "human"

    vmap = _resolve_value_map(doc, decisions)
    values = [v for v in vmap if v]
    if not values:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=["eml: no redactable decisions"],
                            meta={"reason": "no_targets", "hits": 0})

    source = getattr(doc, "source", None)
    if not source or not Path(str(source)).exists():
        return ExportResult(ok=False, output=str(out), method=fmt,
                            warnings=[f"eml: source not found: {source!r}"],
                            meta={"error": "source_missing"})

    # 1) 取原始 RFC822：EML 直接读字节；MSG 用 extract-msg 转换（只读库，输出必为 EML）
    if fmt == "msg":
        try:
            from ..ingest.msg import load_email_bytes
            raw = load_email_bytes(str(source))
        except V3Error as exc:
            return ExportResult(ok=False, output=str(out), method="eml",
                                warnings=[f"msg: {exc}"],
                                meta={"error": exc.code, "detail": exc.detail})
        except Exception as exc:  # noqa: BLE001 - fail-closed
            return ExportResult(ok=False, output=str(out), method="eml",
                                warnings=[f"msg: read failed: {exc}"],
                                meta={"error": "read_failed"})
        warnings.append("msg: output is RFC822 EML (extract-msg is read-only; "
                        "no .msg writer available) — format converted")
        if out.suffix.lower() != ".eml":
            warnings.append(f"msg: output suffix {out.suffix!r} is misleading; "
                            f"content is RFC822 EML")
    else:
        try:
            raw = Path(str(source)).read_bytes()
        except Exception as exc:  # noqa: BLE001 - fail-closed
            return ExportResult(ok=False, output=str(out), method="eml",
                                warnings=[f"eml: read failed: {exc}"],
                                meta={"error": "read_failed"})

    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=[f"eml: source could not be parsed: {exc}"],
                            meta={"error": "parse_failed"})
    if not msg.keys():
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=["eml: source has no RFC822 headers"],
                            meta={"error": "parse_failed"})

    # 2) 重建邮件：头逐条替换；正文只保留 plain/html；附件全部剥离
    out_msg = EmailMessage(policy=policy.default)
    header_hits = 0
    found: set[str] = set()
    for name, value in msg.items():
        lower = str(name).lower()
        if lower.startswith("content-") or lower in _STRIP_HEADERS:
            continue
        new_value, hits, found_here = _replace_text(str(value), vmap, mode, warnings, ascii_only=True)
        header_hits += hits
        found |= found_here
        try:
            out_msg[name] = new_value
        except Exception as exc:  # noqa: BLE001 - 坏头：不写入，记 warning
            warnings.append(f"eml: header {name!r} dropped (unwritable: {exc})")

    body_hits = 0
    attachments_stripped = 0
    plain_body: tuple[str, str] | None = None
    html_body: tuple[str, str] | None = None
    for part in _leaf_parts(msg):
        if _is_attachment_part(part):
            attachments_stripped += 1
            continue
        try:
            ctype = (part.get_content_type() or "").lower()
        except Exception:  # noqa: BLE001
            ctype = ""
        if ctype not in _BODY_TYPES:
            attachments_stripped += 1
            continue
        text, encoding = _part_text(part)
        new_text, hits, found_here = _replace_text(text, vmap, mode, warnings)
        body_hits += hits
        found |= found_here
        if ctype == "text/plain":
            if plain_body is None:
                plain_body = (new_text, encoding)
        else:
            if html_body is None:
                html_body = (new_text, encoding)

    if attachments_stripped:
        warnings.append(
            f"eml: stripped {attachments_stripped} attachment/non-body part(s) "
            f"(attachments are never copied to output)"
        )

    hits = header_hits + body_hits
    missing = [value for value in values if value not in found]
    for value in missing:
        warnings.append(f"eml: value {value!r} not found in headers/body; not replaced")

    if hits <= 0:
        return ExportResult(
            ok=False, output=str(out), method=fmt,
            warnings=warnings + ["eml: nothing replaced; refusing to emit copy"],
            meta={"reason": "nothing_replaced", "hits": 0, "targets": len(values),
                  "missing": missing, "attachments_stripped": attachments_stripped},
        )

    # 3) 序列化 + 写盘
    try:
        _set_bodies(out_msg, plain_body, html_body, warnings)
        raw_out = out_msg.as_bytes()
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=warnings + [f"eml: rebuild/serialize failed: {exc}"],
                            meta={"error": "serialize_failed", "hits": hits})
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(raw_out)
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=warnings + [f"eml: write failed: {exc}"],
                            meta={"error": "write_failed", "hits": hits})

    # 4) 重开成品自检：可解析 + 无原值残留 + 附件为 0（fail-closed）
    try:
        check_msg = BytesParser(policy=policy.default).parsebytes(raw_out)
    except Exception as exc:  # noqa: BLE001
        _unlink(out)
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=warnings + [f"eml: output re-parse failed: {exc}"],
                            meta={"error": "output_validation_failed", "hits": hits})
    residual = _find_residual(check_msg, values)
    if residual:
        _unlink(out)
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=warnings + [f"eml: residual values in output: {residual}"],
                            meta={"error": "residual", "residual": residual, "hits": hits})
    out_attachments = _attachment_count(check_msg)
    if out_attachments:
        _unlink(out)
        return ExportResult(ok=False, output=str(out), method="eml",
                            warnings=warnings + [f"eml: output still has {out_attachments} "
                                                 f"attachment part(s); refusing to deliver"],
                            meta={"error": "attachment_leak",
                                  "attachments": out_attachments, "hits": hits})

    return ExportResult(
        ok=True, output=str(out), method="eml",
        warnings=warnings,
        meta={"hits": hits, "header_hits": header_hits, "body_hits": body_hits,
              "targets": len(values), "missing": missing, "mode": mode,
              "format": fmt, "output_format": "eml",
              "format_converted": fmt == "msg",
              "attachments_stripped": attachments_stripped,
              "parsed_after_write": True, "residual_check": "clean"},
    )


def _unlink(path: Path) -> None:
    try:
        os.unlink(path)
    except OSError:
        pass
