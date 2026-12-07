"""Measure AI-export -> restore mapping coverage from the last full-corpus run."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "out"
B = "http://127.0.0.1:8771"
RESTORE_EXT = {".pdf", ".docx", ".xlsx", ".pptx", ".csv", ".txt", ".md",
               ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
SKIP_AUDIO = {".heic", ".zip", ".doc", ".xls"}


def load_rows():
    by_file = {}
    for line in (OUT / "full_corpus.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        by_file[row["file"]] = row
    return list(by_file.values())


def page_count(path: Path):
    if path.suffix.lower() != ".pdf":
        return 0
    try:
        import pypdfium2 as pdfium
        d = pdfium.PdfDocument(str(path))
        n = len(d)
        d.close()
        return n
    except Exception:
        return 0


def main():
    rows = load_rows()
    out = []
    for row in rows:
        v3 = row.get("v3") or {}
        jid = v3.get("job_id")
        path = Path(row["file"])
        suffix = path.suffix.lower()
        rec = {"file": row["file"], "fmt": suffix, "v3": v3.get("stage")}
        if not jid or v3.get("stage") != "ready" or suffix not in RESTORE_EXT:
            rec["status"] = "not_applicable"
            out.append(rec)
            continue
        n_pages = page_count(Path(r"C:\Users\Dante\Desktop\05-数据与评测\测试集\网络脱敏测试集_20261025") / row["file"])
        if suffix == ".pdf" and n_pages > 50:
            rec["status"] = "skipped_large_pdf"
            rec["pages"] = n_pages
            out.append(rec)
            continue
        t0 = time.perf_counter()
        try:
            ex = requests.post(B + f"/api/jobs/{jid}/export",
                               json={"mode": "ai"}, timeout=240)
            rec["export_status"] = ex.status_code
            exj = ex.json()
            ap = Path(str((exj.get("result") or {}).get("path") or ""))
            if not ap.is_file():
                rec["status"] = "ai_export_missing"
                out.append(rec)
                continue
            rid = requests.post(B + "/api/restore/upload",
                                data=ap.read_bytes(),
                                headers={"X-Filename": ap.name},
                                timeout=120).json()["restore_id"]
            rr = requests.post(B + "/api/restore/run",
                               json={"restore_id": rid, "job_id": jid},
                               timeout=240).json()
            rec["hits"] = (rr.get("counts") or {}).get("hits")
            rec["status"] = "ok" if rec["hits"] else "no_hits"
            rec["error"] = rr.get("error")
        except Exception as exc:  # noqa: BLE001
            rec["status"] = "error"
            rec["error"] = f"{type(exc).__name__}: {exc}"
        rec["sec"] = round(time.perf_counter() - t0, 2)
        out.append(rec)
        print(rec["file"], rec["status"], rec.get("hits"), rec.get("error"), flush=True)

    (OUT / "restore_mapping_bench.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("written", len(out))


if __name__ == "__main__":
    main()
