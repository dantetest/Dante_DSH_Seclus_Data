"""V3_APP isolated worker: process one document and write a result JSON."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    APP = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / "app"
else:
    APP = Path(__file__).resolve().parent
ENGINE = APP.parent / "engine"
sys.path.insert(0, str(ENGINE))

from zy_v3.pipeline import process  # noqa: E402
from zy_v3.ingest import ingest  # noqa: E402


def _entity(e) -> dict:
    return {
        "id": e.id, "etype": e.etype, "value": e.value,
        "tier": e.tier, "confidence": e.confidence, "origin": e.origin,
        "status": e.status, "rule_id": e.rule_id,
        "spans": [{"block_id": s.block_id, "start": s.start, "end": s.end,
                   "page": s.page, "rect": list(s.rect) if s.rect else None}
                  for s in (e.spans or [])],
    }




def _light_pages(source: str, fmt: str):
    """Page dimensions without OCR (raster preview only needs sizes)."""
    try:
        if fmt == "pdf":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(source))
            out = []
            for i in range(len(doc)):
                p = doc[i]
                w, h = p.get_size()
                out.append({"index": i, "width": float(w), "height": float(h)})
                p.close()
            doc.close()
            return out
        if fmt in ("image", "tiff"):
            from PIL import Image, ImageSequence
            with Image.open(source) as im:
                return [{"index": i, "width": float(f.width), "height": float(f.height)}
                        for i, f in enumerate(ImageSequence.Iterator(im))]
    except Exception:
        pass
    return [{"index": 0, "width": 595.0, "height": 842.0}]


def main() -> int:
    src, out, result_path = sys.argv[1], sys.argv[2], sys.argv[3]
    locale = sys.argv[4] if len(sys.argv) > 4 else "zh-Hans"
    mode = sys.argv[5] if len(sys.argv) > 5 else "human"
    excludes = json.loads(sys.argv[6]) if len(sys.argv) > 6 else []
    allow_empty = bool(int(sys.argv[7])) if len(sys.argv) > 7 else False
    os.environ["ZY_V3_LEGAL_STRICT"] = "0"
    os.environ["ZY_V3_FORM_STRICT"] = "0"
    result = {"ok": False, "entities": [], "warnings": [], "reasons": []}
    try:
        res = process(str(src), str(out), mode=mode, locale=locale,
                      exclude_values=set(excludes), allow_empty=allow_empty)
        result.update({
            "ok": bool(res.ok), "fmt": res.fmt,
            "entities": [_entity(e) for e in res.entities or []],
            "warnings": list(res.warnings or []),
            "reasons": list(res.reasons or []),
            "metadata": res.metadata or {},
        })
        if result.get("fmt") in ("pdf", "image", "tiff"):
            result["blocks"] = []
            result["page_meta"] = _light_pages(str(src), result.get("fmt"))
        else:
            try:
                doc = ingest(str(src), locale=locale)
                result["blocks"] = [{"id": b.id, "text": b.text, "page": b.page,
                                     "kind": b.kind} for b in doc.blocks()]
                result["page_meta"] = [{"index": p.index, "width": p.width,
                                        "height": p.height} for p in doc.pages]
                try:
                    from zy_v3.pipeline import _close_handle
                    _close_handle(doc)
                except Exception:
                    pass
            except Exception:
                result["blocks"] = []
                result["page_meta"] = []
    except Exception as exc:  # noqa: BLE001
        result.update({"ok": False,
                       "error": f"{type(exc).__name__}: {exc}"})
    Path(result_path).write_text(json.dumps(result, ensure_ascii=False),
                                encoding="utf-8")
    sys.stdout.flush()
    os._exit(0 if result.get("ok") else 1)


if __name__ == "__main__":
    sys.exit(main())
