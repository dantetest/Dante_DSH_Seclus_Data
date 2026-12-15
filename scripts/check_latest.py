# -*- coding: utf-8 -*-
"""校验 /updates/latest.json 与下载页静态兜底、发布产物是否一致。

目录约定（与国内版 sd 一致）：`updates/latest.json` 与 4 个离线包放在同一个 `updates/` 目录，
该目录**不进 git**（见 .gitignore）；部署时先传 4 个包、最后传 latest.json。`git pull` 不会改动
`updates/`，所以不会出现「git pull 后清单是新的、包还没上传 → 下载 404」。
（交付目录 `V3_安装包_v<ver>_<date>/` 的内容就是 `updates/` 的内容：4 包 + latest.json。）

用法（发版后）：
    python scripts/check_latest.py
    python scripts/check_latest.py --manifest ../V3_安装包_v3.1.3_2026-12-14/latest.json \
        --artifacts-dir ../V3_安装包_v3.1.3_2026-12-14

检查项：
1. manifest：version == VERSION；4 个平台资产齐全；名称/扩展名/平台隔离/URL `/updates/<name>` 正确；
2. 产物：给了 --artifacts-dir（或 --win-setup 等）时，逐项核对实际文件体积与 SHA-256；
3. 下载页静态兜底（en/download.html、download.html）：版本、4 个文件名、SHA-256、体积、`/updates/<name>`
   链接与 manifest 一致（JS 可用时页面用 manifest 覆盖；JS 不可用时静态兜底必须正确）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / "updates" / "latest.json"
DEFAULT_HTMLS = [ROOT / "app" / "web" / "en" / "download.html",
                 ROOT / "app" / "web" / "download.html"]

# 资产键 → (名称模板, URL 模板)；URL 与 latest.json/包同目录：/updates/<文件名>
ASSET_SPECS: dict[str, tuple[str, str]] = {
    "windows_installer": ("Seclus_Data_Setup_{version}_x64.exe", "/updates/{name}"),
    "windows_portable": ("Seclus_Data-{version}-win64-portable.zip", "/updates/{name}"),
    "macos_arm64": ("Seclus_Data-{version}-arm64.dmg", "/updates/{name}"),
    "macos_x64": ("Seclus_Data-{version}-x64.dmg", "/updates/{name}"),
}


def asset_name(version: str, key: str) -> str:
    return ASSET_SPECS[key][0].format(version=version)


def asset_url(version: str, key: str) -> str:
    return ASSET_SPECS[key][1].format(name=asset_name(version, key))

FORBIDDEN = {
    "windows": ("macos", "darwin", ".dmg", "apple"),
    "macos": ("windows", "win32", "win64", ".exe", ".zip", "setup"),
}
PLATFORM_OF = {
    "windows_installer": "windows",
    "windows_portable": "windows",
    "macos_arm64": "macos",
    "macos_x64": "macos",
}


def mib_round(size: int) -> int:
    """与下载页 / JS（Math.round）一致的整数 MB。"""
    return int(int(size) / 1048576 + 0.5)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(8 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def find_artifact(artifacts_dir: Path, name: str) -> Path | None:
    for candidate in (artifacts_dir / name, artifacts_dir / "dl" / name):
        if candidate.is_file():
            return candidate
    return None


def validate(manifest_path: Path | str = DEFAULT_MANIFEST,
             html_paths: list[Path | str] | None = None,
             artifacts_dir: Path | str | None = None,
             artifacts: dict[str, Path | str] | None = None,
             expected_version: str | None = None) -> list[str]:
    """返回错误列表（空 = 通过）。"""
    errors: list[str] = []
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        return [f"manifest 不存在：{manifest_path}"]
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"manifest 不是合法 JSON：{exc}"]
    if not isinstance(manifest, dict):
        return ["manifest 顶层不是对象"]

    version = ""
    try:
        version = (ROOT / "VERSION").read_text(encoding="utf-8").strip().splitlines()[0]
    except Exception:
        pass
    want_version = expected_version or version
    got_version = str(manifest.get("version") or "").strip()
    if not got_version:
        errors.append("manifest 缺少 version")
    elif want_version and got_version != want_version:
        errors.append(f"manifest version={got_version!r} != VERSION {want_version!r}")
    if not re.fullmatch(r"[0-9A-Za-z._-]+", got_version or ""):
        errors.append(f"manifest version 非法：{got_version!r}")
    tag = str(manifest.get("tag") or "")
    if tag and tag != f"v{got_version}":
        errors.append(f"tag={tag!r} 与 version 不匹配（期望 v{got_version}）")
    rel = str(manifest.get("release_url") or "")
    if not re.match(r"^https?://", rel):
        errors.append(f"release_url 必须是 http(s)：{rel!r}")
    if not str(manifest.get("notes") or "").strip():
        errors.append("notes 为空（更新弹窗会显示空说明）")
    if not str(manifest.get("published_at") or "").strip():
        errors.append("缺少 published_at")

    assets = manifest.get("assets")
    if not isinstance(assets, dict):
        errors.append("manifest.assets 不是对象")
        assets = {}
    extra = sorted(set(assets) - set(ASSET_SPECS))
    if extra:
        errors.append(f"assets 有未知键：{extra}")
    resolved: dict[str, dict] = {}
    for key, (name_tpl, _url_tpl) in ASSET_SPECS.items():
        asset = assets.get(key)
        if not isinstance(asset, dict):
            errors.append(f"assets.{key} 缺失或不是对象")
            continue
        name = str(asset.get("name") or "")
        url = str(asset.get("url") or "")
        try:
            size = int(asset.get("size") or 0)
        except Exception:
            size = 0
        sha = str(asset.get("sha256") or "").strip().upper()
        expected_name = name_tpl.format(version=got_version)
        expected_url = asset_url(got_version, key)
        if name != expected_name:
            errors.append(f"assets.{key}.name={name!r} != {expected_name!r}")
        if size <= 0:
            errors.append(f"assets.{key}.size 必须 > 0")
        if not re.fullmatch(r"[0-9A-F]{64}", sha):
            errors.append(f"assets.{key}.sha256 不是 64 位十六进制")
        if not url:
            errors.append(f"assets.{key}.url 为空")
        else:
            parsed = __import__("urllib.parse", fromlist=["urlparse"]).urlparse(url)
            if parsed.scheme and parsed.scheme not in ("http", "https"):
                errors.append(f"assets.{key}.url 只允许 http(s) 或相对路径：{url!r}")
            # 包与 latest.json 同目录：必须是 /updates/<name>（或同路径绝对 URL）
            if parsed.path != expected_url:
                errors.append(f"assets.{key}.url 路径={parsed.path!r}，期望 {expected_url!r}（与包同目录 updates/）")
        # 平台隔离（名称 + URL 交叉校验）
        platform = PLATFORM_OF[key]
        haystack = (name + " " + url).lower()
        for token in FORBIDDEN[platform]:
            if token in haystack:
                errors.append(f"assets.{key} 含跨平台标记 {token!r}：{name} / {url}")
        if platform == "macos":
            arch = "arm64" if key.endswith("arm64") else "x64"
            other = "x64" if arch == "arm64" else "arm64"
            if arch not in name.lower():
                errors.append(f"assets.{key}.name 缺少架构标记 {arch}")
            if other in name.lower():
                errors.append(f"assets.{key}.name 含相反架构标记 {other}")
        resolved[key] = {"name": name, "size": size, "sha256": sha, "url": url,
                         "slug": expected_url, "path": None}

    # 产物核对
    art_map: dict[str, Path] = {}
    if artifacts:
        for key, path in artifacts.items():
            if key in resolved and path:
                art_map[key] = Path(path)
    if artifacts_dir:
        adir = Path(artifacts_dir)
        if not adir.is_dir():
            errors.append(f"artifacts-dir 不存在：{adir}")
        else:
            for key, meta in resolved.items():
                found = find_artifact(adir, meta["name"])
                if found is None:
                    errors.append(f"artifacts-dir 缺文件：{meta['name']}（{adir}）")
                else:
                    art_map.setdefault(key, found)
    for key, path in art_map.items():
        if key not in resolved:
            continue
        meta = resolved[key]
        if not path.is_file():
            errors.append(f"产物不存在：{path}")
            continue
        real_size = path.stat().st_size
        real_sha = sha256_file(path)
        if meta["size"] != real_size:
            errors.append(f"{key} size={meta['size']} != 实际 {real_size}（{path.name}）")
        if meta["sha256"] != real_sha:
            errors.append(f"{key} sha256={meta['sha256']} != 实际 {real_sha}（{path.name}）")
        resolved[key]["path"] = str(path)

    # 下载页静态兜底
    htmls = [Path(p) for p in (DEFAULT_HTMLS if html_paths is None else html_paths)]
    for hp in htmls:
        if not hp.is_file():
            errors.append(f"下载页不存在：{hp}")
            continue
        text = hp.read_text(encoding="utf-8")
        label = hp.relative_to(ROOT).as_posix() if str(hp).startswith(str(ROOT)) else hp.name
        if f"v{got_version}" not in text:
            errors.append(f"{label}: 静态兜底缺版本 v{got_version}")
        for key, meta in resolved.items():
            if meta["name"] and meta["name"] not in text:
                errors.append(f"{label}: 静态兜底缺文件名 {meta['name']}")
            if meta["sha256"] and meta["sha256"] not in text.upper():
                errors.append(f"{label}: 静态兜底缺 SHA-256（{key}）")
            size_mb = mib_round(meta["size"])
            if f"{size_mb} MB" not in text:
                errors.append(f"{label}: 静态兜底缺体积 {size_mb} MB（{key}）")
            if f'href="{meta["slug"]}"' not in text and f'href="{meta["url"]}"' not in text:
                errors.append(f"{label}: 静态兜底缺下载链接 {meta['slug']}")
        if "/updates/latest.json" not in text:
            errors.append(f"{label}: 未引用 /updates/latest.json 动态增强")
        if 'href="/dl/' in text:
            errors.append(f"{label}: 仍引用旧 /dl/ 路径（应与 latest.json 同目录的 /updates/<文件名>）")
    return errors


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="校验 latest.json / 下载页静态兜底 / 产物")
    ap.add_argument("--manifest", default=str(DEFAULT_MANIFEST))
    ap.add_argument("--html", action="append", default=None,
                    help="可重复；默认检查 en/download.html 与 download.html")
    ap.add_argument("--artifacts-dir", default="")
    ap.add_argument("--expected-version", default="")
    args = ap.parse_args(argv)
    htmls = args.html
    errs = validate(args.manifest, htmls, args.artifacts_dir or None,
                    expected_version=args.expected_version or None)
    if errs:
        print(f"FAIL - {len(errs)} 个问题：")
        for e in errs:
            print("  -", e)
        return 1
    m = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    print(f"PASS - latest.json v{m['version']} · 4 个资产 · 下载页静态兜底一致"
          + (f" · 产物核对通过（{args.artifacts_dir}）" if args.artifacts_dir else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
