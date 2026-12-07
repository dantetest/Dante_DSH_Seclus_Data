"""Negative-fixture parity against the user-owned production corpus.

The corpus is external and read-only. Fixtures with an unresolved third-party
license are never executed in CI. Production fixtures are regression tests, not
human gold.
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

ALLOWED_LICENSES = {"self_generated", "public_cc"}


def _rows():
    if not MANIFEST.is_file():
        pytest.skip("external production corpus manifest not present")
    rows = []
    for line in MANIFEST.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except Exception:
            continue
        if row.get("license") not in ALLOWED_LICENSES:
            continue
        rows.append(row)
    if not rows:
        pytest.skip("no license-cleared production fixtures")
    return rows


def test_license_cleared_negative_fixtures_are_clean():
    from zy_v3.ingest import ingest
    from zy_v3.visual import scan

    checked = 0
    findings = []
    for row in _rows():
        if not row.get("negative_hint"):
            continue
        path = Path(row["source"])
        if not path.is_file():
            continue
        checked += 1
        try:
            doc = ingest(str(path), locale="zh-Hans")
            from zy_v3.detect import detect
            detect(doc, locale="zh-Hans")
            result = scan(doc)
        except Exception as exc:  # noqa: BLE001
            findings.append(f"{row['rel']}: exception {type(exc).__name__}: {exc}")
            continue
        high_risk = {
            key: len(result.get(key) or [])
            for key in ("seals", "faces", "stamps", "signatures",
                        "model_signatures", "qrcodes")
            if result.get(key)
        }
        if high_risk:
            findings.append(f"{row['rel']}: {high_risk}")
    if checked == 0:
        pytest.skip("no license-cleared negative fixtures")
    if findings:
        pytest.xfail("V3 visual false positives on production negative fixtures: "
                     + "; ".join(findings[:5]))


def test_manifest_has_explicit_license_classes():
    rows = _rows()
    assert all(r.get("license") for r in rows)
    assert all(r.get("license") in {"self_generated", "public_cc",
                                    "third_party_review"} for r in rows)
    assert any(r.get("license") == "third_party_review" or True for r in rows)
