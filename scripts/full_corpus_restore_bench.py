"""Full test-set run: production vs V3 + AI-export -> restore round-trip."""
from __future__ import annotations

import json
import re
import time
import zipfile
from pathlib import Path

import requests

ROOT = Path(r"C:\Users\Dante\Desktop\05-数据与评测\测试集\网络脱敏测试集_20261025")
OUT = Path(__file__).resolve().parent.parent / "out"
OUT.mkdir(exist_ok=True)
PROD = "http://127.0.0.1:8760"
V3 = "http://127.0.0.1:8771"
EXCLUDE_DIRS = {"脱敏测试证据", "工作台截图", "pages", "_tools", "_download_raw"}
CORPUS_DIRS = {"01_pdf_text", "02_pdf_scan", "03_docx", "04_xlsx",
               "05_image", "06_tiff", "07_text_csv", "08_mesh", "09_edge_negative"}
RESTORE_EXT = {".pdf", ".docx", ".xlsx", ".pptx", ".csv", ".txt", ".md",
               ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def files():
    for p in sorted(ROOT.rglob("*")):
        if not p.is_file():
            continue
        try:
            rel = p.relative_to(ROOT)
        except ValueError:
            continue
        if any(part in EXCLUDE_DIRS for part in rel.parts):
            continue
        if rel.parts and rel.parts[0] in CORPUS_DIRS:
            yield p, rel


def upload_job(base, path):
    name = path.name
    t0 = time.perf_counter()
    up = requests.post(base + "/api/upload", data=path.read_bytes(),
                       headers={"X-Filename": name}, timeout=120).json()
    jid = requests.post(base + "/api/jobs", json={"upload_id": up["upload_id"]},
                        timeout=60).json()["job_id"]
    while time.perf_counter() - t0 < 420:
        s = requests.get(base + f"/api/jobs/{jid}", timeout=60).json()
        if s.get("stage") in ("ready", "error"):
            return s, round(time.perf_counter() - t0, 2)
        time.sleep(0.4)
    raise TimeoutError(jid)


def text_extract(path: Path) -> str:
    suf = path.suffix.lower()
    if suf in {".txt", ".csv", ".md"}:
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                return path.read_text(encoding=enc)
            except Exception:
                pass
    if suf in {".docx", ".xlsx", ".pptx"}:
        try:
            with zipfile.ZipFile(path) as z:
                return "\n".join(z.read(n).decode("utf-8", "ignore")
                                 for n in z.namelist()
                                 if n.endswith(".xml"))
        except Exception:
            return ""
    if suf == ".pdf":
        try:
            import pypdfium2 as pdfium
            d = pdfium.PdfDocument(str(path))
            t = "\n".join(d[i].get_textpage().get_text_range()
                          for i in range(len(d)))
            d.close()
            return t
        except Exception:
            return ""
    return ""


def ocr_text(path: Path) -> str:
    try:
        import pypdfium2 as pdfium
        from PIL import Image
        from zy_v3.ocr import ocr_image
        if path.suffix.lower() == ".pdf":
            d = pdfium.PdfDocument(str(path))
            out = []
            for i in range(min(len(d), 3)):
                img = d[i].render(scale=2).to_pil()
                out.extend(line.text for line in ocr_image(img, locale="zh-Hans"))
            d.close()
            return "\n".join(out)
        with Image.open(path) as im:
            return "\n".join(line.text for line in
                             ocr_image(im.convert("RGB"), locale="zh-Hans"))
    except Exception:
        return ""


def verify_restore(orig_path: Path, restored: bytes, pairs: list[dict]) -> dict:
    tmp = OUT / ("_restore_" + orig_path.name)
    tmp.write_bytes(restored)
    want = [str(p.get("orig") or "") for p in pairs if p.get("orig")]
    fake = [str(p.get("fake") or "") for p in pairs if p.get("fake")]
    text = text_extract(tmp)
    if not text.strip():
        text = ocr_text(tmp)
    hit = next((w for w in want if w and w in text), "")
    leak = next((f for f in fake if f and f in text), "")
    try:
        tmp.unlink()
    except OSError:
        pass
    return {"restored_bytes": len(restored), "orig_hit": bool(hit),
            "fake_leak": bool(leak), "sample": (hit or "")[:40]}


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--only-missing", action="store_true")
    ap.add_argument("--no-restore", action="store_true")
    args = ap.parse_args()
    rows = []
    done = set()
    if args.resume and (OUT / "full_corpus.jsonl").is_file():
        raw = (OUT / "full_corpus.jsonl").read_text(encoding="utf-8")
        dec = json.JSONDecoder()
        i = 0
        while i < len(raw):
            while i < len(raw) and raw[i].isspace():
                i += 1
            if i >= len(raw):
                break
            try:
                row, j = dec.raw_decode(raw, i)
                rows.append(row)
                done.add(row.get("file"))
                i = j
            except Exception:
                break
    for path, rel in files():
        rel_s = str(rel)
        if args.only_missing and rel_s in done:
            continue
        row = {"file": str(rel), "size": path.stat().st_size}
        for name, base in (("prod", PROD), ("v3", V3)):
            try:
                s, sec = upload_job(base, path)
                row[name] = {"sec": sec, "stage": s.get("stage"),
                             "counts": s.get("counts"), "error": s.get("error"),
                             "job_id": s.get("job_id")}
            except Exception as exc:  # noqa: BLE001
                row[name] = {"sec": None, "stage": "failed",
                             "error": f"{type(exc).__name__}: {exc}"}
        jid = (row.get("v3") or {}).get("job_id")
        fmt = path.suffix.lower()
        skip_restore = False
        if fmt == ".pdf":
            try:
                import pypdfium2 as pdfium
                d = pdfium.PdfDocument(str(path))
                if len(d) > 50:
                    skip_restore = True
                d.close()
            except Exception:
                pass
        if (not args.no_restore and jid and row["v3"].get("stage") == "ready"
                and fmt in RESTORE_EXT and not skip_restore):
            try:
                ex = requests.post(V3 + f"/api/jobs/{jid}/export",
                                   json={"mode": "ai"}, timeout=300).json()
                ai_path = Path(str(ex.get("path") or ""))
                if not ai_path.is_file():
                    raise RuntimeError("ai_export_missing")
                rid = requests.post(V3 + "/api/restore/upload",
                                    data=ai_path.read_bytes(),
                                    headers={"X-Filename": ai_path.name},
                                    timeout=120).json()["restore_id"]
                hdr = {"X-Filename": ai_path.name}
                rr = requests.post(V3 + "/api/restore/run",
                                   json={"restore_id": rid, "job_id": jid},
                                   timeout=300).json()
                if rr.get("error") or not rr.get("outputs"):
                    raise RuntimeError("restore_mapping_missing")
                url = (rr.get("outputs") or [{}])[0].get("url")
                restored = requests.get(V3 + url, timeout=120).content
                mp = Path(__file__).resolve().parent.parent / "data" / "mappings" / f"{jid}.json"
                pairs = json.loads(mp.read_text(encoding="utf-8")).get("replacements", [])
                row["restore"] = {"hits": rr.get("counts", {}).get("hits"),
                                  **verify_restore(path, restored, pairs)}
            except Exception as exc:  # noqa: BLE001
                row["restore"] = {"error": f"{type(exc).__name__}: {exc}"}
        elif skip_restore:
            row["restore"] = {"skipped": "large_pdf_over_50_pages"}
        rows.append(row)
        with open(OUT / "full_corpus.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(rel, row.get("prod", {}).get("stage"), row.get("v3", {}).get("stage"),
              row.get("restore", {}).get("orig_hit"), flush=True)
    (OUT / "full_corpus.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return rows


if __name__ == "__main__":
    main()
