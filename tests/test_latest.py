# -*- coding: utf-8 -*-
"""latest.json 生成/校验脚本与下载页静态兜底的一致性测试。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "scripts",):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
import check_latest  # noqa: E402
import make_latest  # noqa: E402


def _write_artifacts(folder: Path, version: str) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = {}
    for i, (key, (name_tpl, _url_tpl)) in enumerate(check_latest.ASSET_SPECS.items()):
        path = folder / name_tpl.format(version=version)
        path.write_bytes(f"artifact-{key}-{version}-".encode() + b"x" * (1500 + i))
        out[key] = path
    return out


def _html(manifest: dict, zh: bool = False) -> str:
    lines = [f"<span>v{manifest['version']}</span>"]
    for key, (_name_tpl, _url_tpl) in check_latest.ASSET_SPECS.items():
        asset = manifest["assets"][key]
        mb = check_latest.mib_round(asset["size"])
        lines += [
            asset["name"],
            f"<code>{asset['sha256']}</code>",
            f"<b>{mb} MB</b>",
            f'<a href="{asset["url"]}">download</a>',
        ]
    lines.append("fetch('/updates/latest.json', {cache: 'no-store'})")
    return "\n".join(lines)


def _setup(tmp_path: Path, version: str = "9.9.9"):
    arts = _write_artifacts(tmp_path / "artifacts", version)
    manifest = make_latest.build_manifest(version, "test notes", arts,
                                          published_at="2026-12-14T23:00:00+08:00")
    mp = tmp_path / "latest.json"
    mp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    en = tmp_path / "en-download.html"
    zh = tmp_path / "zh-download.html"
    en.write_text(_html(manifest), encoding="utf-8")
    zh.write_text(_html(manifest, zh=True), encoding="utf-8")
    return arts, manifest, mp, en, zh


def test_build_and_validate_ok(tmp_path):
    arts, manifest, mp, en, zh = _setup(tmp_path)
    assert manifest["tag"] == "v9.9.9"
    assert set(manifest["assets"]) == set(check_latest.ASSET_SPECS)
    # 包与 latest.json 同目录：/updates/<文件名>
    assert manifest["assets"]["windows_portable"]["url"] == \
        "/updates/Seclus_Data-9.9.9-win64-portable.zip"
    assert manifest["assets"]["macos_arm64"]["url"] == "/updates/Seclus_Data-9.9.9-arm64.dmg"
    errs = check_latest.validate(mp, [en, zh], artifacts_dir=tmp_path / "artifacts",
                                 expected_version="9.9.9")
    assert errs == []


def test_old_dl_urls_rejected(tmp_path):
    """旧 /dl/* 拆分目录方案必须被校验拒绝（回归：latest.json 与包必须同目录 /updates/）。"""
    arts, manifest, mp, en, zh = _setup(tmp_path)
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["assets"]["windows_portable"]["url"] = "/dl/portable"
    mp.write_text(json.dumps(m), encoding="utf-8")
    errs = check_latest.validate(mp, [en, zh], expected_version="9.9.9")
    assert any("windows_portable" in e and "/updates/" in e for e in errs), errs

    # 下载页仍写旧 /dl/ 链接也必须报错
    bad = tmp_path / "old-dl.html"
    bad.write_text(en.read_text(encoding="utf-8").replace(
        'href="/updates/Seclus_Data-9.9.9-win64-portable.zip"', 'href="/dl/portable"'), encoding="utf-8")
    errs = check_latest.validate(mp, [bad], expected_version="9.9.9")
    assert any("/dl/" in e for e in errs), errs


def test_validate_rejects_stale_html_and_artifacts(tmp_path):
    arts, manifest, mp, en, zh = _setup(tmp_path)
    # 1) 页面 SHA 不一致
    bad_en = tmp_path / "bad-en.html"
    bad_en.write_text(en.read_text(encoding="utf-8").replace(
        manifest["assets"]["macos_arm64"]["sha256"], "0" * 64), encoding="utf-8")
    errs = check_latest.validate(mp, [bad_en], expected_version="9.9.9")
    assert any("SHA-256" in e for e in errs), errs

    # 2) 页面缺链接 / 未引用 latest.json
    bad_html = tmp_path / "bad2.html"
    bad_html.write_text(en.read_text(encoding="utf-8").replace(
        'href="/updates/Seclus_Data-9.9.9-x64.dmg"', 'href="#"')
        .replace("/updates/latest.json", "/other.json"), encoding="utf-8")
    errs = check_latest.validate(mp, [bad_html], expected_version="9.9.9")
    assert any("下载链接" in e for e in errs), errs
    assert any("latest.json" in e for e in errs), errs

    # 3) 产物被改：size/sha 不符
    arts["windows_portable"].write_bytes(b"changed")
    errs = check_latest.validate(mp, [en, zh], artifacts_dir=tmp_path / "artifacts",
                                 expected_version="9.9.9")
    assert any("windows_portable" in e and "size" in e for e in errs), errs
    assert any("windows_portable" in e and "sha256" in e for e in errs), errs


def test_validate_rejects_bad_manifest(tmp_path):
    arts, manifest, mp, en, zh = _setup(tmp_path)
    # 跨平台：Windows 资产写成 macOS DMG
    m = json.loads(mp.read_text(encoding="utf-8"))
    m["assets"]["windows_portable"]["name"] = "Seclus_Data-9.9.9-macos-arm64.zip"
    mp.write_text(json.dumps(m), encoding="utf-8")
    errs = check_latest.validate(mp, [en, zh], expected_version="9.9.9")
    assert any("跨平台" in e for e in errs) or any("windows_portable" in e and "name" in e for e in errs), errs

    # 版本不符
    m = json.loads(json.dumps(manifest))
    m["version"] = "9.9.8"
    mp.write_text(json.dumps(m), encoding="utf-8")
    errs = check_latest.validate(mp, [en, zh], expected_version="9.9.9")
    assert any("VERSION" in e or "version" in e for e in errs), errs


def test_make_latest_rejects_wrong_version_filename(tmp_path):
    arts = _write_artifacts(tmp_path / "a", "9.9.9")
    arts["macos_arm64"] = arts["macos_arm64"].rename(tmp_path / "a" / "Seclus_Data-9.9.8-arm64.dmg")
    with pytest.raises(ValueError):
        make_latest.build_manifest("9.9.9", "notes", arts)


def test_latest_json_is_decoupled_from_git_and_lives_with_packages():
    """部署解耦回归：latest.json 不进 git、不在 app/web；与 4 个包同目录 updates/。"""
    assert not (ROOT / "app" / "web" / "updates" / "latest.json").exists(), \
        "latest.json 不应再放进 app/web（否则 git pull 会先改清单、包没上传就 404）"
    gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert any(line.strip() in ("updates/", "/updates/") for line in gitignore), \
        "根目录 updates/ 必须在 .gitignore 中（与 latest.json/离线包一起由部署上传）"
    # 本机若已 staging updates/（4 个包 + latest.json），则校验清单与下载页一致
    if (ROOT / "updates" / "latest.json").is_file():
        errs = check_latest.validate()
        assert errs == [], "\n".join(errs)
