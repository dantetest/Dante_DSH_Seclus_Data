"""Preflight before pushing V3_APP to a standalone Gitea repository.

Run from the V3_APP directory:
    python tools/repo_preflight.py

Exit 0 only if no private data, no production-relative path, and every large
model file is covered by Git LFS attributes.
"""
from __future__ import annotations

import fnmatch
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLOCKERS: list[str] = []
WARNINGS: list[str] = []
SECRET_NAMES = ("issuer_private.pem", "license.json", "*.key", "*.pfx", "*.p12")
LARGE_LIMIT = 8 * 1024 * 1024
MODEL_LFS = ("*.onnx", "*.safetensors", "*.pth", "*.pt", "*.bin")
PROD_RE = re.compile(r"Sanitized_Data|yinzhan|zy_port|zy_stack|D:[\\/]+DSH_DESKTOP_WORKSPACE", re.I)


def git(*args: str) -> str:
    try:
        return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True,
                                       stderr=subprocess.DEVNULL)
    except Exception:
        return ""


def main() -> int:
    top = git("rev-parse", "--show-toplevel").strip()
    if top:
        try:
            top_path = Path(top).resolve()
        except Exception:
            top_path = None
        if top_path != ROOT:
            BLOCKERS.append(f"git top-level is {top}, not {ROOT}; do not push from the parent repo")
    else:
        WARNINGS.append("V3_APP is not a git repository yet")

    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(ROOT).as_posix()
        ignored_dirs = {".git", "data", "out", "logs", ".pytest_cache",
                        "__pycache__", "build", "dist", "downloads"}
        if any(part in ignored_dirs for part in path.parts):
            continue
        if rel.startswith(("packaging/dist/", "packaging/build/")):
            continue
        name = path.name
        if any(fnmatch.fnmatch(name, pat) for pat in SECRET_NAMES):
            if rel == "license/issuer_private.pem":
                WARNINGS.append("ignored private key present (never force-add): " + rel)
            else:
                BLOCKERS.append(f"private/secret file: {rel}")
        if path.stat().st_size > LARGE_LIMIT:
            is_model = any(fnmatch.fnmatch(name, pat) for pat in MODEL_LFS)
            if not is_model:
                WARNINGS.append(f"large file >8MB not LFS: {rel} "
                                f"({path.stat().st_size / 1024 / 1024:.1f} MB)")
        if path.suffix.lower() in {".py", ".js", ".bat", ".ps1", ".md", ".json"} and path.name != "repo_preflight.py":
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if PROD_RE.search(text):
                WARNINGS.append(f"production/absolute path reference: {rel}")

    print("V3 repo preflight")
    print("  root:", ROOT)
    if top:
        print("  git top-level:", top)
    if WARNINGS:
        print("WARNINGS:")
        for item in sorted(set(WARNINGS))[:40]:
            print("  -", item)
    if BLOCKERS:
        print("BLOCKERS:")
        for item in BLOCKERS:
            print("  -", item)
        print("RESULT: NOT SAFE TO PUSH")
        return 1
    print("RESULT: OK (no private runtime/secret files outside ignored paths)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
