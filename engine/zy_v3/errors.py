"""V3 错误类型：全部带稳定原因码，供 CLI/MCP/UI 用英文展示。"""
from __future__ import annotations


class V3Error(Exception):
    code = "v3_error"

    def __init__(self, message: str, *, code: str | None = None, detail: dict | None = None):
        super().__init__(message)
        if code:
            self.code = code
        self.detail = detail or {}

    def to_dict(self) -> dict:
        return {"code": self.code, "message": str(self), "detail": self.detail}


class UnsupportedFormat(V3Error):
    code = "unsupported_format"


class EncryptedDocument(V3Error):
    code = "encrypted_document"


class CorruptDocument(V3Error):
    code = "corrupt_document"


class ExportError(V3Error):
    code = "export_error"


class VerificationError(V3Error):
    code = "verification_error"


class CoverageError(V3Error):
    """无法证明干净（覆盖度不足）。必须 fail-closed。"""

    code = "coverage_insufficient"
