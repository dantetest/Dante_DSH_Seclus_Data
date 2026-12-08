# 外部基准：TAB + MyPII-Bench

这两个数据集只用于外部回归和基线，不进入安装包，也不替代业务方人工金标。

## TAB

- 来源：[TAB dataset card](https://huggingface.co/datasets/ildpil/text-anonymization-benchmark)
- 原始仓库：[NorskRegnesentral/text-anonymisation-benchmark](https://github.com/NorskRegnesentral/text-anonymisation-benchmark)
- 许可：MIT
- 内容：1,268 份英文 ECtHR 判决，人工标注 person/org/date/code 等实体，并标注 `DIRECT` / `QUASI` / `NO_MASK`。
- 映射：`PERSON -> PERSON`、`ORG -> ORG`、`DATETIME -> DATE`；只把 `DIRECT/QUASI` 作为应遮目标，`NO_MASK` 误遮计 FP。
- 当前本地测试只跑前 100 份，避免 CI 时间过长。

## MyPII-Bench

- 来源：[MyPII-Bench](https://huggingface.co/datasets/sasateguh/mypii-bench)
- 许可：CC BY 4.0（数据），代码 MIT
- 内容：12,000 份马来西亚合成文档，马来语/英语/Manglish，精确 span：
  - `MY_NRIC`
  - `MY_SSM`
  - `MY_PHONE`
- 包含 hard negatives：无效 IC、发票号、订单号、断行 OCR 等。
- 映射：`MY_NRIC -> MY_IC`、`MY_SSM -> MY_SSM`、`MY_PHONE -> PHONE`。

## 运行

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python scripts\external_bench.py --tab-limit 100 --mypii-limit 1000 --json
```

下载内容放在 `data/external_bench/`，已被 Git 忽略。

## 当前基线

本轮结果：

```text
TAB (100 docs):
  PERSON precision=0.8878 recall=0.0293
  ORG    precision=0       recall=0
  DATE   precision=0       recall=0

MyPII-Bench ujian4 (1000 docs):
  overall precision=0.8545 recall=0.2721
  MY_IC  tp=58  fp=0  fn=174
  MY_SSM tp=25  fp=0  fn=112
  PHONE  tp=105 fp=32 fn=217
```

## 解释边界

这组数字**不能直接当成产品精度**：

1. TAB 是自由文本法律判决，V3 当前主要依赖标签锚点/后缀规则，不是完整英文 NER；
2. MyPII-Bench 含大量 hard forms（OCR 错字、断行、无标签数字），本来就难；
3. 评测使用规范化值匹配，不是字符 span 完全重叠；
4. 这些样本分布与 SG/HK/MY 真实合同、税表、年报不同；
5. 仍需要 20–30 份业务方真实文档的人工金标作为最终放行门槛。

## 收敛结论

- 外部数据可以持续跑，用于防止规则回归；
- 不能把它们当成“生产质量证明”；
- 不应继续靠加正则把 TAB/MyPII 分数刷高；
- 下一阶段应优先做真实业务金标和本地版式，而不是追求通用 NER 召回。
