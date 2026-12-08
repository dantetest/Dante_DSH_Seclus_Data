# 人工金标 / Human gold

这里放人工标注的金标文件，不能从模型输出反推生成。

## 文件格式

每个 `.jsonl` 一行对应一份文档：

```json
{
  "file": "relative/or/absolute/path.pdf",
  "locale": "en-SG",
  "entities": [
    {"etype": "SG_UEN", "value": "199901152M"},
    {"etype": "PERSON", "value": "Peter Seah"}
  ]
}
```

规则：

- `file` 可以是相对本 JSONL 的路径；
- `value` 必须与检测器规范化后完全一致；
- 只标“应当被脱敏”的值，不标“看着像但不该遮”的负样本；
- 负样本单独放 `clean.jsonl`，`entities` 为空；
- 不允许用 V3 自己的输出填金标。

## 评测

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python scripts\gold_eval.py gold\ --json
```

输出：

```text
tp / fp / fn / precision / recall / f1
```

## 最低上线门槛

- 金标文档 ≥ 30 份；
- 每类高风险实体至少 5 个正例；
- 人工复核 precision ≥ 0.98；
- 不允许把“未标注”当作负样本。

当前仓库没有放伪造金标。需要业务方人工标注后再启用 CI 门槛。
