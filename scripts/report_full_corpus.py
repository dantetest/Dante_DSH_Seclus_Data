import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
raw_rows = [json.loads(line) for line in (ROOT / "out" / "full_corpus.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
by_file = {}
for row in raw_rows:
    prev = by_file.get(row["file"], {})
    if "restore" not in row and "restore" in prev:
        row["restore"] = prev["restore"]
    by_file[row["file"]] = row
rows = list(by_file.values())


def cat(f):
    return f.split("\\")[0]


def sec(r, side):
    return (r.get(side) or {}).get("sec")


lines = [
    "# 全量测试集 + 回流测试 — 2026-12-04", "",
    f"- 实际语料文件：{len(rows)}",
    "- 生产：http://127.0.0.1:8760/app / V3：http://127.0.0.1:8771/", "",
    "## 1. 总体状态", "",
    "| 结果 | 生产 | V3 |", "|---|---:|---:|",
]
for st in ("ready", "error", "failed"):
    lines.append(
        f"| {st} | {sum(1 for r in rows if (r.get('prod') or {}).get('stage') == st)} "
        f"| {sum(1 for r in rows if (r.get('v3') or {}).get('stage') == st)} |")

lines += ["", "## 2. V3 错误分布", "", "| 错误 | 数量 |", "|---|---:|"]
for k, v in collections.Counter(
        (r.get("v3") or {}).get("error") for r in rows
        if (r.get("v3") or {}).get("stage") == "error").most_common():
    lines.append(f"| `{k}` | {v} |")

lines += ["", "## 3. 各分类耗时", "",
          "| 分类 | 文件数 | 生产秒 | V3秒 | V3/生产 |", "|---|---:|---:|---:|---:|"]
for c in sorted({cat(r["file"]) for r in rows}):
    sub = [r for r in rows if cat(r["file"]) == c]
    ps = [sec(r, "prod") for r in sub if sec(r, "prod") is not None]
    vs = [sec(r, "v3") for r in sub if sec(r, "v3") is not None]
    psr = sum(ps) / max(1, len(ps))
    vsr = sum(vs) / max(1, len(vs))
    lines.append(f"| {c} | {len(sub)} | {sum(ps):.1f} | {sum(vs):.1f} | "
                 f"{vsr / psr if psr else 0:.2f}x |")

att = [r for r in rows if "restore" in r]
hit = [r for r in att if (r.get("restore") or {}).get("orig_hit")]
err = [r for r in att if (r.get("restore") or {}).get("error")]
lines += ["", "## 4. 回流结果", "", "| 指标 | 数量 |", "|---|---:|",
          f"| 尝试回流 | {len(att)} |",
          f"| orig 命中 | {len(hit)} |",
          f"| 失败/未命中 | {len(att) - len(hit)} |",
          "", "### 回流错误", "", "| 错误 | 数量 |", "|---|---:|"]
for k, v in collections.Counter(
        (r.get("restore") or {}).get("error") for r in err).most_common():
    lines.append(f"| `{k}` | {v} |")
lines += ["", "### 回流按格式", "", "| 格式 | 尝试 | 命中 |", "|---|---:|---:|"]
for ext in sorted({Path(r["file"]).suffix.lower() for r in att}):
    sub = [r for r in att if Path(r["file"]).suffix.lower() == ext]
    lines.append(f"| {ext} | {len(sub)} | "
                 f"{sum(1 for r in sub if (r.get('restore') or {}).get('orig_hit'))} |")

lines += ["", "## 5. 代表性大文件", "",
          "| 文件 | 生产秒 | V3秒 | V3状态 |", "|---|---:|---:|---|"]
for r in sorted(rows, key=lambda r: sec(r, "v3") or 0, reverse=True)[:12]:
    lines.append(f"| {r['file']} | {sec(r, 'prod') or 0:.1f} | "
                 f"{sec(r, 'v3') or 0:.1f} | {(r.get('v3') or {}).get('stage')} |")

lines += [
    "", "## 6. 主要问题", "",
    "- TIFF：T02–T05 在 V3 报 `corrupt_document`，生产 ready；V3 TIFF 读取器不兼容这批正射影像。",
    "- 图片：多份纯视觉图在 V3 报 `no_entities_but_text`/`coverage_insufficient`；视觉候选存在但无文本实体，被 fail-closed。",
    "- PDF 文本长文档：P04 V3 386s，生产 50.6s；P01 V3 140s，生产 89.9s。",
    "- 回流：AI export 对 PDF/Office/图片大量返回 `ai_output_missing`；只有 text/csv/xlsx 和 S02 等成功。",
    "- 证据/截图目录已从最终统计剔除；此报告只含 65 个实际语料文件。",
]

(ROOT / "out" / "FULL_CORPUS_20261204.md").write_text("\n".join(lines), encoding="utf-8")
print("\n".join(lines[:30]))
print("written")
