# -*- coding: utf-8 -*-
"""同步/校验 Seclus 站点页脚日期与 sitemap lastmod。

规则
----
- 普通页面：页脚日期 = 站点更新日（仓库根 `SITE_DATE`，YYYY-MM-DD）。
- 法务页（页面含 `Effective` 日期与 `VERSION` 标记）：页脚日期 = 该页自己的 Effective 日期，
  不随站点日期变动；改了法务正文/生效日时同步更新页脚。
- `sitemap.xml`：法务 URL 的 lastmod = 对应法务页 Effective；其余 = 站点更新日。
- 任何 `app/web` 内容改动后：`python scripts/site_dates.py --set`（默认今天，Asia/Shanghai）
  再 `python scripts/site_dates.py --check`；部署前 `--check` 必须通过。

用法
----
    python scripts/site_dates.py --check
    python scripts/site_dates.py --set
    python scripts/site_dates.py --set --date 2026-12-14
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "app" / "web"
DATE_FILE = ROOT / "SITE_DATE"

EN_FOOT = re.compile(r"<span>Last updated (\d{4}-\d{2}-\d{2})</span>")
ZH_FOOT = re.compile(r"<span>最后更新 (\d{4}-\d{2}-\d{2})</span>")
EFFECTIVE = re.compile(
    r'<div class="k mono">Effective</div>\s*<div class="v">(\d{4}-\d{2}-\d{2})</div>')
VERSION = re.compile(r"LEGAL\s*&middot;\s*VERSION\s+[0-9.]+")
URL_BLOCK = re.compile(r"(<url>.*?</url>)", re.S)
LOC = re.compile(r"<loc>([^<]+)</loc>")
LASTMOD = re.compile(r"<lastmod>[^<]+</lastmod>")


def today_shanghai() -> str:
    return datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")


def read_site_date() -> str:
    if not DATE_FILE.is_file():
        raise SystemExit(f"[FAIL] 缺少 {DATE_FILE.name}；先执行 --set")
    s = DATE_FILE.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise SystemExit(f"[FAIL] {DATE_FILE.name} 内容非法：{s!r}")
    return s


def check_date_arg(s: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise SystemExit(f"[FAIL] 日期格式应为 YYYY-MM-DD：{s!r}")
    datetime.strptime(s, "%Y-%m-%d")
    return s


def en_pages() -> list[Path]:
    return [p for p in sorted((WEB / "en").rglob("*.html")) if "_backup_" not in str(p)]


def zh_pages() -> list[Path]:
    return sorted(WEB.glob("*.html"))


def legal_effective(page: Path, text: str) -> str | None:
    """法务页返回 Effective 日期；普通页返回 None。"""
    eff = EFFECTIVE.search(text)
    if eff and VERSION.search(text):
        return eff.group(1)
    if eff and not VERSION.search(text):
        raise SystemExit(f"[FAIL] {page.relative_to(ROOT)} 有 Effective 但缺 VERSION 标记")
    return None


def legal_sitemap_paths() -> set[str]:
    """EN 法务页对应的公网路径集合，例如 /en/privacy、/en/security/vdp。"""
    paths: set[str] = set()
    for p in en_pages():
        t = p.read_text(encoding="utf-8", errors="replace")
        if legal_effective(p, t):
            rel = p.relative_to(WEB / "en").with_suffix("").as_posix()
            paths.add("/en/" + rel)
    return paths


def scan_pages(site_date: str):
    """返回 (regular, legal, no_footer)；每项元素 (path, current_dates, expected)。"""
    regular, legal, no_footer = [], [], []
    legal_paths = legal_sitemap_paths()
    for p in en_pages():
        rel = "/en/" + p.relative_to(WEB / "en").with_suffix("").as_posix()
        t = p.read_text(encoding="utf-8")
        eff = legal_effective(p, t)
        target = eff if eff else site_date
        # 兼容 /en/security/vdp.html 与 sitemap 一致
        foot_vals = EN_FOOT.findall(t)
        if not foot_vals:
            if eff:
                no_footer.append((p, "legal 无页脚日期"))
            else:
                no_footer.append((p, "regular 无页脚日期"))
            continue
        (legal if eff else regular).append((p, foot_vals, target, rel))
    for p in zh_pages():
        t = p.read_text(encoding="utf-8")
        foot_vals = ZH_FOOT.findall(t)
        if not foot_vals:
            no_footer.append((p, "zh 无页脚日期"))
            continue
        regular.append((p, foot_vals, site_date, "/" + p.name))
    return regular, legal, no_footer, legal_paths


def cmd_set(date_arg: str | None) -> int:
    site_date = check_date_arg(date_arg) if date_arg else today_shanghai()
    regular, legal, no_footer, legal_paths = scan_pages(site_date)
    if not regular and not legal:
        raise SystemExit("[FAIL] 没找到任何带页脚日期的页面")

    changed_pages = 0
    # 普通页 -> site_date
    for p, vals, target, _rel in regular:
        t = p.read_text(encoding="utf-8")
        is_en = p.is_relative_to(WEB / "en")
        new = EN_FOOT.sub(lambda m: f"<span>Last updated {target}</span>", t) if is_en else \
            ZH_FOOT.sub(lambda m: f"<span>最后更新 {target}</span>", t)
        if new != t:
            p.write_text(new, encoding="utf-8")
            changed_pages += 1
    # 法务页 -> 各自 Effective（不改正文，只确保页脚一致）
    for p, vals, target, _rel in legal:
        t = p.read_text(encoding="utf-8")
        new = EN_FOOT.sub(lambda m: f"<span>Last updated {target}</span>", t)
        if new != t:
            p.write_text(new, encoding="utf-8")
            changed_pages += 1

    # sitemap
    sm = WEB / "sitemap.xml"
    sm_text = sm.read_text(encoding="utf-8")
    # 法务映射：/en/privacy -> effective date
    legal_date_map: dict[str, str] = {}
    for p, vals, target, rel in legal:
        legal_date_map[rel] = target

    n_sm = 0

    def fix_url(m: re.Match) -> str:
        nonlocal n_sm
        block = m.group(1)
        loc_m = LOC.search(block)
        if not loc_m:
            return block
        path = loc_m.group(1)
        base = "https://seclus.blctek.com"
        if path.startswith(base):
            path = path[len(base):]
        path = path.rstrip("/") or "/"
        lm = legal_date_map.get(path, site_date)
        new_block = LASTMOD.sub(f"<lastmod>{lm}</lastmod>", block)
        if new_block != block:
            n_sm += 1
        return new_block

    new_sm = URL_BLOCK.sub(fix_url, sm_text)
    if new_sm != sm_text:
        sm.write_text(new_sm, encoding="utf-8")
    DATE_FILE.write_text(site_date + "\n", encoding="utf-8")

    print(f"站点日期 SITE_DATE = {site_date}")
    print(f"普通页: {len(regular)}（EN {sum(1 for x in regular if x[0].is_relative_to(WEB / 'en'))} / ZH {sum(1 for x in regular if not x[0].is_relative_to(WEB / 'en'))}）")
    print(f"法务页: {len(legal)}（页脚跟随 Effective，不随站点日期变）")
    print(f"页脚实际改动: {changed_pages} 个文件；sitemap lastmod 改动: {n_sm} 条")
    if no_footer:
        print(f"无页脚日期（跳过）: {len(no_footer)} 个文件")
        for p, why in no_footer:
            print(f"  - {p.relative_to(WEB)}（{why}）")
    print("[PASS] 已同步；请再运行 --check")
    return 0


def cmd_check() -> int:
    site_date = read_site_date()
    regular, legal, no_footer, legal_paths = scan_pages(site_date)
    fails: list[str] = []
    for p, vals, target, rel in regular + legal:
        bad = [v for v in vals if v != target]
        if bad:
            fails.append(f"{p.relative_to(WEB)}: 页脚 {sorted(set(vals))} != 期望 {target}")
        if len(set(vals)) > 1:
            fails.append(f"{p.relative_to(WEB)}: 页脚日期不统一 {sorted(set(vals))}")
    # 法务页若无页脚日期 / 非预期
    for p, why in no_footer:
        if why.startswith("legal"):
            fails.append(f"{p.relative_to(WEB)}: 法务页缺页脚日期")

    # sitemap 检查
    sm_text = (WEB / "sitemap.xml").read_text(encoding="utf-8")
    legal_map = {rel: target for _p, _v, target, rel in legal}
    sm_urls = 0
    for block in URL_BLOCK.findall(sm_text):
        loc_m = LOC.search(block)
        lm_m = LASTMOD.search(block)
        if not loc_m or not lm_m:
            fails.append("sitemap: 存在缺少 loc/lastmod 的 url 块")
            continue
        sm_urls += 1
        path = loc_m.group(1)
        base = "https://seclus.blctek.com"
        if path.startswith(base):
            path = path[len(base):]
        path = path.rstrip("/") or "/"
        target = legal_map.get(path, site_date)
        got = re.search(r"<lastmod>([^<]+)</lastmod>", lm_m.group(0)).group(1)
        if got != target:
            fails.append(f"sitemap {path}: lastmod {got} != 期望 {target}")

    print(f"SITE_DATE = {site_date} | 普通页 {len(regular)} | 法务页 {len(legal)} | sitemap {sm_urls} 条")
    if no_footer:
        print(f"无页脚日期（跳过）: {len(no_footer)} 个文件: " + ", ".join(p.relative_to(WEB).as_posix() for p, _ in no_footer))
    if fails:
        print(f"[FAIL] 发现 {len(fails)} 处日期不一致：")
        for f in fails:
            print("  -", f)
        print("修复：python scripts/site_dates.py --set [--date YYYY-MM-DD]")
        return 1
    print("[PASS] 全站页脚日期与 sitemap 一致；法务页跟随 Effective。")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Seclus 站点页脚日期 / sitemap lastmod 同步与校验")
    ap.add_argument("--set", action="store_true", help="同步页脚与 sitemap（默认今天 Asia/Shanghai）")
    ap.add_argument("--check", action="store_true", help="校验页脚与 sitemap 是否一致")
    ap.add_argument("--date", default=None, help="配合 --set 指定日期 YYYY-MM-DD")
    a = ap.parse_args(argv)
    if a.set and a.check:
        ap.error("--set 与 --check 不能同时使用")
    if a.set:
        return cmd_set(a.date)
    if a.check:
        return cmd_check()
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
