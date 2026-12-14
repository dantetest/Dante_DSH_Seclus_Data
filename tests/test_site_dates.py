# -*- coding: utf-8 -*-
"""站点页脚日期 / sitemap 一致性守卫。"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_site_dates_consistent():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "site_dates.py"), "--check"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    assert r.returncode == 0, f"site_dates --check failed:\n{r.stdout}\n{r.stderr}"
    assert "[PASS]" in r.stdout
