"""Long-lived V3 worker daemon: loads engine/OCR once, processes jobs serially."""
from __future__ import annotations

import contextlib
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
        "id": e.id, "etype": e.etype, "value": e.value, "tier": e.tier,
        "confidence": e.confidence, "origin": e.origin, "status": e.status,
        "rule_id": e.rule_id,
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


def _handle(req: dict) -> dict:
    src, out = req["source"], req["output"]
    result_path = req["result_path"]
    locale = req.get("locale", "zh-Hans")
    mode = req.get("mode", "human")
    excludes = set(req.get("excludes") or [])
    allow_empty = bool(req.get("allow_empty"))
    os.environ["ZY_V3_LEGAL_STRICT"] = "0"
    os.environ["ZY_V3_FORM_STRICT"] = "0"
    result = {"ok": False, "entities": [], "warnings": [], "reasons": []}
    try:
        ext = Path(str(src)).suffix.lower()
        verification = "sampled" if ext in (".docx", ".xlsx", ".pptx",
                                               ".txt", ".csv", ".md") else "full"
        large_pdf_sampled = False
        if ext == ".pdf":
            try:
                import pypdfium2 as pdfium
                probe = pdfium.PdfDocument(str(src))
                try:
                    page_count = len(probe)
                finally:
                    probe.close()
                if page_count > 40:
                    # Large PDFs: residual text is still checked; expensive
                    # redetect is sampled. Never claim full verified delivery.
                    verification = "sampled"
                    large_pdf_sampled = True
            except Exception:
                large_pdf_sampled = False
        res = process(str(src), str(out), mode=mode, locale=locale,
                      exclude_values=excludes, allow_empty=allow_empty,
                      verification=verification,
                      allow_review=bool(req.get("allow_review")))
        if large_pdf_sampled:
            res.metadata["verification_sampled"] = True
            res.metadata["review_required"] = True
            res.warnings.append("large PDF: sampled verification; manual review required")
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
        result.update({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
    Path(result_path).write_text(json.dumps(result, ensure_ascii=False),
                                 encoding="utf-8")
    return {"done": True, "ok": bool(result.get("ok")), "result": result_path}


def main() -> int:
    # Keep protocol stdout clean; engine logs go to stderr.
    proto = sys.stdout
    sys.stdout = sys.stderr
    try:
        import openpyxl  # noqa: F401
        import docx  # noqa: F401
        import pptx  # noqa: F401
        import pypdfium2  # noqa: F401
        from zy_v3.ocr import warmup, ocr_image
        from PIL import Image
        with contextlib.redirect_stdout(sys.stderr):
            warmup("zh-Hans")
            # warm the detection/recognition graph, not just model load
            ocr_image(Image.new("RGB", (320, 120), "white"), locale="zh-Hans")
    except Exception:
        pass
    proto.write(json.dumps({"ready": True}) + "\n")
    proto.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            with contextlib.redirect_stdout(sys.stderr):
                resp = _handle(req)
        except Exception as exc:  # noqa: BLE001
            resp = {"done": True, "ok": False,
                    "error": f"{type(exc).__name__}: {exc}"}
        proto.write(json.dumps(resp, ensure_ascii=False) + "\n")
        proto.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
