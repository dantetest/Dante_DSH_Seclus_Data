"""Regression for the Hong Kong Traditional Chinese rule pack."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from zy_v3.detect import detect  # noqa: E402
from zy_v3.ingest import ingest  # noqa: E402


def test_hk_traditional_ids_do_not_use_taiwan_pack(tmp_path: Path) -> None:
    p = tmp_path / "hk.txt"
    p.write_text(
        "香港身份證號碼：A123456(3)\n"
        "公司：香港示例有限公司\n"
        "電話：+852 2123 4567\n",
        encoding="utf-8",
    )
    entities = detect(ingest(str(p), locale="zh-HK"), locale="zh-HK")
    values = {(e.etype, e.value) for e in entities}
    assert ("HK_ID", "A123456(3)") in values
    assert ("ORG", "香港示例有限公司") in values
    assert any(e.etype == "PHONE" for e in entities)


def test_zh_hk_does_not_apply_taiwan_id_rule(tmp_path: Path) -> None:
    p = tmp_path / "hk2.txt"
    p.write_text("身分證字號：A123456789\n", encoding="utf-8")
    entities = detect(ingest(str(p), locale="zh-HK"), locale="zh-HK")
    assert all(e.etype != "TW_ID" for e in entities)


def test_hk_traditional_address_and_tax_labels(tmp_path: Path) -> None:
    p = tmp_path / "hk3.txt"
    p.write_text(
        "地址：香港中環皇后大道中99號中環中心12樓\n"
        "商業登記號碼：12345678-000\n"
        "稅務檔案號碼：91/123456\n",
        encoding="utf-8",
    )
    entities = detect(ingest(str(p), locale="zh-HK"), locale="zh-HK")
    values = {(e.etype, e.value) for e in entities}
    assert any(e.etype == "ADDRESS" for e in entities)
    assert ("HK_BRN", "12345678-000") in values
    assert any(e.etype == "HK_TAX_FILE" for e in entities)
