# 生产级视觉 PII 模型调研

> 目标：给 V3 找“可商用、可离线、许可证可审计”的视觉模型。
> 结论：没有单一开源模型覆盖人脸/手写/印章/签名；需要组合，且部分模型训练数据 provenance 仍需审计。

## 候选矩阵

| 模型 | 任务 | 代码/权重许可 | 商用 | 备注 |
|---|---|---|---|---|
| MediaPipe Face Detection | 人脸 | Apache-2.0 包 | ✅ | 已接入 V3 作为可选检测；训练数据未公开 |
| PaddleOCR PP-OCRv5 | 手写/印刷文字 | Apache-2.0 | ✅ | 已接入 V3；手写文字强 |
| Ooredoo stamp YOLOS small | 印章/印章检测 | Apache-2.0 | ✅ 已接入 | HuggingFace 单类印章检测 |
| LegalDocuMan RF-DETR | 签名/手写签名框 | Apache-2.0 | ✅ 已接入 | RF-DETR 单类签名检测 |
| OWLv2 | 开放词目标检测（face/stamp/signature） | Apache-2.0 | ✅ | 可 zero-shot，但模型大、CPU 慢 |
| SFace (OpenCV Zoo) | 人脸识别 | Apache-2.0 | ✅ | 识别非检测；训练数据需核对 |
| InsightFace / SCRFD | 人脸检测/识别 | 代码 MIT，权重非商用 | ❌ | 不能进 V3 |
| Ultralytics signature dataset | 签名 | AGPL-3.0 | ❌ | 出海闭源不能直接用 |
| Surya | OCR/版面 | 代码 GPL，权重限制 | ❌ | 不选 |
| YuNet | 人脸 | 权重 MIT，WIDER FACE 训练数据 NC-ND | ❌ | 已移除 |
| Chandra OCR | 文档 OCR | 权重 OpenRAIL 限制 | ❌ | 不选 |

## 推荐组合

```text
人脸       MediaPipe Face Detection（当前）
手写文字   PaddleOCR PP-OCRv5（当前）
印章       Ooredoo stamp YOLOS small（待接）
签名       LegalDocuMan RF-DETR（待接）
二维码/条码 OpenCV QRCodeDetector（当前）
```

## 接入前提

1. PyTorch/Transformers/ONNX 运行时；
2. 模型文件 + `manifest.json`（license/training_data/source）；
3. `model_asset_gate` 通过；
4. 输出统一转成 V3 `visual_findings` 的 `{page,rect}`；
5. 视觉结果仍进入工作台 pending review，不自动承诺零漏检。

## 当前状态

- MediaPipe 人脸：已接入 `zy_v3/visual.py`，作为可选 DNN；
- PP-OCRv5：已接入 OCR profile；
- Ooredoo/RF-DETR/OWLv2：已调研，未下载模型/未接入；
- 印章/签名仍走 OpenCV 规则 + review。
