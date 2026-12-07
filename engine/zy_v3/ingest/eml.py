"""EML 邮件输入（标准库 ``email``）：头 / 正文 / 文本附件 → Block。

契约（``docs/CONTRACT.md`` §1/§2 的 v3.2 扩展）：

* ``Document.fmt = "eml"``（MSG 转换来的文档 ``fmt = "msg"``，结构完全一致）；
* 单页 ``Page(index=0)``：``width=height=0``、``image_area_ratio=0``；
* 头 Block：``id = "h:<key>"``（同一头出现多次时 ``h:<key>:<i>``），``kind="header"``；
  覆盖 ``From/To/Cc/Bcc/Subject/Date/Message-ID/Received``（Received 允许重复）；
* 正文 Block：``id = "b<part>:l<line>"``，一行一个 Block；``text/plain`` 原样，
  ``text/html`` 先 :func:`html_to_text` 去标签；
* 文本附件（``.txt/.csv/.tsv/.log/.md`` 或 ``text/plain``/``text/csv`` 且带附件标记）：
  ``id = "a<part>:l<line>"``，``meta["filename"]`` 记文件名；附件内容只用于**检测**，
  导出时一律剥离（安全不变量：附件不放行）；
* ``meta`` 记录 ``headers``、``attachments``、``encoding``（首个体文本部分的 charset）、
  ``encodings``、``part_count`` 等，供 redact/verify 使用。

设计取舍：
- 只解析 RFC822；扩展名是 ``.eml`` 但内容是 OLE2 MSG 时抛 ``CorruptDocument`` 并提示扩展名；
- 没有任何 header 字段（或空文件）视为损坏；header ``defects`` 不阻断（真实邮件常见），
  但正文/头都拿不到任何文本时仍是合法 Document（has_text=False，由 coverage 拒绝）；
- 不做任何网络访问，附件内容不落盘、不执行。
"""
from __future__ import annotations

import os
import re
from email import policy
from email.message import Message
from email.parser import BytesParser
from html.parser import HTMLParser

from ..contracts import Block, Document, Page
from ..errors import CorruptDocument

__all__ = ["parse", "parse_bytes", "html_to_text", "HEADER_SPECS"]

#: (meta key, 规范头名)；顺序即 Block 生成顺序。
HEADER_SPECS: tuple[tuple[str, str], ...] = (
    ("from", "From"),
    ("to", "To"),
    ("cc", "Cc"),
    ("bcc", "Bcc"),
    ("subject", "Subject"),
    ("date", "Date"),
    ("message-id", "Message-ID"),
    ("received", "Received"),
)

_TEXT_ATTACHMENT_SUFFIXES = (".txt", ".csv", ".tsv", ".log", ".md")
_TEXT_ATTACHMENT_TYPES = frozenset({"text/plain", "text/csv", "text/tab-separated-values"})
_BODY_TYPES = frozenset({"text/plain", "text/html"})
_OLE2_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str) -> Document:
    """解析 ``.eml`` 文件，返回 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    try:
        with open(source, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise CorruptDocument(
            "eml file could not be read",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
    return parse_bytes(raw, source=source, fmt="eml")


def parse_bytes(raw: bytes, *, source: str = "", fmt: str = "eml") -> Document:
    """从 RFC822 字节解析（MSG 转换后复用同一实现），返回 ``Document``。"""
    if not raw or not raw.strip():
        raise CorruptDocument("eml file is empty", detail={"path": source, "size": 0})
    if raw.lstrip()[:8] == _OLE2_MAGIC or raw[:8] == _OLE2_MAGIC:
        raise CorruptDocument(
            "file is an OLE2 compound document (MSG), not RFC822 EML",
            detail={"path": source, "hint": "use the .msg extension (extract-msg)"},
        )
    try:
        msg = BytesParser(policy=policy.default).parsebytes(raw)
    except Exception as exc:  # noqa: BLE001 - 解析失败一律 CorruptDocument
        raise CorruptDocument(
            "eml could not be parsed",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc

    raw_headers = [str(name) for name, _value in msg.items()]
    if not raw_headers:
        raise CorruptDocument(
            "eml has no RFC822 header fields",
            detail={"path": source, "size": len(raw)},
        )

    blocks: list[Block] = []
    header_meta, header_values = _header_blocks(msg, blocks)
    attachments: list[dict] = []
    body_parts: list[tuple[int, str, str, str]] = []   # (part_index, content_type, text, encoding)
    text_attachment_parts: list[tuple[int, dict, str]] = []
    encodings: set[str] = set()
    part_index = 0

    for part in msg.walk():
        if part.is_multipart():
            continue
        index = part_index
        part_index += 1
        filename = _filename(part)
        disposition = (part.get_content_disposition() or "").lower()
        content_type = (part.get_content_type() or "").lower()
        main_type = (part.get_content_maintype() or "").lower()
        is_attachment = bool(filename) or disposition == "attachment"

        if is_attachment or main_type != "text":
            record = {
                "index": index,
                "filename": filename or f"part{index}",
                "content_type": content_type,
                "size": _part_size(part),
                "text": False,
                "ingested": False,
                "blocks": 0,
            }
            if _is_text_attachment(filename, content_type):
                text, encoding = _decode_part(part)
                encodings.add(encoding)
                record.update({"text": True, "ingested": True, "encoding": encoding})
                text_attachment_parts.append((index, record, text))
            attachments.append(record)
            continue

        if content_type in _BODY_TYPES:
            text, encoding = _decode_part(part)
            encodings.add(encoding)
            if content_type == "text/html":
                text = html_to_text(text)
            body_parts.append((index, content_type, text, encoding))
        else:
            # 其他 text/*（text/calendar 等）当附件处理：不放行内容
            attachments.append({
                "index": index,
                "filename": filename or f"part{index}",
                "content_type": content_type,
                "size": _part_size(part),
                "text": False,
                "ingested": False,
                "blocks": 0,
            })

    # 正文 Block
    for index, content_type, text, encoding in body_parts:
        kind = "text"
        prefix = f"b{index}"
        _add_lines(blocks, prefix, text, kind=kind, page=0,
                   base_meta={"part": "body", "content_type": content_type,
                              "encoding": encoding, "html": content_type == "text/html"})

    # 文本附件 Block（只用于检测；导出时剥离）
    for index, record, text in text_attachment_parts:
        before = len(blocks)
        _add_lines(blocks, f"a{index}", text, kind="text", page=0,
                   base_meta={"part": "attachment", "filename": record["filename"],
                              "content_type": record["content_type"],
                              "attachment": index, "encoding": record["encoding"]})
        record["blocks"] = len(blocks) - before

    page = Page(
        index=0,
        width=0.0,
        height=0.0,
        blocks=blocks,
        has_text=any(block.text.strip() for block in blocks),
        image_area_ratio=0.0,
    )
    main_encoding = body_parts[0][3] if body_parts else (sorted(encodings)[0] if encodings else "utf-8")
    meta = {
        "parser": "stdlib email",
        "format": fmt,
        "headers": header_meta,
        "header_values": header_values,
        "attachments": attachments,
        "attachment_count": len(attachments),
        "text_attachment_count": len(text_attachment_parts),
        "encoding": main_encoding,
        "encodings": sorted(encodings),
        "part_count": part_index,
        "subject": header_meta.get("subject", ""),
        "block_count": len(blocks),
        "review_required": False,
        "ocr_used": False,
        "handle": None,
    }
    return Document(source=source, fmt=fmt, pages=[page], meta=meta, handle=None)


# ────────────────────────────── 头 ──────────────────────────────

def _header_blocks(msg: Message, blocks: list[Block]) -> tuple[dict, dict]:
    """生成头 Block；返回 ``(headers, header_values)`` 两个 meta 视图。"""
    headers: dict[str, str | list[str]] = {}
    header_values: dict[str, list[str]] = {}
    for key, display in HEADER_SPECS:
        values: list[str] = []
        try:
            raw_values = msg.get_all(display) or []
        except Exception:  # noqa: BLE001 - 坏头不阻断整体解析
            raw_values = []
        for raw_value in raw_values:
            cleaned = _clean_header_value(raw_value)
            if cleaned:
                values.append(cleaned)
        header_values[key] = values
        if not values:
            continue
        headers[key] = values[0] if len(values) == 1 else list(values)
        many = len(values) > 1
        for item_index, value in enumerate(values):
            block_id = f"h:{key}:{item_index}" if many else f"h:{key}"
            blocks.append(Block(
                id=block_id,
                text=value,
                page=0,
                kind="header",
                rect=None,
                meta={"header": display, "header_key": key, "index": item_index},
            ))
    return headers, header_values


def _clean_header_value(value) -> str:
    """解码后的头值压成单行：去 CR/LF/控制字符，折叠空白。"""
    text = str(value or "")
    text = "".join(ch if (ch >= " " or ch == "\t") else " " for ch in text)
    return " ".join(text.split())


# ────────────────────────────── 正文 / 附件 ──────────────────────────────

def _add_lines(blocks: list[Block], prefix: str, text: str, *, kind: str,
               page: int, base_meta: dict) -> None:
    """一行一个 Block（空行跳过，行号保持原文件 1 基）。"""
    for line_index, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        blocks.append(Block(
            id=f"{prefix}:l{line_index}",
            text=line,
            page=page,
            kind=kind,
            rect=None,
            meta={**base_meta, "line": line_index},
        ))


def _filename(part: Message) -> str | None:
    for getter in (
        lambda: part.get_filename(),
        lambda: part.get_param("name", header="content-type"),
    ):
        try:
            value = getter()
        except Exception:  # noqa: BLE001
            value = None
        if value:
            return str(value)
    return None


def _is_text_attachment(filename: str | None, content_type: str) -> bool:
    if content_type in _TEXT_ATTACHMENT_TYPES:
        return True
    if filename:
        lowered = filename.lower()
        return lowered.endswith(_TEXT_ATTACHMENT_SUFFIXES)
    return False


def _part_size(part: Message) -> int:
    try:
        payload = part.get_payload(decode=True)
    except Exception:  # noqa: BLE001
        return 0
    return len(payload) if isinstance(payload, bytes) else 0


def _decode_part(part: Message) -> tuple[str, str]:
    """返回 ``(text, encoding)``；坏 charset 逐个回退，绝不让解码失败吞掉内容。"""
    charset = (part.get_content_charset() or "").strip().lower()
    try:
        content = part.get_content()
    except Exception:  # noqa: BLE001 - 未知 charset 等
        content = None
    if isinstance(content, str):
        return content, charset or "utf-8"
    if isinstance(content, bytes):
        data = content
    else:
        try:
            payload = part.get_payload(decode=True)
        except Exception:  # noqa: BLE001
            payload = None
        data = payload if isinstance(payload, bytes) else b""
    candidates: list[str] = []
    if charset:
        candidates.append(charset)
    candidates.extend(["utf-8", "gb18030", "latin-1"])
    for encoding in candidates:
        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "replace"), "utf-8"


# ────────────────────────────── HTML → 文本 ──────────────────────────────

_HTML_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
    "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section",
    "table", "tbody", "td", "tfoot", "th", "thead", "tr", "ul",
})
_HTML_SKIP_TAGS = frozenset({"script", "style", "head", "title", "noscript"})
_TAG_RE = re.compile(r"<[^>]*>")


class _HtmlToText(HTMLParser):
    """极简 HTML → 文本：块级标签换行、跳过 script/style；不做版面推断。"""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag, attrs):  # noqa: D102 - HTMLParser 接口
        tag = tag.lower()
        if tag in _HTML_SKIP_TAGS:
            self._skip_depth += 1
        elif tag in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_startendtag(self, tag, attrs):  # noqa: D102
        if tag.lower() in _HTML_BLOCK_TAGS and tag.lower() not in _HTML_SKIP_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag):  # noqa: D102
        tag = tag.lower()
        if tag in _HTML_SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
        elif tag in _HTML_BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data):  # noqa: D102
        if not self._skip_depth:
            self.parts.append(data)


def html_to_text(value: str) -> str:
    """HTML 去标签 → 纯文本（每行折叠空白、空行丢弃）；失败时退回正则去标签。"""
    if not value:
        return ""
    text = ""
    try:
        parser = _HtmlToText()
        parser.feed(value)
        parser.close()
        text = "".join(parser.parts)
    except Exception:  # noqa: BLE001 - 损坏 HTML：退回正则
        text = _TAG_RE.sub(" ", value)
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)
