"""映射库：AES-GCM 加密落盘，job_id 作 AAD；不加密不落盘。"""
from __future__ import annotations

import json
import os
from pathlib import Path


class Vault:
    def __init__(self, root: str, key_path: str | None = None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.key_path = Path(key_path) if key_path else self.root / "vault.key"
        self._key = self._load_key()

    def _load_key(self) -> bytes:
        env = os.environ.get("V3_VAULT_KEY")
        if env:
            return env.encode("utf-8")[:32].ljust(32, b"0")
        if self.key_path.is_file():
            return self.key_path.read_bytes()
        key = os.urandom(32)
        self.key_path.write_bytes(key)
        try:
            self.key_path.chmod(0o600)
        except Exception:
            pass
        return key

    def save(self, mapping: dict[str, str], job_id: str) -> str:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        vid = "v_" + os.urandom(5).hex()
        payload = json.dumps({"job_id": job_id, "mapping": mapping},
                             ensure_ascii=False).encode("utf-8")
        nonce = os.urandom(12)
        blob = AESGCM(self._key).encrypt(nonce, payload, job_id.encode("utf-8"))
        (self.root / f"{vid}.bin").write_bytes(b"V3VAULT1" + nonce + blob)
        return vid

    def load(self, vault_id: str, job_id: str) -> dict[str, str]:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        raw = (self.root / f"{vault_id}.bin").read_bytes()
        if not raw.startswith(b"V3VAULT1"):
            raise ValueError("bad vault header")
        nonce, blob = raw[8:20], raw[20:]
        data = AESGCM(self._key).decrypt(nonce, blob, job_id.encode("utf-8"))
        return dict(json.loads(data.decode("utf-8")).get("mapping") or {})
