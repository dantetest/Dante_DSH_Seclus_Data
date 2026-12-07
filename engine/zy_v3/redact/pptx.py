"""PPTX text redaction: preserve layout, replace text nodes in slide XML."""
from __future__ import annotations

import io
import zipfile
from pathlib import Path

from lxml import etree

from ..contracts import Decision, Document, ExportResult

_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _replacement(dec: Decision, value: str, mode: str) -> str:
    if mode == "human" or getattr(dec, "strategy", "black") in ("black", "mask"):
        return "█" * len(value)
    rep = getattr(dec, "replacement", None)
    return str(rep) if rep else "█" * len(value)


def write(doc: Document, value_map: dict[str, Decision], output: str,
          mode: str) -> ExportResult:
    src = Path(doc.source)
    out = Path(output)
    pairs = [(v, _replacement(d, v, mode)) for v, d in value_map.items() if v]
    try:
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.startswith("ppt/slides/") and item.filename.endswith(".xml"):
                    root = etree.fromstring(data)
                    changed = False
                    for node in root.iter(f"{_NS}t"):
                        if not node.text:
                            continue
                        text = node.text
                        for value, rep in pairs:
                            if value in text:
                                text = text.replace(value, rep)
                                changed = True
                        node.text = text
                    if changed:
                        data = etree.tostring(root, xml_declaration=True,
                                              encoding="UTF-8", standalone=True)
                zout.writestr(item, data)
        return ExportResult(ok=out.is_file(), output=str(out), method="pptx-text",
                            warnings=[])
    except Exception as exc:  # noqa: BLE001
        return ExportResult(ok=False, output=str(out), method="pptx-text",
                            warnings=[f"{type(exc).__name__}: {exc}"],
                            meta={"reason": "export_failed"})
