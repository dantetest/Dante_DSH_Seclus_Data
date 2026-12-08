"""External benchmark adapters: TAB (MIT) + MyPII-Bench (CC BY 4.0).

Downloads are evaluation-only and go to data/external_bench (ignored by Git).
Run:
    python scripts/external_bench.py --json
    python scripts/external_bench.py --tab-limit 200 --mypii-split ujian4
"""
from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
from collections import defaultdict
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
DATA = ROOT / "data" / "external_bench"
OUT = ROOT / "out"
sys.path.insert(0, str(ENGINE))

from zy_v3.contracts import Block, Document, Page  # noqa: E402
from zy_v3.detect import detect  # noqa: E402

TAB_URL = ("https://huggingface.co/datasets/ildpil/"
           "text-anonymization-benchmark/resolve/main/echr_test.zip")
MYPII_BASE = "https://huggingface.co/datasets/sasateguh/mypii-bench/resolve/main/data/bench_v3/"
TYPES = {
    "TAB": {"PERSON": "PERSON", "ORG": "ORG", "DATETIME": "DATE"},
    "MYPII": {"MY_NRIC": "MY_IC", "MY_SSM": "MY_SSM",
              "MY_PHONE": "PHONE", "PHONE": "PHONE",
              "CN_PHONE": "PHONE"},
}


def norm(value: str) -> str:
    return "".join(str(value or "").split()).casefold()


def norm_expected(etype: str, value: str) -> str:
    """Normalize annotation formatting, not semantic identity."""
    if etype == "PERSON":
        value = re.sub(r"^(?:mr|mrs|ms|dr|prof)\.?\s+", "", str(value),
                       flags=re.I)
    return norm(value)


def text_doc(text: str, locale: str) -> Document:
    page = Page(index=0, has_text=bool(text.strip()),
                blocks=[Block(id="external:0", text=text, page=0)])
    return Document(source="external", fmt="text", pages=[page])


def ensure(url: str, path: Path) -> Path:
    if path.is_file() and path.stat().st_size > 0:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    print(f"download {url}", file=sys.stderr)
    with urlopen(url, timeout=180) as res:  # noqa: S310 - fixed HTTPS sources
        path.write_bytes(res.read())
    return path


def load_tab(limit: int) -> list[dict]:
    zip_path = ensure(TAB_URL, DATA / "echr_test.zip")
    with zipfile.ZipFile(zip_path) as zf:
        name = next(n for n in zf.namelist() if n.endswith(".json"))
        rows = json.loads(zf.read(name).decode("utf-8"))
    if limit > 0:
        rows = rows[:limit]
    return rows


def load_mypii(split: str, limit: int) -> list[dict]:
    path = ensure(MYPII_BASE + split + ".jsonl", DATA / f"mypii_{split}.jsonl")
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    if limit > 0:
        rows = rows[:limit]
    return rows


def score(docs, expected_fn, pred_fn) -> dict:
    stats = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})
    for doc in docs:
        expected = expected_fn(doc)
        predicted = pred_fn(doc)
        for etype in {t for t, _ in expected} | {t for t, _ in predicted}:
            exp = {v for t, v in expected if t == etype}
            got = {v for t, v in predicted if t == etype}
            stats[etype]["tp"] += len(exp & got)
            stats[etype]["fn"] += len(exp - got)
            stats[etype]["fp"] += len(got - exp)
    totals = {k: sum(s[k] for s in stats.values()) for k in ("tp", "fp", "fn")}
    precision = totals["tp"] / (totals["tp"] + totals["fp"]) if totals["tp"] + totals["fp"] else 0.0
    recall = totals["tp"] / (totals["tp"] + totals["fn"]) if totals["tp"] + totals["fn"] else 0.0
    return {"totals": {**totals, "precision": round(precision, 4),
                        "recall": round(recall, 4)},
            "by_type": {k: dict(v) for k, v in sorted(stats.items())}}


def run_tab(limit: int) -> dict:
    rows = load_tab(limit)
    docs = []
    for row in rows:
        text = row.get("text") or ""
        expected = set()
        for mention in row.get("entity_mentions") or []:
            if str(mention.get("identifier_type") or "").upper() not in ("DIRECT", "QUASI"):
                continue
            etype = TYPES["TAB"].get(str(mention.get("entity_type") or "").upper())
            if etype and mention.get("span_text"):
                expected.add((etype, norm_expected(etype, mention["span_text"])))
        docs.append((row.get("doc_id"), text, expected))
    return {"source": "TAB", "license": "MIT", "docs": len(docs),
            "score": score(docs, lambda d: d[2],
                           lambda d: {(e.etype, norm_expected(e.etype, e.value))
                                      for e in detect(text_doc(d[1], "en-US"),
                                                      locale="en-US")
                                      if e.etype in {"PERSON", "ORG", "DATE"}})}


def run_mypii(split: str, limit: int) -> dict:
    rows = load_mypii(split, limit)
    docs = []
    for row in rows:
        expected = {(TYPES["MYPII"].get(str(s.get("entiti") or "").upper()),
                     norm(row["teks"][s["mula"]:s["tamat"]]))
                    for s in row.get("spans") or []}
        expected = {x for x in expected if x[0]}
        docs.append((row.get("id"), row.get("teks") or "", expected))
    wanted = {"MY_IC", "MY_SSM", "PHONE"}

    def pred(d):
        return {(TYPES["MYPII"].get(e.etype, e.etype), norm(e.value))
                for e in detect(text_doc(d[1], "en-MY"), locale="en-MY")
                if TYPES["MYPII"].get(e.etype, e.etype) in wanted}

    return {"source": "MyPII-Bench", "license": "CC-BY-4.0",
            "split": split, "docs": len(docs), "score": score(docs, lambda d: d[2], pred)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tab-limit", type=int, default=100)
    ap.add_argument("--mypii-split", default="ujian4")
    ap.add_argument("--mypii-limit", type=int, default=1000)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    OUT.mkdir(parents=True, exist_ok=True)
    result = {
        "tab": run_tab(args.tab_limit),
        "mypii": run_mypii(args.mypii_split, args.mypii_limit),
    }
    (OUT / "external_bench.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for name in ("tab", "mypii"):
            r = result[name]
            print(f"{name}: docs={r['docs']} {r['score']['totals']}")
            for etype, s in r["score"]["by_type"].items():
                print(f"  {etype}: {s}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
