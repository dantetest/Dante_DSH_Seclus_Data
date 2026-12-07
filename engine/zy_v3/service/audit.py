"""本地 HMAC 审计链：只记事件/类型/数量/哈希，不记原值。"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from pathlib import Path


class AuditLog:
    def __init__(self, path: str, key_path: str | None = None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.key_path = Path(key_path) if key_path else self.path.parent / "audit.key"
        self._key = self._load_key()

    def _load_key(self) -> bytes:
        env = os.environ.get("V3_AUDIT_KEY")
        if env:
            return env.encode("utf-8")
        if self.key_path.is_file():
            return self.key_path.read_bytes()
        key = os.urandom(32)
        self.key_path.write_bytes(key)
        try:
            self.key_path.chmod(0o600)
        except Exception:
            pass
        return key

    def _sign(self, prev: str, body: str) -> str:
        return hmac.new(self._key, f"{prev}|{body}".encode("utf-8"),
                        hashlib.sha256).hexdigest()

    def emit(self, event: str, **payload) -> dict:
        prev = ""
        if self.path.is_file():
            try:
                last = self.path.read_text(encoding="utf-8").splitlines()[-1]
                prev = json.loads(last).get("sig", "")
            except Exception:
                prev = ""
        body = json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                           "event": event, **payload},
                          ensure_ascii=False, sort_keys=True)
        item = json.loads(body)
        item["prev"] = prev
        item["sig"] = self._sign(prev, body)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n")
        return item

    def verify_chain(self) -> dict:
        prev = ""
        checked = 0
        if not self.path.is_file():
            return {"ok": True, "checked": 0}
        for line in self.path.read_text(encoding="utf-8").splitlines():
            try:
                item = json.loads(line)
            except Exception:
                return {"ok": False, "checked": checked, "error": "bad_json"}
            body = json.dumps({k: v for k, v in item.items()
                               if k not in ("prev", "sig")},
                              ensure_ascii=False, sort_keys=True)
            expected = self._sign(item.get("prev", ""), body)
            if not hmac.compare_digest(expected, item.get("sig", "")):
                return {"ok": False, "checked": checked, "error": "sig_mismatch"}
            prev = item.get("sig", "")
            checked += 1
        return {"ok": True, "checked": checked, "head": prev}
