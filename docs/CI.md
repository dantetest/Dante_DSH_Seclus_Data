# CI / 回归门禁

## 1. 单测

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python -m pytest -q

cd D:\DSH_DESKTOP_WORKSPACE\ZY_V3
python -m pytest -q
```

最低要求：

- V3_APP：全部通过；
- ZY_V3：全部通过，不允许因新增 locale 规则降低旧 corpus 的 strong/semantic recall。

## 2. 英文旧 corpus

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\ZY_V3
python tools\eval_corpus.py --gate all
```

必须：

```text
strong recall = 1.0
semantic recall = 1.0
clean fp_rate = 0
```

这防止新增 SG/HK/MY 规则把简中和英文规则打坏。

## 3. Intl corpus

公开语料目录：

```text
C:\Users\Dante\Desktop\05-数据与评测\SG_HK_MY_公开文档_2026-12-08
```

运行：

```powershell
python v3_eval.py eval_ci.jsonl
```

完整 redact/verify 用 `out/opt_audit/run_full.py`；大文件应输出
`delivery_status=review_required`，不能伪装成 verified。

## 4. 人工金标

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
python scripts\gold_eval.py gold\ --min-precision 0.98 --min-recall 0.90
```

当前 `gold/` 只有 schema 说明，没有伪造金标；没有人工标注时 CI 应失败。

## 5. 构建

```powershell
cd D:\DSH_DESKTOP_WORKSPACE\V3_APP
powershell -NoProfile -ExecutionPolicy Bypass -File packaging\build.ps1
python license\issue_update.py packaging\dist\V3_APP.zip <version>
```

## 一键 CI

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\ci_corpus.ps1
```

脚本依次执行：

- V3_APP 单测；
- ZY_V3 单测；
- 英文 corpus gate；
- intl corpus detection；
- gold eval（没有人工金标时失败，作为放行门禁）；
- 构建。

该脚本可被 Gitea Actions / Windows 任务计划 / 公司 CI runner 定时调用；
仓库本身不伪造 CI runner 配置。

## 外部基准

```powershell
python scripts\external_bench.py --tab-limit 100 --mypii-limit 1000 --json
```

TAB：MIT；MyPII-Bench：CC BY 4.0。仅评估，不进入安装包。详见 `docs\EXTERNAL_BENCHMARKS.md`。
