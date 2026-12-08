"""Curated organization dictionary regression."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from zy_v3.detect import detect  # noqa: E402
from zy_v3.ingest import ingest  # noqa: E402


def test_curated_org_is_detected_without_suffix_context(tmp_path: Path) -> None:
    p = tmp_path / "org.txt"
    p.write_text(
        "The clearing house is Hong Kong Securities Clearing Company Limited.\n"
        "The bank is DBS Bank Ltd.\n",
        encoding="utf-8",
    )
    entities = detect(ingest(str(p), locale="en-HK"), locale="en-HK")
    values = {e.value for e in entities if e.etype == "ORG"}
    assert "Hong Kong Securities Clearing Company Limited" in values
    assert "DBS Bank Ltd." in values
