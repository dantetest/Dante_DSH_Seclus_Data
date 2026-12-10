# -*- coding: utf-8 -*-
"""One-off: export the two Apache-2.0 visual checkpoints to ONNX (dev machine only).

The desktop installer ships only the ONNX graphs and runs them with onnxruntime;
PyTorch / transformers / rfdetr are build-time tools, not runtime dependencies.

    # dev extras: pip install torch torchvision transformers rfdetr supervision onnx onnxscript
    python desktop/tools/export_visual_onnx.py

Output (LFS-tracked, committed):
    engine/zy_v3/models/visual/stamp/model.onnx       (YOLOS, Ooredoo stamp)
    engine/zy_v3/models/visual/signature/model.onnx   (RF-DETR, LegalDocuMan signature)

The pre/post-processing in engine/zy_v3/visual_models.py mirrors
YolosImageProcessor and RF-DETR's predict() so ONNX results match the PyTorch
reference bit-for-bit on the parity images used during development.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VIS = ROOT / "engine" / "zy_v3" / "models" / "visual"


def export_stamp() -> Path:
    import torch
    from PIL import Image
    from transformers import AutoImageProcessor, AutoModelForObjectDetection

    proc = AutoImageProcessor.from_pretrained(str(VIS / "stamp"), local_files_only=True)
    model = AutoModelForObjectDetection.from_pretrained(
        str(VIS / "stamp"), local_files_only=True).eval()
    pixel_values = proc(images=Image.new("RGB", (640, 480), "white"),
                        return_tensors="pt")["pixel_values"]
    out = VIS / "stamp" / "model.onnx"
    torch.onnx.export(
        model, (pixel_values,), str(out),
        input_names=["pixel_values"], output_names=["logits", "pred_boxes"],
        opset_version=17, do_constant_folding=True, dynamo=False,
        dynamic_axes={"pixel_values": {2: "height", 3: "width"},
                      "logits": {0: "batch"}, "pred_boxes": {0: "batch"}},
    )
    return out


def export_signature() -> Path:
    from rfdetr import RFDETRBase

    model = RFDETRBase(pretrain_weights=str(VIS / "signature" / "checkpoint_best_total.pth"))
    out = Path(model.export(output_dir=str(VIS / "signature"), format="onnx", verbose=False))
    # rfdetr writes rfdetr-base.onnx next to the checkpoint; normalise the name
    target = VIS / "signature" / "model.onnx"
    if out != target:
        out.replace(target)
    return target


def main() -> int:
    for path in (export_stamp(), export_signature()):
        print(f"{path.relative_to(ROOT)}  {path.stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
