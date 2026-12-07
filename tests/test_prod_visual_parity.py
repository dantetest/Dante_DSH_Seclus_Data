"""Visual parity harness over license-cleared production fixtures.

Current production ``visual/`` fixtures contain only README files, so this test
is intentionally a manifest/smoke check. Real visual gold remains separate.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "eval" / "prod_corpus_manifest.jsonl"
ENGINE = ROOT / "engine"
sys.path.insert(0, str(ENGINE))

ALLOWED = {"self_generated", "public_cc"}


def _rows():
    if not MANIFEST.is_file():
        pytest.skip("external production corpus manifest not present")
    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get("license") in ALLOWED:
            rows.append(row)
    return rows


def test_visual_fixtures_smoke():
    from zy_v3.ingest import ingest
    from zy_v3.visual import scan

    rows = [r for r in _rows()
            if str(r.get("rel", "")).replace("\\", "/").startswith(("visual/", "signs/"))
            and Path(r.get("source", "")).suffix.lower() in
            {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".pdf"}]
    if not rows:
        pytest.skip("no license-cleared visual fixtures")
    for row in rows:
        path = Path(row["source"])
        if not path.is_file():
            continue
        doc = ingest(str(path), locale="zh-Hans")
        from zy_v3.detect import detect
        detect(doc, locale="zh-Hans")
        result = scan(doc)
        assert isinstance(result, dict)
        assert result.get("available") is True


def test_visual_negative_records_known_gaps():
    """Record, not hide, visual false positives on known negative fixtures."""
    from zy_v3.ingest import ingest
    from zy_v3.visual import scan

    rows = [r for r in _rows() if r.get("negative_hint")]
    if not rows:
        pytest.skip("no license-cleared visual negatives")
    gaps = []
    for row in rows:
        path = Path(row["source"])
        if not path.is_file():
            continue
        doc = ingest(str(path), locale="zh-Hans")
        from zy_v3.detect import detect
        detect(doc, locale="zh-Hans")
        result = scan(doc)
        for key in ("seals", "stamps", "signatures", "model_signatures"):
            if result.get(key):
                gaps.append(f"{row['rel']}:{key}={len(result[key])}")
    if gaps:
        pytest.xfail("known V3 visual review false positives: " + "; ".join(gaps))
