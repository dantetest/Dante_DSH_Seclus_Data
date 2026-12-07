"""Opt-in downloader for license-audited visual datasets.

Nothing downloads by default. Data goes to an external cache
(%LOCALAPPDATA%/v3_visual_assets), never into the V3 package.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

DATASETS = {
    "stamps": {
        "repo": "mapo80/stamps",
        "license": "cc-by-4.0",
        "files": ["README.md", "dataset.yaml", "test.zip"],
        "note": "test split only; full repo ~7.3 GB",
    },
    "signverod": {
        "repo": "papaz714/signverod",
        "license": "apache-2.0",
        "files": ["README.md", "data/train-00000-of-00002.parquet"],
        "note": "first shard only; full data ~513 MB",
    },
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", choices=sorted(DATASETS), required=True)
    ap.add_argument("--yes", action="store_true",
                    help="confirm license and non-commercial-internal eval use")
    args = ap.parse_args()
    info = DATASETS[args.dataset]
    if not args.yes:
        print(f"{info['repo']} license={info['license']} {info['note']}")
        print("re-run with --yes after licence review")
        return 0
    try:
        from huggingface_hub import hf_hub_download
    except Exception:
        print("install huggingface_hub first")
        return 2
    root = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "v3_visual_assets"
    dest = root / args.dataset
    dest.mkdir(parents=True, exist_ok=True)
    for name in info["files"]:
        path = hf_hub_download(repo_id=info["repo"], filename=name,
                               repo_type="dataset", local_dir=str(dest))
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
