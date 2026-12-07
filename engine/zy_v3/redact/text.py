"""纯文本导出（V3.0，redact-x）：TXT / CSV / MD / TSV / LOG。

统一接口 `write(doc, decisions, output, mode) -> ExportResult`。

决策输入约定（与 lead 对齐）：
- 优先 `doc.meta["value_map"]`（{原值: Decision}，pipeline 已整理好）；
- 没有则把第二个参数 `decisions` 当作 {原值: Decision}；
- `strategy == "keep"` 不处理；human 一律等长 █，ai 用 Decision.replacement。

要求：
- 按原编码写回（doc.meta["encoding"] 优先，其次 BOM/UTF-8/GB18030 兜底）；
- 保留换行（直接字节级读写，不做换行规范化，CRLF 仍是 CRLF）；
- 一条都没替换成功 / 不支持 → `ok=False`、method="no-op"，不写文件、不复制源文件；
- 导出后按同一编码读回复检，残留则删除成品并 fail-closed。
"""
from __future__ import annotations

import os
from pathlib import Path

from ..contracts import Document, Decision, ExportResult

MASK = "█"
_SUPPORTED = {"text", "txt", "csv", "md", "tsv", "log"}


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


def _detect_encoding(doc: Document, raw: bytes, warnings: list[str]) -> str:
    """优先 doc.meta["encoding"]，否则按 BOM/UTF-8/GB18030 探测；返回可直接 decode/encode 的名字。"""
    meta_enc = str((getattr(doc, "meta", None) or {}).get("encoding") or "").strip()
    if meta_enc:
        try:
            raw.decode(meta_enc)
        except (UnicodeDecodeError, LookupError):
            warnings.append(f"text: meta encoding {meta_enc!r} does not fit source bytes; sniffing")
        else:
            # BOM 保留：UTF-8 BOM 文件用 utf-8-sig 写回才能保留 BOM
            if meta_enc.lower().replace("_", "-") in ("utf-8", "utf8") and raw.startswith(b"\xef\xbb\xbf"):
                return "utf-8-sig"
            return meta_enc

    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    for enc in ("utf-8", "gb18030"):
        try:
            raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if enc == "gb18030":
            warnings.append("text: source is not UTF-8; decoded as GB18030")
        return enc
    warnings.append("text: unable to detect encoding; falling back to latin-1")
    return "latin-1"


def write(doc: Document, decisions: dict[str, Decision], output: str, mode: str) -> ExportResult:
    out = Path(str(output))
    fmt = (getattr(doc, "fmt", "") or "").lower()
    warnings: list[str] = []
    if fmt not in _SUPPORTED:
        return ExportResult(ok=False, output=str(out), method="unsupported",
                            warnings=[f"text exporter cannot export fmt={fmt!r}"],
                            meta={"reason": "unsupported_format"})
    if mode not in ("human", "ai"):
        mode = "human"

    vmap = _resolve_value_map(doc, decisions)
    values = [v for v in vmap if v]
    if not values:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=["text: no redactable decisions"],
                            meta={"reason": "no_targets", "hits": 0})

    source = getattr(doc, "source", None)
    if not source or not Path(str(source)).exists():
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=[f"text: source not found: {source!r}"],
                            meta={"error": "source_missing"})
    try:
        raw = Path(str(source)).read_bytes()
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=[f"text: read failed: {exc}"],
                            meta={"error": "read_failed"})

    encoding = _detect_encoding(doc, raw, warnings)
    try:
        text = raw.decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=warnings + [f"text: decode failed: {exc}"],
                            meta={"error": "decode_failed", "encoding": encoding})

    hits = 0
    found: set[str] = set()
    # 长值先替换，避免重叠目标（如 SSN 与其中的电话片段）互相破坏
    for value, dec in sorted(vmap.items(), key=lambda kv: len(kv[0]), reverse=True):
        if not value or value not in text:
            continue
        count = text.count(value)
        replacement = _replacement(dec, value, mode, warnings)
        text = text.replace(value, replacement)
        hits += count
        found.add(value)

    missing = [v for v in values if v not in found]
    for value in missing:
        # 块文本里可能出现但原始字节里找不到（归一化/合并行等）：只警告，不静默放行
        in_blocks = any(value in (block.text or "") for block in doc.blocks())
        detail = "but present in block text" if in_blocks else ""
        warnings.append(f"text: value {value!r} not found in source bytes {detail}".strip())
    if hits <= 0:
        return ExportResult(ok=False, output=str(out), method="no-op",
                            warnings=warnings + ["text: nothing replaced; refusing to emit copy"],
                            meta={"reason": "nothing_replaced", "hits": 0,
                                  "targets": len(values), "missing": missing,
                                  "encoding": encoding})

    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(text.encode(encoding))
    except Exception as exc:  # noqa: BLE001 - fail-closed
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=warnings + [f"text: write failed: {exc}"],
                            meta={"error": "write_failed", "encoding": encoding})

    # 同编码读回复检；有残留则删成品（fail-closed，不把泄露文件交给 verify 之外的人）
    try:
        back = out.read_bytes().decode(encoding)
    except (UnicodeDecodeError, LookupError) as exc:
        try:
            os.unlink(out)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=warnings + [f"text: output re-read failed: {exc}"],
                            meta={"error": "verify_failed", "encoding": encoding})
    residual = [v for v in values if v in back]
    if residual:
        try:
            os.unlink(out)
        except OSError:
            pass
        return ExportResult(ok=False, output=str(out), method="text",
                            warnings=warnings + [f"text: residual values in output: {residual}"],
                            meta={"error": "residual", "residual": residual,
                                  "hits": hits, "encoding": encoding})

    lines = back.splitlines()
    return ExportResult(
        ok=True, output=str(out), method="text",
        warnings=warnings,
        meta={"hits": hits, "targets": len(values), "missing": missing,
              "encoding": encoding, "lines": len(lines), "mode": mode},
    )
