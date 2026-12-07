"""极简 JobManager：本地任务目录 + 审计 + 映射库（AI 模式）。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from .. import pipeline
from ..policy import decide
from .audit import AuditLog
from .vault import Vault


class JobManager:
    def __init__(self, root: str = "out", *, audit: AuditLog | None = None,
                 vault: Vault | None = None):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.audit = audit or AuditLog(str(self.root / "audit.jsonl"))
        self.vault = vault or Vault(str(self.root / "vault"))

    def run(self, source: str, output: str, *, mode: str = "human",
            profile: str = "baseline", locale: str = "en-US",
            pack_ids: list[str] | None = None,
            allow_empty: bool = False) -> dict:
        job_id = "j_" + os.urandom(5).hex()
        started = time.time()
        self.audit.emit("job_start", job=job_id, mode=mode, profile=profile,
                        source_name=Path(source).name)
        result = pipeline.process(source, output, mode=mode, profile=profile,
                                  locale=locale, pack_ids=pack_ids,
                                  allow_empty=allow_empty)
        payload = result.to_dict()
        payload["job_id"] = job_id

        if mode == "ai" and result.ok:
            try:
                decisions = decide(result.entities, profile=profile, mode=mode,
                                   locale=locale)
                mapping = {e.value: decisions[e.id].replacement
                           for e in result.entities
                           if e.id in decisions and decisions[e.id].replacement}
                if mapping:
                    vid = self.vault.save(mapping, job_id)
                    payload["vault_id"] = vid
            except Exception:
                payload.setdefault("warnings", []).append("vault_save_failed")

        self.audit.emit("job_end", job=job_id, ok=result.ok,
                        reasons=result.reasons,
                        types=sorted({e.etype for e in result.entities}),
                        count=len(result.entities),
                        elapsed_ms=int((time.time() - started) * 1000))
        job_dir = self.root / "jobs" / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        (job_dir / "result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return payload
