"""Persistent batch worker: warm OCR/rule engines and process a JSONL queue.

Design:
- one long-lived process -> RapidOCR/ONNX and rule engine are loaded once;
- stdin/stdout JSONL `--serve` mode for a local daemon/job queue;
- `--input jobs.jsonl` one-shot mode for CI/production batches;
- never prints entity values or source file names; only hashed ids/counts/reasons.

Job schema:
    {"id":"case-001","source":"C:\\path\\in.pdf","output":"out\\case-001.pdf",
     "mode":"human","profile":"baseline","locale":"en-US","verification":"full"}

The worker is local-only. It has no network/cloud calls and no new dependency.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zy_v3 import detect as detect_mod  # noqa: E402
from zy_v3 import ocr as ocr_mod  # noqa: E402


def _safe_id(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def warmup(*, locale: str = "en-US") -> None:
    """Load shared engines once for the lifetime of this process."""
    detect_mod.warmup()
    ocr_mod.warmup(locale)


def _payload(job: dict, *, root_out: Path, started: float) -> dict:
    from zy_v3.pipeline import process

    source = str(job["source"])
    job_id = str(job.get("id") or _safe_id(source))
    output = job.get("output")
    if not output:
        suffix = Path(source).suffix.lower()
        output = str(root_out / f"{job_id}{suffix}")
    Path(output).parent.mkdir(parents=True, exist_ok=True)

    result = process(
        source, output,
        mode=str(job.get("mode") or "human"),
        profile=str(job.get("profile") or "baseline"),
        locale=str(job.get("locale") or "en-US"),
        allow_empty=bool(job.get("allow_empty", False)),
        verification=job.get("verification"),
    )
    metadata = result.metadata or {}
    coverage = metadata.get("coverage") or {}
    return {
        "id": job_id,
        "ok": bool(result.ok),
        "reasons": list(result.reasons or []),
        "review_required": bool(metadata.get("review_required")),
        "targets": len(result.targets or []),
        "entities": len(result.entities or []),
        "pages": coverage.get("pages"),
        "chars": coverage.get("char_count"),
        "elapsed_s": round(time.perf_counter() - started, 3),
        "output_written": Path(output).is_file(),
        "verification": metadata.get("checks", {}).get("verification"),
    }


def run_jobs(jobs: list[dict], *, out_root: str | Path = "out/batch") -> list[dict]:
    """One-shot batch in a single process (warm engines reused across jobs)."""
    root = Path(out_root)
    root.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    for job in jobs:
        started = time.perf_counter()
        try:
            rows.append(_payload(job, root_out=root, started=started))
        except Exception as exc:  # noqa: BLE001
            rows.append({
                "id": str(job.get("id") or _safe_id(str(job.get("source", "")))),
                "ok": False,
                "reasons": ["batch_exception"],
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.perf_counter() - started, 3),
            })
    return rows


def serve(*, out_root: str | Path = "out/batch") -> int:
    """Persistent JSONL worker: one request per stdin line, one result per line."""
    root = Path(out_root)
    root.mkdir(parents=True, exist_ok=True)
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        started = time.perf_counter()
        try:
            job = json.loads(line)
            if not job.get("source"):
                raise ValueError("job.source is required")
            row = _payload(job, root_out=root, started=started)
        except Exception as exc:  # noqa: BLE001
            row = {
                "id": _safe_id(line),
                "ok": False,
                "reasons": ["batch_exception"],
                "error": f"{type(exc).__name__}: {exc}",
                "elapsed_s": round(time.perf_counter() - started, 3),
            }
        print(json.dumps(row, ensure_ascii=False), flush=True)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", help="jobs.jsonl; omit for stdin serve mode")
    parser.add_argument("--out-root", default="out/batch")
    parser.add_argument("--warmup", action="store_true",
                        help="load OCR/rule engines before serving")
    parser.add_argument("--locale", default="en-US")
    args = parser.parse_args(argv)

    if args.warmup:
        warmup(locale=args.locale)
    if not args.input:
        return serve(out_root=args.out_root)

    jobs = [json.loads(line) for line in Path(args.input).read_text(
        encoding="utf-8-sig").splitlines() if line.strip()]
    rows = run_jobs(jobs, out_root=args.out_root)
    summary_path = Path(args.out_root) / "batch_results.json"
    summary_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2),
                            encoding="utf-8")
    ok = sum(1 for row in rows if row.get("ok"))
    total = sum(float(row.get("elapsed_s") or 0) for row in rows)
    print(f"{ok}/{len(rows)} ok, total={total:.2f}s -> {summary_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
