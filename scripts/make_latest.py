# -*- coding: utf-8 -*-
"""生成 /updates/latest.json（V3 客户端自动更新清单）。

目录约定（与国内版 sd 一致）：`latest.json` 与 4 个离线包放在同一个 `updates/` 目录，**不进 git**；
部署时先传 4 个包、最后传 latest.json。交付目录 `V3_安装包_v<ver>_<date>/` 即 `updates/` 的内容。

用法：
    python scripts/make_latest.py --artifacts-dir "../V3_安装包_v3.1.3_2026-12-14" \
        --notes "..." --copy-to "../V3_安装包_v3.1.3_2026-12-14"

    # 或逐个指定产物
    python scripts/make_latest.py --win-setup ... --win-portable ... --mac-arm64 ... --mac-x64 ...

输出：updates/latest.json（默认；gitignored；部署到 https://seclus.blctek.com/updates/latest.json）。
资产 URL 为同目录相对路径 /updates/<文件名>（客户端按 manifest URL 解析；下载页直接使用）。
生成后请运行 scripts/check_latest.py 复检（含静态兜底与产物体积/SHA-256）。
"""
from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from check_latest import ASSET_SPECS, DEFAULT_MANIFEST, asset_url, mib_round, sha256_file  # noqa: E402

RELEASE_URL = "https://seclus.blctek.com/en/download"
DEFAULT_NOTES = (
    "Seclus Data v{version}: in-app updates now work (Windows portable self-update; "
    "Windows installer / macOS DMG manual download). Includes the macOS first-launch guide. "
    "数据隐站 v{version}：内置检查更新可用（Windows 绿色版自动更新；安装版 / macOS 提供安装包下载），含 macOS 首次打开指引。"
)


def _now_shanghai() -> str:
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds")
    except Exception:
        return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def build_manifest(version: str, notes: str, artifacts: dict[str, Path | str],
                   published_at: str | None = None,
                   release_url: str = RELEASE_URL) -> dict:
    version = str(version).strip()
    if not version:
        raise ValueError("version 不能为空")
    assets: dict[str, dict] = {}
    for key, (name_tpl, _url_tpl) in ASSET_SPECS.items():
        raw_path = artifacts.get(key)
        if not raw_path:
            raise ValueError(f"缺少产物：{key}")
        path = Path(raw_path)
        if not path.is_file():
            raise FileNotFoundError(f"产物不存在：{path}")
        expected_name = name_tpl.format(version=version)
        if path.name != expected_name:
            raise ValueError(f"{key} 文件名={path.name!r}，期望 {expected_name!r}"
                             f"（版本号/命名必须一致，避免 latest.json 指向旧包）")
        assets[key] = {
            "name": expected_name,
            "url": asset_url(version, key),
            "size": path.stat().st_size,
            "sha256": sha256_file(path),
        }
    return {
        "version": version,
        "tag": f"v{version}",
        "published_at": published_at or _now_shanghai(),
        "release_url": release_url,
        "notes": notes or DEFAULT_NOTES.format(version=version),
        "assets": assets,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="生成 app/web/updates/latest.json")
    ap.add_argument("--version", default="", help="默认读取仓库根 VERSION")
    ap.add_argument("--artifacts-dir", default="", help="含 4 个发布包的目录")
    ap.add_argument("--win-setup", default="")
    ap.add_argument("--win-portable", default="")
    ap.add_argument("--mac-arm64", default="")
    ap.add_argument("--mac-x64", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--notes-file", default="")
    ap.add_argument("--published-at", default="")
    ap.add_argument("--release-url", default=RELEASE_URL)
    ap.add_argument("--out", default=str(DEFAULT_MANIFEST),
                    help="输出路径（默认 updates/latest.json；该目录不进 git）")
    ap.add_argument("--copy-to", default="", help="可选：把 latest.json 复制到交付目录（与 4 个包放一起）")
    args = ap.parse_args(argv)

    version = args.version.strip() or (ROOT / "VERSION").read_text(encoding="utf-8").strip().splitlines()[0]
    notes = args.notes.strip()
    if args.notes_file:
        notes = Path(args.notes_file).read_text(encoding="utf-8").strip()

    paths: dict[str, str] = {}
    explicit = {
        "windows_installer": args.win_setup,
        "windows_portable": args.win_portable,
        "macos_arm64": args.mac_arm64,
        "macos_x64": args.mac_x64,
    }
    if args.artifacts_dir:
        adir = Path(args.artifacts_dir)
        for key, (name_tpl, _slug) in ASSET_SPECS.items():
            cand = adir / name_tpl.format(version=version)
            if cand.is_file():
                paths[key] = str(cand)
    for key, value in explicit.items():
        if value:
            paths[key] = value
    missing = [k for k in ASSET_SPECS if k not in paths]
    if missing:
        print(f"缺少产物：{missing}；请给 --artifacts-dir 或逐个 --win-setup/--win-portable/--mac-arm64/--mac-x64",
              file=sys.stderr)
        return 2

    manifest = build_manifest(version, notes, paths, args.published_at or None, args.release_url)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"写入 {out}")
    for key, asset in manifest["assets"].items():
        print(f"  {key:18s} {asset['name']:42s} {mib_round(asset['size']):>3d} MB  {asset['sha256'][:16]}…")
    if args.copy_to:
        dest = Path(args.copy_to)
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "latest.json").write_text(out.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"复制到 {dest / 'latest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
