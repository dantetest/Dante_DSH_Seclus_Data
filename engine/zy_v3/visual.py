"""Lightweight visual-PII review scan (license-clean: PIL + NumPy + OpenCV).

Findings are review signals, not claims that all visual PII was found:
- red seals/stamps (connected red regions),
- faces (OpenCV Haar cascades, tiled for large pages),
- QR/barcodes (OpenCV QRCodeDetector; optional zxing-cpp),
- signature/handwriting candidates (ink blobs not covered by OCR text boxes).

Coordinates returned to metadata are page-image pixels; no decoded barcode
content is stored (invoice QR may contain tax numbers).
"""
from __future__ import annotations

import os

from .contracts import Document

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None


def _render_pages(path: str, fmt: str, limit: int | None = None, dpi: int | None = None):
    import os
    limit = int(limit or os.environ.get("ZY_V3_VISUAL_PAGES", "12"))
    dpi = int(dpi or os.environ.get("ZY_V3_VISUAL_DPI", "120"))
    fmt = fmt.lower()
    if fmt == "image":
        from PIL import Image
        return [Image.open(path).convert("RGB")], dpi
    if fmt == "tiff":
        from PIL import Image, ImageSequence
        with Image.open(path) as im:
            frames = [frame.convert("RGB") for _, frame in
                      zip(range(limit), ImageSequence.Iterator(im))]
        return frames, dpi
    if fmt == "pdf":
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(path)
        pages = []
        try:
            for idx in range(min(len(doc), limit)):
                page = doc[idx]
                try:
                    pages.append(page.render(scale=dpi / 72).to_pil().convert("RGB"))
                finally:
                    page.close()
        finally:
            doc.close()
        return pages, dpi
    return [], dpi


def _merge_boxes(boxes, gap: float):
    out = [list(b) for b in boxes]
    changed = True
    while changed:
        changed = False
        merged = []
        for b in out:
            target = None
            for m in merged:
                if not (b[2] < m[0] - gap or m[2] < b[0] - gap or
                        b[3] < m[1] - gap or m[3] < b[1] - gap):
                    target = m
                    break
            if target is None:
                merged.append(list(b))
            else:
                target[0] = min(target[0], b[0])
                target[1] = min(target[1], b[1])
                target[2] = max(target[2], b[2])
                target[3] = max(target[3], b[3])
                changed = True
        out = merged
    return [tuple(float(v) for v in b) for b in out]


def _seals(arr) -> list[tuple]:
    if cv2 is None or np is None or arr is None:
        return []
    h, w = arr.shape[:2]
    if h < 64 or w < 64:
        return []
    r = arr[:, :, 0].astype(np.int16)
    g = arr[:, :, 1].astype(np.int16)
    b = arr[:, :, 2].astype(np.int16)
    redness = r - (g + b) // 2
    mask = ((redness > 16) & (r > 80)).astype(np.uint8) * 255
    block = 16
    hb, wb = h // block, w // block
    if hb < 4 or wb < 4:
        return []
    score = mask[:hb * block, :wb * block].reshape(
        hb, block, wb, block).mean(axis=(1, 3)) / 255.0
    gem = (score > 0.012).astype(np.uint8)
    n, _, stats, _ = cv2.connectedComponentsWithStats(gem, 8)
    boxes = []
    for i in range(1, n):
        bx, by, bw, bh, _ = stats[i]
        if bw < 4 or bh < 4 or bw > wb * 0.9 or bh > hb * 0.9:
            continue
        x0, y0 = bx * block, by * block
        x1, y1 = min(w, (bx + bw) * block), min(h, (by + bh) * block)
        if (x1 - x0) < w * 0.03 or (y1 - y0) < h * 0.03:
            continue
        boxes.append((x0, y0, x1, y1))
    return _merge_boxes(boxes, gap=8.0)


_MP_FACE = None
_MP_LOCK = None


def _faces_mediapipe(arr) -> list[tuple]:
    """Optional MediaPipe face detector (Apache-2.0 package, CPU)."""
    global _MP_FACE, _MP_LOCK
    try:
        import threading
        import mediapipe as mp
        if _MP_LOCK is None:
            _MP_LOCK = threading.Lock()
        if _MP_FACE is None:
            _MP_FACE = mp.solutions.face_detection.FaceDetection(
                model_selection=1, min_detection_confidence=0.35)
        with _MP_LOCK:
            result = _MP_FACE.process(arr)
        h, w = arr.shape[:2]
        boxes = []
        for det in (result.detections or []):
            r = det.location_data.relative_bounding_box
            boxes.append((max(0.0, r.xmin * w), max(0.0, r.ymin * h),
                          min(float(w), (r.xmin + r.width) * w),
                          min(float(h), (r.ymin + r.height) * h)))
        return _merge_boxes(boxes, gap=10.0)
    except Exception:
        return []


def _faces(arr) -> list[tuple]:
    if cv2 is None or np is None or arr is None:
        return []
    mp_boxes = _faces_mediapipe(arr)
    if mp_boxes:
        return mp_boxes
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    cascades = []
    for name in ("haarcascade_frontalface_default.xml",
                 "haarcascade_frontalface_alt2.xml",
                 "haarcascade_profileface.xml"):
        try:
            cascades.append(cv2.CascadeClassifier(cv2.data.haarcascades + name))
        except Exception:
            pass
    boxes: list[tuple] = []
    h, w = gray.shape[:2]
    # tile large pages; faces may be small
    tiles = [(0, 0, w, h)]
    if max(w, h) > 1600:
        midx, midy = w // 2, h // 2
        tiles = [(0, 0, midx + 80, midy + 80), (midx - 80, 0, w, midy + 80),
                 (0, midy - 80, midx + 80, h), (midx - 80, midy - 80, w, h)]
    for x0, y0, x1, y1 in tiles:
        tile = gray[max(0, y0):min(h, y1), max(0, x0):min(w, x1)]
        if tile.size == 0:
            continue
        for cascade in cascades:
            if cascade.empty():
                continue
            faces = cascade.detectMultiScale(tile, scaleFactor=1.08,
                                             minNeighbors=5, minSize=(28, 28))
            for (fx, fy, fw, fh) in faces:
                boxes.append((float(x0 + fx), float(y0 + fy),
                              float(x0 + fx + fw), float(y0 + fy + fh)))
    return _merge_boxes(boxes, gap=12.0)


def _qrcodes(arr) -> list[tuple]:
    if cv2 is None or np is None or arr is None:
        return []
    try:
        detector = cv2.QRCodeDetector()
        ok, points, *_ = detector.detect(arr)
    except Exception:
        return []
    if not ok or points is None:
        return []
    pts = points[0] if points.ndim == 3 else points
    try:
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        return [(min(xs), min(ys), max(xs), max(ys))]
    except Exception:
        return []


def _text_boxes_px(doc: Document, page_index: int, image_size) -> list[tuple]:
    """OCR block rects -> page-image pixel boxes (unrotated pages only)."""
    if page_index >= len(doc.pages):
        return []
    page = doc.pages[page_index]
    if not page.width or not page.height:
        return []
    scale_x = image_size[0] / float(page.width)
    scale_y = image_size[1] / float(page.height)
    out = []
    for block in page.blocks:
        if block.kind != "image_text" or block.rect is None:
            continue
        x0, y0, x1, y1 = (float(v) for v in block.rect)
        out.append((x0 * scale_x, (float(page.height) - y1) * scale_y,
                    x1 * scale_x, (float(page.height) - y0) * scale_y))
    return out


def _signatures(arr, text_boxes: list[tuple], dpi: float) -> list[tuple]:
    if cv2 is None or np is None or arr is None:
        return []
    gray = cv2.cvtColor(arr, cv2.COLOR_RGB2GRAY)
    ink = (gray < 150).astype(np.uint8) * 255
    pad = max(2, int(dpi * 0.012))
    for x0, y0, x1, y1 in text_boxes:
        cv2.rectangle(ink, (int(x0) - pad, int(y0) - pad),
                      (int(x1) + pad, int(y1) + pad), 0, -1)
    k = max(3, int(dpi * 0.05)) | 1
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE,
                           cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    h, w = gray.shape[:2]
    n, _, stats, _ = cv2.connectedComponentsWithStats(ink, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if bw < dpi * 0.25 or bh < dpi * 0.12:
            continue
        if bw > w * 0.6 or bh > h * 0.25:
            continue
        if (y + bh / 2.0) < h * 0.30:
            continue
        fill = area / float(bw * bh)
        if fill < 0.04 or fill > 0.75:
            continue
        out.append((x, y, x + bw, y + bh))
    return _merge_boxes(out, gap=dpi * 0.03)


def scan(doc: Document, *, dpi: int | None = None,
         max_pages: int | None = None) -> dict:
    fmt = (doc.fmt or "").lower()
    limit = int(os.environ.get("ZY_V3_VISUAL_PAGES", "12") or 12)
    if max_pages:
        limit = min(limit, int(max_pages))
    total_pages = None
    if fmt == "pdf":
        try:
            import pypdfium2 as pdfium
            d = pdfium.PdfDocument(doc.source)
            total_pages = len(d)
            d.close()
        except Exception:
            total_pages = None
    pages, dpi = _render_pages(doc.source, fmt, limit=limit, dpi=dpi)
    truncated = bool(total_pages and total_pages > len(pages))
    if not pages:
        return {"available": False, "error": "no_pages"}
    rotations = (doc.meta or {}).get("page_rotations") or {}
    seals, faces, qrs, signatures = [], [], [], []
    stamps, model_signatures = [], []
    route = (doc.meta or {}).get("route") or ""
    doc_text = "".join((b.text or "") for p in doc.pages for b in p.blocks)
    signature_anchor = any(k in doc_text for k in
                           ("签字", "签名", "盖章", "签章", "手签", "公章"))
    stamp_anchor = any(k in doc_text for k in
                       ("印章", "盖章", "公章", "签章", "红章"))
    seal_routes = os.environ.get("ZY_V3_VISUAL_SEAL_ROUTES",
                                 "legal_contract,form,invoice,id_document").split(",")
    seal_routes = {x.strip() for x in seal_routes if x.strip()}
    for idx, image in enumerate(pages):
        arr = np.asarray(image) if np is not None else None
        if route in seal_routes or not route:
            seals.extend((idx, b) for b in _seals(arr))
        faces.extend((idx, b) for b in _faces(arr))
        qrs.extend((idx, b) for b in _qrcodes(arr))
        if (route in ("legal_contract", "form") and signature_anchor
                and int(rotations.get(idx, 0) or 0) == 0 and idx < len(doc.pages)):
            page_blocks = doc.pages[idx].blocks
            if any(b.kind == "image_text" for b in page_blocks):
                boxes = _text_boxes_px(doc, idx, image.size)
                signatures.extend((idx, b) for b in _signatures(arr, boxes, dpi))
        if route in ("legal_contract", "form") and stamp_anchor:
            try:
                from .visual_models import detect_stamps
                stamps.extend((idx, b) for b in detect_stamps(arr))
            except Exception:
                pass
        if route in ("legal_contract", "form") and signature_anchor:
            try:
                from .visual_models import detect_signatures
                model_signatures.extend((idx, b) for b in detect_signatures(arr))
            except Exception:
                pass
    return {
        "available": True,
        "route": route,
        "signature_anchor": signature_anchor,
        "pages_checked": len(pages),
        "seals": [{"page": p, "rect": list(b)} for p, b in seals],
        "faces": [{"page": p, "rect": list(b)} for p, b in faces],
        "qrcodes": [{"page": p, "rect": list(b)} for p, b in qrs],
        "signatures": [{"page": p, "rect": list(b)} for p, b in signatures],
        "stamps": [{"page": p, "rect": list(b)} for p, b in stamps],
        "model_signatures": [{"page": p, "rect": list(b)} for p, b in model_signatures],
        "red_seal_pages": sorted({p for p, _ in seals}),
        "face_count": len(faces),
        "face_detector": "opencv-haar-multiscale",
        "handwriting": "signature_candidates",
        "truncated": truncated,
        "review_required": bool(truncated or seals or faces or qrs or signatures
                                or stamps or model_signatures
                                or fmt in ("image", "tiff")),
    }
