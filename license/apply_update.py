"""Apply a staged V3_APP update, with a manual rollback directory."""
import json, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else ""
    stage = ROOT / "data" / "updates" / version
    if not version or not stage.is_dir():
        print(f"staged update not found: {stage}")
        return 1
    backup = ROOT / "data" / "backups" / time.strftime("%Y%m%d_%H%M%S")
    backup.mkdir(parents=True, exist_ok=True)
    for name in ("app", "engine", "start.bat", "README.md"):
        src = ROOT / name
        if src.exists():
            dst = backup / name
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)
    for name in ("app", "engine", "start.bat", "README.md"):
        src = stage / name
        if not src.exists():
            continue
        dst = ROOT / name
        if dst.is_dir():
            shutil.rmtree(dst, ignore_errors=True)
        if src.is_dir():
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
    (ROOT / "data" / "updates" / "applied.json").write_text(
        json.dumps({"version": version, "backup": str(backup),
                    "applied_at": time.strftime("%Y-%m-%d %H:%M:%S")},
                   ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"applied {version}; backup={backup}")
    print("restart V3_APP with start.bat")
    return 0


if __name__ == "__main__":
    sys.exit(main())
