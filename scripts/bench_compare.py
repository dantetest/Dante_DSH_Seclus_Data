"""Compare production (8760) and V3_APP (8771) on the same files."""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

ROOT = Path(r"C:\Users\Dante\Desktop\05-数据与评测\测试集\网络脱敏测试集_20261025")
OUT = Path(r"D:\DSH_DESKTOP_WORKSPACE\V3_APP\out\compare_bench.jsonl")
OUT.parent.mkdir(parents=True, exist_ok=True)
PROD = "http://127.0.0.1:8760"
V3 = "http://127.0.0.1:8771"

DOCS = [
    "03_docx/D02_labor_contract_sample_a.docx",
    "03_docx/D05_chinese_resume_template_01.docx",
    "03_docx/D07_labor_contract_sample_c.docx",
    "07_text_csv/C01_utf8_bom_multilevel_header.csv",
    "07_text_csv/C02_gbk_no_bom.csv",
    "04_xlsx/X01_lspta_public_hiring_list.xlsx",
    "04_xlsx/X03_cdpta_bulletin_list.xlsx",
    "05_image/IMG01_prc_id_card_front_sample.png",
    "05_image/IMG07_china_invoice_fapiao.jpg",
    "02_pdf_scan/S02_scan_id_card_copy.pdf",
    "08_mesh/M01_walt_head.obj",
    "08_mesh/M04_box.glb",
]


def run_one(base: str, path: Path) -> dict:
    t0 = time.perf_counter()
    try:
        up = requests.post(base + "/api/upload", data=path.read_bytes(),
                           headers={"X-Filename": path.name}, timeout=60).json()
        j = requests.post(base + "/api/jobs", json={"upload_id": up["upload_id"]},
                          timeout=30).json()
        jid = j["job_id"]
        deadline = time.time() + 180
        snap = {}
        while time.time() < deadline:
            snap = requests.get(f"{base}/api/jobs/{jid}", timeout=20).json()
            if str(snap.get("stage", "")).lower() in ("ready", "done", "error", "complete"):
                break
            time.sleep(0.5)
        ents = requests.get(f"{base}/api/jobs/{jid}/entities", timeout=30).json().get("entities", [])
        return {"ok": True, "job_id": jid, "sec": round(time.perf_counter() - t0, 2),
                "stage": snap.get("stage"), "error": snap.get("error"),
                "counts": snap.get("counts"), "entities": len(ents),
                "types": sorted({str(e.get("type")) for e in ents}),
                "pending": sum(1 for e in ents if e.get("status") == "pending"),
                "rejected": sum(1 for e in ents if e.get("status") == "rejected")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "sec": round(time.perf_counter() - t0, 2),
                "error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    rows = []
    if OUT.exists():
        OUT.unlink()
    for name in DOCS:
        path = ROOT / name
        if not path.is_file():
            continue
        print("===", name, flush=True)
        prod = run_one(PROD, path)
        v3 = run_one(V3, path)
        row = {"file": name, "size": path.stat().st_size,
               "production": prod, "v3": v3}
        rows.append(row)
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        print("prod", prod.get("sec"), prod.get("counts"), prod.get("error"),
              "| v3", v3.get("sec"), v3.get("counts"), v3.get("error"), flush=True)
    report = OUT.with_suffix(".md")
    lines = ["# 生产 vs V3_APP 对比", "", "| 文件 | 生产秒 | V3秒 | 生产targets | V3targets | 生产状态 | V3状态 |",
             "|---|---:|---:|---:|---:|---|---|"]
    for r in rows:
        p, v = r["production"], r["v3"]
        lines.append(f"| {r['file']} | {p.get('sec')} | {v.get('sec')} | "
                     f"{(p.get('counts') or {}).get('total')} | {v.get('counts', {}).get('total')} | "
                     f"{p.get('stage')} | {v.get('stage')} |")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("report", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
