"""NER 模型包（可插拔；v3.2 只做发现/校验，不绑定具体模型）。

manifest.json 示例见 docs/NER_PACK_POLICY.md。模型包放在：
  %USERPROFILE%\\.zy_v3\\models\\<pack_id>\\manifest.json
或环境变量 ZY_V3_MODELS 指向的目录。

激活：ZY_V3_NER=<pack_id>；ZY_V3_NER=off 或未设置 → 只用规则。
"""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import V3Error


class ModelPackError(V3Error):
    code = "model_pack_error"


REQUIRED = ("id", "version", "languages", "labels", "license", "files")


@dataclass
class ModelPack:
    id: str
    version: str
    languages: list[str]
    labels: list[str]
    license: str
    files: list[dict]
    path: Path
    name: str = ""
    runtime: str = "onnx"
    data_provenance: str = ""
    min_app_version: str = ""
    manifest: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "name": self.name or self.id, "version": self.version,
            "languages": self.languages, "labels": self.labels,
            "license": self.license, "runtime": self.runtime,
            "data_provenance": self.data_provenance,
            "min_app_version": self.min_app_version,
            "path": str(self.path),
        }


def models_root() -> Path:
    env = os.environ.get("ZY_V3_MODELS")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".zy_v3" / "models"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_manifest(path: str | Path) -> ModelPack:
    manifest_path = Path(path)
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ModelPackError(f"cannot read manifest: {exc}") from exc
    missing = [key for key in REQUIRED if key not in raw]
    if missing:
        raise ModelPackError(f"manifest missing keys: {missing}")
    if not isinstance(raw["files"], list) or not raw["files"]:
        raise ModelPackError("manifest.files must be a non-empty list")
    for item in raw["files"]:
        if not isinstance(item, dict) or "path" not in item or "sha256" not in item:
            raise ModelPackError("each files[] item needs path + sha256")
    return ModelPack(
        id=str(raw["id"]), version=str(raw["version"]),
        languages=[str(x) for x in raw["languages"]],
        labels=[str(x) for x in raw["labels"]],
        license=str(raw["license"]), files=list(raw["files"]),
        path=manifest_path.parent, name=str(raw.get("name") or raw["id"]),
        runtime=str(raw.get("runtime") or "onnx"),
        data_provenance=str(raw.get("data_provenance") or ""),
        min_app_version=str(raw.get("min_app_version") or ""),
        manifest=raw,
    )


_ALLOWED_LICENSES = {"Apache-2.0", "MIT", "BSD-2-Clause", "BSD-3-Clause"}


def verify(pack: ModelPack, *, check_hashes: bool = True) -> list[str]:
    problems: list[str] = []
    license_name = (pack.license or "").strip()
    if license_name not in _ALLOWED_LICENSES:
        problems.append(f"license not allowlisted: {license_name or '(missing)'}")
    provenance = (pack.data_provenance or "").strip()
    if not provenance:
        problems.append("missing data_provenance")
    if "ai4privacy" in provenance.casefold():
        problems.append("forbidden data provenance: AI4Privacy")
    for item in pack.files:
        target = pack.path / str(item["path"])
        if not target.is_file():
            problems.append(f"missing file: {item['path']}")
            continue
        if check_hashes:
            expected = str(item["sha256"]).lower()
            if _sha256(target) != expected:
                problems.append(f"sha256 mismatch: {item['path']}")
    license_file = pack.manifest.get("license_file")
    if license_file and not (pack.path / str(license_file)).is_file():
        problems.append(f"missing license_file: {license_file}")
    return problems


def discover(*, check_hashes: bool = False) -> list[ModelPack]:
    root = models_root()
    packs: list[ModelPack] = []
    if not root.is_dir():
        return packs
    for manifest in sorted(root.glob("*/manifest.json")):
        try:
            packs.append(load_manifest(manifest))
        except ModelPackError:
            continue
    if check_hashes:
        packs = [p for p in packs if not verify(p)]
    return packs


def active() -> ModelPack | None:
    """返回 ZY_V3_NER 指定的包；off/未设置返回 None。"""
    name = (os.environ.get("ZY_V3_NER") or "").strip()
    if not name or name.lower() == "off":
        return None
    for pack in discover():
        if pack.id == name:
            problems = verify(pack, check_hashes=True)
            if problems:
                raise ModelPackError(f"model pack {name} invalid: {problems}")
            return pack
    raise ModelPackError(f"model pack not found: {name} (root={models_root()})")


def status() -> dict:
    root = models_root()
    packs = []
    for pack in discover():
        packs.append({**pack.to_dict(), "problems": verify(pack)})
    selected = (os.environ.get("ZY_V3_NER") or "off").strip() or "off"
    return {"root": str(root), "active": selected, "packs": packs,
            "model_ner_ready": any(not p["problems"] for p in packs)}
