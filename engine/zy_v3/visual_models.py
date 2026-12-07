"""Optional license-clean visual models: stamp (YOLOS) + signature (RF-DETR).

Models are local-only; loading is lazy and disabled unless
ZY_V3_VISUAL_MODELS=1. All outputs are review candidates, never auto-claims.
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

_MODELS = Path(__file__).resolve().parent / "models" / "visual"
_STAMP_DIR = _MODELS / "stamp"
_SIGN_DIR = _MODELS / "signature"
_LOCK = threading.RLock()
_STAMP = None
_SIGN = None


def enabled() -> bool:
    return (os.environ.get("ZY_V3_VISUAL_MODELS", "0").strip().lower()
            not in ("", "0", "false", "no", "off"))


def _stamp_model():
    global _STAMP
    if _STAMP is not None:
        return _STAMP
    with _LOCK:
        if _STAMP is None:
            from transformers import AutoImageProcessor, AutoModelForObjectDetection
            proc = AutoImageProcessor.from_pretrained(str(_STAMP_DIR), local_files_only=True)
            model = AutoModelForObjectDetection.from_pretrained(
                str(_STAMP_DIR), local_files_only=True)
            model.eval()
            _STAMP = (proc, model)
    return _STAMP


def _sign_model():
    global _SIGN
    if _SIGN is not None:
        return _SIGN
    with _LOCK:
        if _SIGN is None:
            from rfdetr import RFDETRBase
            _SIGN = RFDETRBase(pretrain_weights=str(_SIGN_DIR / "checkpoint_best_total.pth"))
    return _SIGN


def detect_stamps(rgb) -> list[tuple[float, float, float, float]]:
    if not enabled() or not _STAMP_DIR.is_dir():
        return []
    try:
        import torch
        from PIL import Image
        proc, model = _stamp_model()
        img = Image.fromarray(rgb)
        inputs = proc(images=img, return_tensors="pt")
        with torch.no_grad():
            out = model(**inputs)
        res = proc.post_process_object_detection(
            out, threshold=float(os.environ.get("ZY_V3_STAMP_THRESHOLD", "0.5")),
            target_sizes=[img.size[::-1]])[0]
        return [(float(b[0]), float(b[1]), float(b[2]), float(b[3]))
                for b, s in zip(res["boxes"], res["scores"])
                if float(s) >= 0.5]
    except Exception:
        return []


def detect_signatures(rgb) -> list[tuple[float, float, float, float]]:
    if not enabled() or not (_SIGN_DIR / "checkpoint_best_total.pth").is_file():
        return []
    try:
        from PIL import Image
        model = _sign_model()
        det = model.predict(Image.fromarray(rgb),
                            threshold=float(os.environ.get("ZY_V3_SIGN_THRESHOLD", "0.45")))
        boxes = getattr(det, "xyxy", None)
        if boxes is None:
            return []
        return [(float(b[0]), float(b[1]), float(b[2]), float(b[3])) for b in boxes]
    except Exception:
        return []
