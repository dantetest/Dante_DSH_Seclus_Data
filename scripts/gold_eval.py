"""Human-gold evaluation harness for V3 detection.

Usage:
    python scripts/gold_eval.py gold/ --json
    python scripts/gold_eval.py gold/ --min-precision 0.98 --min-recall 0.90

This script never creates labels. An empty/missing gold set fails closed.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from zy_v3.detect import detect  # noqa: E402
from zy_v3.ingest import ingest  # noqa: E402


def norm(value: str) -> str:
    return "".join(str(value or "").split()).casefold()


def load_gold(path: Path) -> list[dict]:
    rows: list[dict] = []
    for p in sorted(path.glob("*.jsonl")):
        base = p.parent
        for lineno, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            row = json.loads(line)
            src = Path(row["file"])
            if not src.is_absolute():
                src = (base / src).resolve()
            rows.append({**row, "path": str(src), "source": f"{p.name}:{lineno}"})
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gold", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-precision", type=float, default=0.0)
    ap.add_argument("--min-recall", type=float, default=0.0)
    args = ap.parse_args(argv)

    rows = load_gold(args.gold)
    if not rows:
        print("gold: empty; refusing to evaluate", file=sys.stderr)
        return 2

    stats = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    missing_files = []
    for row in rows:
        src = Path(row["path"])
        if not src.is_file():
            missing_files.append(str(src))
            continue
        doc = ingest(str(src), locale=row.get("locale") or "zh-Hans")
        pred = {(e.etype, norm(e.value)) for e in detect(
            doc, locale=row.get("locale") or "zh-Hans") if e.value}
        expected = {(x["etype"], norm(x["value"])) for x in row.get("entities") or []}
        for etype in {x[0] for x in expected} | {x[0] for x in pred}:
            exp = {v for t, v in expected if t == etype}
            got = {v for t, v in pred if t == etype}
            stats[etype]["tp"] += len(exp & got)
            stats[etype]["fn"] += len(exp - got)
            stats[etype]["fp"] += len(got - exp)

    totals = {"tp": 0, "fp": 0, "fn": 0}
    for s in stats.values():
        for k in totals:
            totals[k] += s[k]
    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if totals["tp"] + totals["fp"] else 0.0
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if totals["tp"] + totals["fn"] else 0.0
    out = {
        "documents": len(rows),
        "missing_files": missing_files[:20],
        "totals": {**totals, "precision": round(precision, 4), "recall": round(recall, 4)},
        "by_type": {k: v for k, v in sorted(stats.items())},
    }
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"documents={out['documents']} tp={totals['tp']} fp={totals['fp']} fn={totals['fn']}")
        print(f"precision={precision:.4f} recall={recall:.4f}")
        for etype, s in sorted(stats.items()):
            print(f"  {etype}: tp={s['tp']} fp={s['fp']} fn={s['fn']}")

    ok = (not missing_files and precision >= args.min_precision
          and recall >= args.min_recall)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
