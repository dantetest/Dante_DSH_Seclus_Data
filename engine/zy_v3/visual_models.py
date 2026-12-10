"""Optional license-clean visual models: stamp (YOLOS) + signature (RF-DETR).

Models are local-only, lazy-loaded and disabled unless ``ZY_V3_VISUAL_MODELS=1``.
All outputs are review candidates, never auto-claims.

Two runtimes are supported:

* **ONNX Runtime (shipped runtime)** — ``model.onnx`` next to each model with
  ``onnxruntime`` (already a dependency for RapidOCR). This keeps the desktop
  installer free of PyTorch while preserving the exact model behaviour; the
  bundled ONNX graphs are exported 1:1 from the Apache-2.0 checkpoints and the
  Python pre/post-processing mirrors the reference implementations
  (YolosImageProcessor / RF-DETR ``predict``).
* **PyTorch (dev fallback)** — used only when the ONNX file is missing and
  torch/transformers/rfdetr happen to be installed (e.g. the V3 dev bench).
"""
from __future__ import annotations

import os
import threading
from pathlib import Path

_MODELS = Path(__file__).resolve().parent / "models" / "visual"
_STAMP_DIR = _MODELS / "stamp"
_SIGN_DIR = _MODELS / "signature"
_STAMP_ONNX = _STAMP_DIR / "model.onnx"
_SIGN_ONNX = _SIGN_DIR / "model.onnx"
_LOCK = threading.RLock()
_STAMP = None
_SIGN = None
_STAMP_ONNX_SESS = None
_SIGN_ONNX_SESS = None

_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)
_STAMP_SHORTEST = 640
_STAMP_LONGEST = 960
_SIGN_SIZE = 560
_SIGN_NUM_SELECT = 300
_YOLOS_MOD = 16


def enabled() -> bool:
    return (os.environ.get("ZY_V3_VISUAL_MODELS", "0").strip().lower()
            not in ("", "0", "false", "no", "off"))


def backend() -> str:
    if _STAMP_ONNX.is_file() or _SIGN_ONNX.is_file():
        return "onnxruntime"
    return "pytorch"


def warmup() -> None:
    """Load the detectors once so the first real document is not delayed."""
    if not enabled():
        return
    try:
        if _STAMP_ONNX.is_file() or _SIGN_ONNX.is_file():
            if _STAMP_ONNX.is_file():
                session = _stamp_onnx_session()
                import numpy as np
                session.run(None, {session.get_inputs()[0].name:
                                   np.zeros((1, 3, 640, 640), dtype=np.float32)})
            if _SIGN_ONNX.is_file():
                session = _sign_onnx_session()
                import numpy as np
                session.run(None, {session.get_inputs()[0].name:
                                   np.zeros((1, 3, _SIGN_SIZE, _SIGN_SIZE), dtype=np.float32)})
            return
        _stamp_model()
        _sign_model()
    except Exception:
        pass


# ───────────────────────── ONNX Runtime: sessions ─────────────────────────

def _new_session(path: Path):
    import onnxruntime as ort
    options = ort.SessionOptions()
    options.log_severity_level = 3
    options.intra_op_num_threads = max(1, min(4, (os.cpu_count() or 2) - 1))
    return ort.InferenceSession(str(path), sess_options=options,
                                providers=["CPUExecutionProvider"])


def _stamp_onnx_session():
    global _STAMP_ONNX_SESS
    if _STAMP_ONNX_SESS is None:
        with _LOCK:
            if _STAMP_ONNX_SESS is None:
                _STAMP_ONNX_SESS = _new_session(_STAMP_ONNX)
    return _STAMP_ONNX_SESS


def _sign_onnx_session():
    global _SIGN_ONNX_SESS
    if _SIGN_ONNX_SESS is None:
        with _LOCK:
            if _SIGN_ONNX_SESS is None:
                _SIGN_ONNX_SESS = _new_session(_SIGN_ONNX)
    return _SIGN_ONNX_SESS


# ───────────────────────── numpy preprocessing ─────────────────────────

def _bilinear_resize_half_pixel(src, out_h: int, out_w: int):
    """Bilinear resize matching ``F.interpolate(mode="bilinear", align_corners=False)``.

    Same convention as torchvision ``resize(..., antialias=False)`` used by
    RF-DETR ``predict()`` (algorithm from RF-DETR, Apache-2.0).
    """
    import numpy as np
    src_h, src_w = src.shape[-2], src.shape[-1]
    src_y = (np.arange(out_h, dtype=np.float32) + 0.5) * (src_h / out_h) - 0.5
    src_x = (np.arange(out_w, dtype=np.float32) + 0.5) * (src_w / out_w) - 0.5
    src_y = np.clip(src_y, 0.0, src_h - 1)
    src_x = np.clip(src_x, 0.0, src_w - 1)
    y0 = np.floor(src_y).astype(np.int64)
    x0 = np.floor(src_x).astype(np.int64)
    y1 = np.minimum(y0 + 1, src_h - 1)
    x1 = np.minimum(x0 + 1, src_w - 1)
    dy = (src_y - y0)[:, None]
    dx = (src_x - x0)[None, :]
    a = src[..., y0[:, None], x0[None, :]]
    b = src[..., y0[:, None], x1[None, :]]
    c = src[..., y1[:, None], x0[None, :]]
    d = src[..., y1[:, None], x1[None, :]]
    out = (1 - dy) * ((1 - dx) * a + dx * b) + dy * ((1 - dx) * c + dx * d)
    return out.astype(np.float32, copy=False)


def _yolos_target_size(height: int, width: int, size: int = _STAMP_SHORTEST,
                       max_size: int | None = _STAMP_LONGEST,
                       mod_size: int = _YOLOS_MOD) -> tuple[int, int]:
    """Replicates ``get_size_with_aspect_ratio_yolos`` from transformers."""
    raw_size = None
    if max_size is not None:
        min_original_size = float(min((height, width)))
        max_original_size = float(max((height, width)))
        if max_original_size / min_original_size * size > max_size:
            raw_size = max_size * min_original_size / max_original_size
            size = int(round(raw_size))
    if width < height:
        out_w = size
        if max_size is not None and raw_size is not None:
            out_h = int(raw_size * height / width)
        else:
            out_h = int(size * height / width)
    elif (height <= width and height == size) or (width <= height and width == size):
        out_h, out_w = height, width
    else:
        out_h = size
        if max_size is not None and raw_size is not None:
            out_w = int(raw_size * width / height)
        else:
            out_w = int(size * width / height)
    if mod_size:
        out_w -= out_w % mod_size
        out_h -= out_h % mod_size
    return out_h, out_w


def _preprocess_stamp(rgb):
    """YolosImageProcessor equivalent: resize /255 / ImageNet-normalise → NCHW."""
    import numpy as np
    from PIL import Image
    img = Image.fromarray(rgb) if isinstance(rgb, np.ndarray) else rgb
    oh, ow = _yolos_target_size(img.height, img.width)
    resized = img.convert("RGB").resize((ow, oh), Image.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    arr = (arr - np.array(_IMAGENET_MEAN, dtype=np.float32)) / np.array(
        _IMAGENET_STD, dtype=np.float32)
    return np.transpose(arr, (2, 0, 1))[None].astype(np.float32)


def _preprocess_signature(rgb):
    """RF-DETR predict() preprocessing: half-pixel bilinear to 560, ImageNet norm."""
    import numpy as np
    from PIL import Image
    img = Image.fromarray(rgb) if isinstance(rgb, np.ndarray) else rgb
    arr = np.asarray(img.convert("RGB"), dtype=np.float32) / 255.0
    chw = np.transpose(arr, (2, 0, 1))
    chw = _bilinear_resize_half_pixel(chw, _SIGN_SIZE, _SIGN_SIZE)
    mean = np.array(_IMAGENET_MEAN, dtype=np.float32)[:, None, None]
    std = np.array(_IMAGENET_STD, dtype=np.float32)[:, None, None]
    return ((chw - mean) / std)[None].astype(np.float32)


# ───────────────────────── ONNX Runtime: postprocess ─────────────────────────

def _softmax_last(logits):
    import numpy as np
    shifted = logits - logits.max(axis=-1, keepdims=True)
    exp = np.exp(shifted)
    return exp / exp.sum(axis=-1, keepdims=True)


def _sigmoid(values):
    import numpy as np
    clipped = np.clip(values.astype(np.float32), -88.0, 88.0)
    return 1.0 / (1.0 + np.exp(-clipped))


def _stamp_boxes_onnx(rgb, threshold: float):
    import numpy as np
    session = _stamp_onnx_session()
    feeds = {session.get_inputs()[0].name: _preprocess_stamp(rgb)}
    logits, boxes = session.run(["logits", "pred_boxes"], feeds)
    logits = np.asarray(logits, dtype=np.float32)[0]          # (Q, C+1)
    boxes = np.asarray(boxes, dtype=np.float32)[0]            # (Q, 4) cxcywh
    if logits.shape[-1] > 1:                                  # transformers convention
        prob = _softmax_last(logits)[..., :-1]
    else:
        prob = _sigmoid(logits)
    scores = prob.max(axis=-1)
    keep = np.where(scores >= threshold)[0]
    height, width = rgb.shape[0], rgb.shape[1]
    out = []
    for qi in keep:
        cx, cy, bw, bh = (float(v) for v in boxes[qi])
        out.append(((cx - bw / 2) * width, (cy - bh / 2) * height,
                    (cx + bw / 2) * width, (cy + bh / 2) * height))
    return out


def _signature_boxes_onnx(rgb, threshold: float):
    import numpy as np
    session = _sign_onnx_session()
    feeds = {session.get_inputs()[0].name: _preprocess_signature(rgb)}
    dets, labels = session.run(["dets", "labels"], feeds)
    dets = np.asarray(dets, dtype=np.float32)[0]              # (Q, 4) cxcywh
    logits = np.asarray(labels, dtype=np.float32)[0]          # (Q, C)
    scores = _sigmoid(logits)
    num_select = min(_SIGN_NUM_SELECT, scores.shape[0])
    height, width = rgb.shape[0], rgb.shape[1]
    out = []
    for qi in range(scores.shape[0]):
        ci = int(scores[qi].argmax())
        score = float(scores[qi, ci])
        if score < threshold:
            continue
        cx, cy, bw, bh = (float(v) for v in dets[qi])
        out.append(((cx - bw / 2) * width, (cy - bh / 2) * height,
                    (cx + bw / 2) * width, (cy + bh / 2) * height))
    out.sort(key=lambda b: b[0])
    return out[:num_select]


# ───────────────────────── PyTorch fallback (dev only) ─────────────────────────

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


def _stamp_boxes_torch(rgb, threshold: float):
    import torch
    from PIL import Image
    proc, model = _stamp_model()
    img = Image.fromarray(rgb)
    inputs = proc(images=img, return_tensors="pt")
    with torch.no_grad():
        out = model(**inputs)
    res = proc.post_process_object_detection(
        out, threshold=threshold, target_sizes=[img.size[::-1]])[0]
    return [(float(b[0]), float(b[1]), float(b[2]), float(b[3]))
            for b, s in zip(res["boxes"], res["scores"]) if float(s) >= threshold]


def _signature_boxes_torch(rgb, threshold: float):
    from PIL import Image
    model = _sign_model()
    det = model.predict(Image.fromarray(rgb), threshold=threshold)
    boxes = getattr(det, "xyxy", None)
    if boxes is None:
        return []
    return [(float(b[0]), float(b[1]), float(b[2]), float(b[3])) for b in boxes]


# ───────────────────────── public API ─────────────────────────

def detect_stamps(rgb) -> list[tuple[float, float, float, float]]:
    if not enabled() or rgb is None:
        return []
    threshold = float(os.environ.get("ZY_V3_STAMP_THRESHOLD", "0.5"))
    try:
        if _STAMP_ONNX.is_file():
            return _stamp_boxes_onnx(rgb, threshold)
        return _stamp_boxes_torch(rgb, threshold)
    except Exception:
        return []


def detect_signatures(rgb) -> list[tuple[float, float, float, float]]:
    if not enabled() or rgb is None:
        return []
    threshold = float(os.environ.get("ZY_V3_SIGN_THRESHOLD", "0.45"))
    try:
        if _SIGN_ONNX.is_file():
            return _signature_boxes_onnx(rgb, threshold)
        if (_SIGN_DIR / "checkpoint_best_total.pth").is_file():
            return _signature_boxes_torch(rgb, threshold)
        return []
    except Exception:
        return []
