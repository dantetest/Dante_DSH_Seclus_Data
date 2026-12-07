"""视觉/像素复检：扫描件与图片是否真的重写了。

- PDF（仅 OCR 文档）：遍历源/成品所有 image XObject，若成品存在与源图 SHA-256
  相同的图像 → `visual_leak`（说明只是覆盖，没有重写）。
- 图片：源/成品文件 SHA-256 相同 → `visual_leak`。
"""
from __future__ import annotations

import hashlib
from pathlib import Path


def _walk_images(pdf, res, depth=0, acc=None, seen=None):
    if acc is None:
        acc = set()
    if seen is None:
        seen = set()
    if res is None or depth > 6:
        return acc
    try:
        xo = res.XObject
    except Exception:
        return acc
    for key in xo.keys():
        obj = xo[key]
        ident = id(obj)
        if ident in seen:
            continue
        seen.add(ident)
        subtype = str(obj.get("/Subtype", ""))
        if subtype == "/Image":
            try:
                acc.add(hashlib.sha256(obj.read_raw_bytes()).hexdigest())
            except Exception:
                pass
        elif subtype == "/Form":
            _walk_images(pdf, obj.get("/Resources"), depth + 1, acc, seen)
    return acc


def pdf_image_hashes(path: str) -> set[str]:
    import pikepdf
    hashes: set[str] = set()
    try:
        with pikepdf.open(path) as pdf:
            for page in pdf.pages:
                _walk_images(pdf, page.Resources, 0, hashes, set())
    except Exception:
        return hashes
    return hashes


def check_pdf(source: str, output: str) -> tuple[list[str], dict]:
    src = pdf_image_hashes(source)
    out = pdf_image_hashes(output)
    shared = src & out
    details = {"source_images": len(src), "output_images": len(out),
               "shared": len(shared)}
    return (["visual_leak"] if shared else []), details


def check_image(source: str, output: str) -> tuple[list[str], dict]:
    def sha(path: str) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    same = sha(source) == sha(output)
    return (["visual_leak"] if same else []), {"same_file": same}


def check(source: str, output: str, fmt: str,
          *, include_pdf: bool = False) -> tuple[list[str], dict]:
    fmt = (fmt or "").lower()
    if fmt in ("image", "tiff"):
        return check_image(source, output)
    if fmt == "pdf" and include_pdf:
        return check_pdf(source, output)
    return [], {"visual": "skipped"}
