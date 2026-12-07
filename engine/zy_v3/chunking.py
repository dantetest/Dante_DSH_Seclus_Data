"""Page-range chunking + checkpoint/resume for long PDFs.

Long documents are split into page chunks, each chunk is fully processed, and
all chunk outputs are merged back in order. If any chunk fails, the merged
output is not emitted. Chunked output is always review-required because
cross-page context can be lost at chunk boundaries.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .contracts import ProcessResult

CHUNK_PAGES_ENV = "ZY_V3_CHUNK_PAGES"
_INNER_ENV = "_ZY_V3_CHUNK_INNER"


def _chunk_pages() -> int:
    try:
        return max(0, int(os.environ.get(CHUNK_PAGES_ENV, "0") or 0))
    except ValueError:
        return 0


def _source_tag(path: Path) -> str:
    h = hashlib.sha1()
    h.update(str(path).encode("utf-8", "ignore"))
    h.update(str(path.stat().st_size).encode())
    with path.open("rb") as fh:
        h.update(fh.read(1024 * 1024))
    return h.hexdigest()[:16]


def _page_count(path: Path) -> int:
    from pypdf import PdfReader
    with path.open("rb") as fh:
        return len(PdfReader(fh).pages)


def _split(path: Path, work: Path, size: int, overlap: int = 1) -> list[dict]:
    from pypdf import PdfReader, PdfWriter
    reader = PdfReader(str(path))
    total = len(reader.pages)
    overlap = max(0, min(overlap, size - 1))
    parts = []
    start = 0
    while start < total:
        end = min(total, start + size)
        last = end >= total
        # Trailing overlap pages are context only; merge unique pages once.
        keep_end = end if last else max(start + 1, end - overlap)
        part_src = work / "source" / f"part_{start:05d}_{end:05d}.pdf"
        part_out = work / "out" / f"part_{start:05d}_{end:05d}.pdf"
        part_src.parent.mkdir(parents=True, exist_ok=True)
        part_out.parent.mkdir(parents=True, exist_ok=True)
        if not part_src.is_file():
            writer = PdfWriter()
            for idx in range(start, end):
                writer.add_page(reader.pages[idx])
            with part_src.open("wb") as fh:
                writer.write(fh)
        parts.append({"start": start, "end": end, "keep_end": keep_end,
                      "source": str(part_src), "output": str(part_out)})
        if last:
            break
        start = end - overlap
    return parts


def _merge(parts: list[dict], output: Path) -> int:
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    for part in parts:
        keep_end = int(part.get("keep_end", part["end"]))
        keep = max(0, keep_end - int(part["start"]))
        with open(part["output"], "rb") as fh:
            reader = PdfReader(fh)
            for page in reader.pages[:keep]:
                writer.add_page(page)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("wb") as fh:
        writer.write(fh)
    return len(writer.pages)


def process_pdf_chunked(source: str, output: str, *, mode: str,
                        profile: str, locale: str,
                        pack_ids: list[str] | None,
                        allow_empty: bool,
                        verification: str) -> ProcessResult | None:
    """Return a result for long PDFs, or None when chunking is not applicable."""
    if os.environ.get(_INNER_ENV):
        return None
    size = _chunk_pages()
    if size <= 0:
        return None
    src, out = Path(source), Path(output)
    if src.suffix.lower() != ".pdf":
        return None
    try:
        total = _page_count(src)
    except Exception:
        return None
    if total <= size:
        return None

    try:
        overlap = max(0, int(os.environ.get("ZY_V3_CHUNK_OVERLAP", "1") or 1))
    except ValueError:
        overlap = 1
    work = out.parent / ".zy_chunks" / f"{src.stem[:40]}-{_source_tag(src)}"
    work.mkdir(parents=True, exist_ok=True)
    state_path = work / "state.json"
    try:
        parts = _split(src, work, size, overlap)
    except Exception as exc:  # noqa: BLE001
        return None  # fall back to whole-document path
    state = {"source": str(src), "total_pages": total, "chunk_pages": size,
             "chunk_overlap": overlap, "parts": []}
    if state_path.is_file():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}
    if (state.get("chunk_pages") != size
            or state.get("chunk_overlap") != overlap):
        state = {"source": str(src), "total_pages": total,
                 "chunk_pages": size, "chunk_overlap": overlap,
                 "parts": []}
        import shutil
        shutil.rmtree(work / "out", ignore_errors=True)

    from .pipeline import process as _process_one
    previous = {p["start"]: p for p in state.get("parts", [])}
    records: list[dict] = []
    all_ok = True
    for part in parts:
        old = previous.get(part["start"], {})
        part_out = Path(part["output"])
        if old.get("ok") and part_out.is_file():
            records.append(old)
            continue
        old_env = os.environ.get(_INNER_ENV)
        os.environ[_INNER_ENV] = "1"
        try:
            result = _process_one(part["source"], part["output"], mode=mode,
                                  profile=profile, locale=locale,
                                  pack_ids=pack_ids, allow_empty=allow_empty,
                                  verification=verification)
        finally:
            if old_env is None:
                os.environ.pop(_INNER_ENV, None)
            else:
                os.environ[_INNER_ENV] = old_env
        record = {"start": part["start"], "end": part["end"],
                  "ok": bool(result.ok), "reasons": list(result.reasons),
                  "warnings": list(result.warnings),
                  "targets": len(result.targets or []),
                  "review_required": bool((result.metadata or {}).get("review_required")),
                  "delivery_status": (result.metadata or {}).get("delivery_status"),
                  "output": part["output"]}
        record["keep_end"] = part.get("keep_end", part["end"])
        records.append(record)
        all_ok = all_ok and record["ok"]
        state["parts"] = records
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2),
                              encoding="utf-8")

    res = ProcessResult(ok=False, source=str(src), output=str(out))
    res.metadata["chunking"] = {
        "enabled": True, "chunk_pages": size, "chunk_overlap": overlap,
        "total_pages": total,
        "parts": records, "checkpoint": str(state_path),
        "cross_page_context": "review_required",
    }
    if not all_ok:
        res.reasons = ["chunk_failed"]
        failed = [r for r in records if not r["ok"]]
        res.warnings = [f"chunk failed: pages {r['start']}..{r['end']}: "
                        f"{','.join(r['reasons'])}" for r in failed]
        res.metadata["delivery_status"] = "refused"
        res.metadata["delivery_ready"] = False
        return res

    try:
        pages = _merge(records, out)
    except Exception as exc:  # noqa: BLE001
        res.reasons = ["chunk_merge_failed"]
        res.warnings = [f"{type(exc).__name__}: {exc}"]
        res.metadata["delivery_status"] = "refused"
        return res

    res.ok = True
    res.metadata.update({
        "delivery_status": "review_required",
        "delivery_ready": False,
        "review_required": True,
        "merged_pages": pages,
        "assurance": "detected_targets_absent_manual_review",
        "guarantee": "no_full_pii_absence_claim",
    })
    res.warnings.append(
        "long PDF processed in page chunks; cross-page context requires review")
    return res
