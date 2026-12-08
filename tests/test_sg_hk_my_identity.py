"""Regression tests for SG/HK/MY identity rules added during the 2026-12 corpus pass."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))

from zy_v3.detect import detect, validators
from zy_v3.detect.form import detect_form
from zy_v3.ingest import ingest


def _doc(tmp_path: Path, text: str, locale: str):
    p = tmp_path / "probe.txt"
    p.write_text(text, encoding="utf-8")
    return ingest(str(p), locale=locale)


def test_sg_nric_fin_checksum() -> None:
    assert validators.validate("sg_nric", "S1234567D")
    assert validators.validate("sg_nric", "T1234567J")
    assert validators.validate("sg_nric", "M1234567K")
    assert not validators.validate("sg_nric", "S1234567A")


def test_hk_id_checksum() -> None:
    assert validators.validate("hk_id", "A123456(3)")
    assert validators.validate("hk_id", "AB123456(9)")
    assert not validators.validate("hk_id", "A123456(4)")


def test_my_ic_format() -> None:
    assert validators.validate("my_ic", "900101-14-5678")
    assert validators.validate("my_ic", "461004-64-4094")
    assert not validators.validate("my_ic", "901301-14-5678")


def test_sg_detect_ids(tmp_path: Path) -> None:
    doc = _doc(tmp_path, (
        "Company Registration No.: 199901152M\n"
        "NRIC: S1234567D\n"
        "GST Reg No.: M21234567\n"
    ), "en-SG")
    values = {e.value for e in detect(doc, locale="en-SG")}
    assert "199901152M" in values
    assert "S1234567D" in values
    assert "M21234567" in values


def test_hk_detect_ids(tmp_path: Path) -> None:
    doc = _doc(tmp_path, (
        "HKID: A123456(3)\n"
        "Business Registration No.: 12345678\n"
    ), "en-HK")
    values = {e.value for e in detect(doc, locale="en-HK")}
    assert "A123456(3)" in values
    assert "12345678" in values


def test_my_detect_ids(tmp_path: Path) -> None:
    doc = _doc(tmp_path, (
        "NRIC: 900101-14-5678\n"
        "Company No.: 202301234567\n"
        "TIN: C2584563200\n"
    ), "en-MY")
    values = {e.value for e in detect(doc, locale="en-MY")}
    assert "900101-14-5678" in values
    assert "202301234567" in values
    assert "C2584563200" in values


def test_locale_does_not_cross_apply(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "HKID: A123456(3)\n", "en-SG")
    values = {e.value for e in detect(doc, locale="en-SG")}
    assert "A123456(3)" not in values


def test_annual_report_is_not_a_form(tmp_path: Path) -> None:
    text = "Annual Report 2025\n" + "\n".join(
        f"Name: Item {i}\nCountry: Singapore\nEmail: x{i}@example.com" for i in range(20))
    doc = _doc(tmp_path, text, "en-SG")
    _entities, _fields, _labels, form_like, _warnings = detect_form(doc)
    assert form_like is False


# ── precision guards added after the first SG/HK/MY pass ──────────────────

def test_person_name_rejects_bare_surname() -> None:
    assert not validators.validate("person_name", "Carlson")
    assert not validators.validate("person_name", "Chan")
    assert validators.validate("person_name", "Peter Seah")


def test_org_name_rejects_generic_legal_headings() -> None:
    for phrase in ("Transferor Company", "Revenue Company",
                   "Another Company", "Ultimate Holding Company",
                   "Clearing Company", "Bond Connect Company",
                   "Licensed Company", "Joint Company", "Co. Ltd."):
        assert not validators.validate("org_name", phrase), phrase
    assert validators.validate("org_name", "Hong Kong Securities Clearing Company Limited")


def test_zh_org_rejects_sentence_fragments() -> None:
    for phrase in ("透過BTP公司", "如果客戶尚未註冊BTP公司",
                   "是由客戶所委任的税務代表或", "將客戶連結到TRP公司"):
        assert not validators.validate("org_name_zh", phrase), phrase
    assert validators.validate("org_name_zh", "中華人民共和國香港特別行政區政府")


def test_us_ssn_does_not_run_in_my_locale(tmp_path: Path) -> None:
    doc = _doc(tmp_path, "Citation 349-06-2022 and 444-10-2023\n", "en-MY")
    entities = detect(doc, locale="en-MY")
    assert all(e.etype != "US_SSN" for e in entities)
