"""Rollback V3_APP to a backup created by apply_update.py."""
import json, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    applied = ROOT / "data" / "updates" / "applied.json"
    if not applied.is_file():
        print("no applied update")
        return 1
    data = json.loads(applied.read_text(encoding="utf-8"))
    backup = Path(data["backup"])
    if not backup.is_dir():
        print(f"backup missing: {backup}")
        return 1
    for name in ("app", "engine", "start.bat", "README.md"):
        src = backup / name
        if not src.exists():
            continue
        dst = ROOT / name
        if dst.is_dir():
            shutil.rmtree(dst, ignore_errors=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    print(f"rolled back from {backup}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
