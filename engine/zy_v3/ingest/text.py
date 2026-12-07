"""TXT / CSV / MD 解析（标准库）：编码探测 + 一行一 Block。

契约（docs/CONTRACT.md §2）：

* 自动识别 **UTF-8-SIG / UTF-16 / GB18030**（另尽量支持 UTF-32 / 无 BOM 的 UTF-16）；
* 一行一个 ``Block``，``meta = {"line": n, "encoding": ...}``（n 为 1 基行号）；
* ``Document.meta`` 记录 ``encoding``（供 redact 按原编码写回）、``bom``、``newline``、
  ``trailing_newline``，保证导出时可重建原换行/编码；
* 纯空行不产出零长度 Block（``meta["line"]`` 仍是原文件的 1 基行号，允许跳号）。

设计取舍：编码无法判定时抛 :class:`CorruptDocument`（宁可拒绝，不做 latin-1 猜测，
避免“解码成乱码 -> 检测漏掉 PII -> 静默放行”）。
"""
from __future__ import annotations

import codecs
import os
import re

from zy_v3.contracts import Block, Document, Page
from zy_v3.errors import CorruptDocument

__all__ = ["parse"]

#: BOM -> Python 编解码器名。UTF-32 的 LE BOM 以 UTF-16 LE BOM 开头，必须先匹配。
_BOM_TABLE: tuple[tuple[bytes, str], ...] = (
    (codecs.BOM_UTF32_LE, "utf-32"),
    (codecs.BOM_UTF32_BE, "utf-32"),
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF16_LE, "utf-16"),
    (codecs.BOM_UTF16_BE, "utf-16"),
)

_LINE_BREAK_RE = re.compile(r"\r\n|\r|\n")


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str) -> Document:
    """解析纯文本（TXT/CSV/MD），返回 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    try:
        with open(source, "rb") as handle:
            data = handle.read()
    except OSError as exc:
        raise CorruptDocument(
            "text file could not be read",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc

    text, encoding, has_bom = _decode_text(data, source)
    lines, trailing_newline = _split_lines(text)
    newline = _detect_newline(text)

    blocks: list[Block] = []
    for line_index, line in enumerate(lines, start=1):
        if line == "":
            # 纯空行没有可检测内容；不产出零长度 Block（行号仍保持原文件行号）。
            continue
        blocks.append(
            Block(
                id=f"text:l{line_index}",
                text=line,
                page=0,
                kind="text",
                rect=None,
                meta={"line": line_index, "encoding": encoding},
            )
        )

    page = Page(
        index=0,
        width=0.0,
        height=0.0,
        blocks=blocks,
        has_text=any(block.text.strip() for block in blocks),
        image_area_ratio=0.0,
    )
    meta = {
        "parser": "stdlib",
        "encoding": encoding,
        "bom": has_bom,
        "newline": newline,
        "trailing_newline": trailing_newline,
        "line_count": len(lines),
        "block_count": len(blocks),
        "warnings": [],
        "handle": None,
        "handle_note": "text ingest keeps no file handle; reopen the source to write back",
        "ocr_used": False,
    }
    return Document(source=source, fmt="text", pages=[page], meta=meta, handle=None)


# ────────────────────────────── 编码探测 ──────────────────────────────

def _decode_text(data: bytes, source: str) -> tuple[str, str, bool]:
    """返回 ``(text, encoding, has_bom)``。

    探测顺序：BOM -> 无 BOM 的 UTF-16（启发式）-> UTF-8 -> GB18030。
    这里的 ``encoding`` 用“可直接 ``str.encode()`` 还原字节”的编解码器名：
    ``utf-8`` / ``utf-8-sig`` / ``utf-16`` / ``utf-32`` / ``gb18030`` /
    ``utf-16-le`` / ``utf-16-be``（后两者仅无 BOM 时）。
    """
    for bom, encoding in _BOM_TABLE:
        if not data.startswith(bom):
            continue
        try:
            return data.decode(encoding), encoding, True
        except UnicodeDecodeError as exc:
            raise CorruptDocument(
                "text file has a BOM but cannot be decoded",
                detail={"path": source, "encoding": encoding, "reason": str(exc)},
            ) from exc

    if data == b"":
        return "", "utf-8", False

    # 无 BOM 的 UTF-16 必须先于 UTF-8 判断：UTF-16LE 的 "N\x00a\x00..." 是合法 UTF-8
    # （ASCII + NUL），否则会被 utf-8 分支“成功”解成带 NUL 的乱码。
    guessed = _guess_utf16_without_bom(data)
    if guessed is not None:
        try:
            decoded = data.decode(guessed)
        except UnicodeDecodeError:
            decoded = None
        if decoded is not None and _looks_like_text(decoded):
            return decoded, guessed, False

    try:
        return data.decode("utf-8"), "utf-8", False
    except UnicodeDecodeError:
        pass

    try:
        return data.decode("gb18030"), "gb18030", False
    except UnicodeDecodeError:
        pass

    raise CorruptDocument(
        "text encoding could not be detected "
        "(tried utf-8-sig/utf-16/utf-32/utf-8/gb18030)",
        detail={"path": source, "size": len(data)},
    )


def _looks_like_text(text: str) -> bool:
    """粗判一个候选解码结果是否像文本（无 NUL、控制字符占比极低）。"""
    if text == "":
        return False
    controls = sum(1 for char in text if ord(char) < 32 and char not in "\t\n\r\f")
    return "\x00" not in text and controls / len(text) < 0.02


def _guess_utf16_without_bom(data: bytes) -> str | None:
    """无 BOM 的 UTF-16 启发式：ASCII 文本的 NUL 字节落在固定奇偶位置。"""
    if len(data) < 8 or len(data) % 2 != 0:
        return None
    sample = data[:8192]
    if len(sample) % 2 != 0:
        sample = sample[:-1]
    unit_count = len(sample) // 2
    if unit_count < 4:
        return None
    even_nuls = sum(1 for byte in sample[0::2] if byte == 0)
    odd_nuls = sum(1 for byte in sample[1::2] if byte == 0)
    if odd_nuls / unit_count > 0.30 and even_nuls / unit_count < 0.10:
        return "utf-16-le"
    if even_nuls / unit_count > 0.30 and odd_nuls / unit_count < 0.10:
        return "utf-16-be"
    return None


# ────────────────────────────── 行 / 换行 ──────────────────────────────

def _split_lines(text: str) -> tuple[list[str], bool]:
    """按 ``\\r\\n`` / ``\\r`` / ``\\n`` 切行；末尾换行不产生额外“行”。"""
    if text == "":
        return [], False
    trailing_newline = text.endswith(("\r", "\n"))
    lines = _LINE_BREAK_RE.split(text)
    if trailing_newline and lines and lines[-1] == "":
        lines = lines[:-1]
    return lines, trailing_newline


def _detect_newline(text: str) -> str:
    if "\r\n" in text:
        return "\r\n"
    if "\r" in text:
        return "\r"
    return "\n"
