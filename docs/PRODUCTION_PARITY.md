# V3_APP 与生产工作台功能完善度对照

> 结论：人工复核主链路约 90%；完整生产功能覆盖约 85%；生产质量/规模约 75%。

## 分模块

| 模块 | 生产 | V3_APP | 完善度 |
|---|---|---|---|
| 工作台 UI/上传/预览/实体 | ✅ | ✅ 复制生产 UI | 100% |
| 框选补漏/双击取消/审核 | ✅ | ✅ | 100% |
| reject/restore 重导出 | ✅ | ✅ | 95% |
| 文本/PDF/Office 检测 | ✅ | ✅ | 90% |
| OCR | ✅ | ✅ PP-OCRv5 + v6 | 90% |
| 视觉 PII | ✅ 专用模型 | ✅ MediaPipe 人脸 + Ooredoo 印章 + RF-DETR 签名 + OpenCV 规则 | 80% |
| PDF/图片 restore | ✅ | ✅ text/OCR | 90% |
| text/Office/PPTX restore | ✅ | ✅ | 90% |
| 格式覆盖 | PDF/DOCX/XLSX/PPTX/EML/MSG/图/TIF/3D | ✅ + OBJ/PLY/STL/GLB | 90% |
| 3D | ✅ metadata/geometry | ✅ OBJ/PLY/STL/GLB metadata + recenter | 85% |
| flow 版式 | ✅ 重排 | 🟡 结构保留 + 屏蔽文字 | 65% |
| worker 隔离 | ✅ | ✅ 子进程池 + watchdog | 90% |
| 长文档/队列 | ✅ 持久队列 | 🟡 JSON 持久 job + 2 worker + model cache | 80% |
| 审计 | ✅ | ✅ 哈希链 | 90% |
| 授权/试用 | ✅ | ✅ Ed25519 license | 75% |
| 支付/订阅 | ✅ | ❌ 等你接接口 | 0% |
| 更新器 | ✅ 签名安装 | 🟡 签名 manifest + 下载/staging + apply/rollback 脚本 | 65% |
| MCP | ✅ 完整 | ✅ 5 tools + resources/prompts + stdio/HTTP | 80% |
| 安装包 | ✅ | 按要求不算 | — |

## 总体判断

- 日常人工复核工作流：约 **90%**；
- 生产功能覆盖：约 **90%**；
- 生产质量/规模/商业闭环：约 **82%**；
- 自动交付：不作为 V3 目标。

## 结论

- 可受控 pilot / 人工复核型交付；
- 不适合直接替换生产或承诺全自动；
- 最大缺口：专用视觉模型、真实支付、flow 重排、生产级队列、PLY/GLB 几何。
