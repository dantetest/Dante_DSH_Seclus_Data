"""MSG（Outlook OLE2 邮件）输入：优先 ``extract-msg``（MIT，可选依赖）。

策略（安全优先）：

* 依赖：``extract-msg`` 只读、MIT；不在基础依赖里。未安装时抛
  :class:`zy_v3.errors.UnsupportedFormat`（``code = "unsupported_format"``，契约保持），
  绝不把 .msg 当普通文件放行。
* 解析：用 ``extract_msg.Message(path).asEmailMessage()`` 转成标准 ``EmailMessage``，
  再交给 :func:`zy_v3.ingest.eml.parse_bytes` 复用 **完全相同的 Block 结构**
  （头 ``h:from`` …、正文 ``b<part>:l<line>``、文本附件 ``a<part>:l<line>``）。
  因此 ``Document.fmt = "msg"``，但页面/Block 布局与 EML 一致。
* 转换失败（损坏 / 加密 / 附件无法转换）→ :class:`CorruptDocument`（fail-closed）。
* ``meta["format_converted"] = True`` 提示下游：该文档来自 MSG，导出产物是 RFC822
  EML（extract-msg 只读，不写回 .msg），redact 必须记录格式转换 warning。
"""
from __future__ import annotations

import os

from ..contracts import Document
from ..errors import CorruptDocument, UnsupportedFormat

__all__ = ["parse", "load_email_bytes", "available"]

_MISSING_HINT = (
    "MSG support requires the optional 'extract-msg' package (MIT); "
    "install with: pip install extract-msg"
)


# ────────────────────────────── 依赖探测 ──────────────────────────────

def available() -> bool:
    """``extract-msg`` 是否可导入（不抛异常）。"""
    try:
        import extract_msg  # noqa: F401
    except Exception:  # noqa: BLE001 - 任何导入失败都按“不可用”处理
        return False
    return True


def _extract_msg_module():
    try:
        import extract_msg
    except ImportError as exc:
        raise UnsupportedFormat(
            _MISSING_HINT,
            detail={"format": "msg", "missing_dependency": "extract-msg"},
        ) from exc
    return extract_msg


# ────────────────────────────── 对外入口 ──────────────────────────────

def parse(path: str) -> Document:
    """解析 ``.msg``，返回 ``fmt="msg"`` 的 :class:`zy_v3.contracts.Document`。"""
    source = os.fspath(path)
    extract_msg = _extract_msg_module()  # 无库先抛 UnsupportedFormat（优先级最高）
    if not os.path.isfile(source):
        raise CorruptDocument(
            "msg file not found",
            detail={"path": source},
        )
    raw = load_email_bytes(source)
    from .eml import parse_bytes

    document = parse_bytes(raw, source=source, fmt="msg")
    document.meta.update({
        "parser": "extract-msg+stdlib email",
        "format": "msg",
        "converted_from": "msg",
        "source_format": "msg",
        "format_converted": True,
        "conversion_note": "MSG converted to RFC822 for parsing; export writes .eml",
        "msg_parser": "extract-msg",
        "msg_parser_version": str(getattr(extract_msg, "__version__", "") or ""),
    })
    return document


def load_email_bytes(path: str) -> bytes:
    """把 ``.msg`` 转成 RFC822 字节（redact/eml 复用：导出 EML 前需要原文）。"""
    source = os.fspath(path)
    _extract_msg_module()  # 无库 → UnsupportedFormat
    msg = _open_msg(source)
    try:
        try:
            email_message = msg.asEmailMessage()
        except Exception as exc:  # noqa: BLE001 - ConversionError 等
            raise CorruptDocument(
                "msg could not be converted to RFC822",
                detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
            ) from exc
    finally:
        try:
            msg.close()
        except Exception:  # noqa: BLE001 - 关闭失败不影响结果
            pass
    try:
        raw = email_message.as_bytes()
    except Exception as exc:  # noqa: BLE001
        raise CorruptDocument(
            "converted msg could not be serialized as RFC822",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
    if not raw or not raw.strip():
        raise CorruptDocument(
            "msg conversion produced empty RFC822 content",
            detail={"path": source},
        )
    return raw


def _open_msg(source: str):
    extract_msg = _extract_msg_module()
    try:
        return extract_msg.Message(source)
    except Exception as exc:  # noqa: BLE001 - extract-msg 的异常类型不稳定
        raise CorruptDocument(
            "msg file could not be opened",
            detail={"path": source, "reason": f"{type(exc).__name__}: {exc}"},
        ) from exc
