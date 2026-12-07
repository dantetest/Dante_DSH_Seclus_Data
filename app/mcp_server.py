"""Minimal stdio MCP server for V3_APP.

Protocol: newline-delimited JSON-RPC 2.0 (initialize / tools/list / tools/call).
Tools run the local V3 engine; no network calls.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

APP = Path(__file__).resolve().parent
ENGINE = APP.parent / "engine"
sys.path.insert(0, str(ENGINE))

from zy_v3.pipeline import process  # noqa: E402

VERSION = "3.0.0"


def _result(content: str, is_error: bool = False) -> dict:
    return {"content": [{"type": "text", "text": content}],
            "isError": is_error}


def _tools() -> list[dict]:
    return [
        {"name": "v3_redact_file", "description": "Redact one local file with ZY V3.",
         "inputSchema": {"type": "object", "properties": {
             "path": {"type": "string"}, "output": {"type": "string"},
             "mode": {"type": "string", "enum": ["human", "ai"]}},
             "required": ["path", "output"]}},
        {"name": "v3_detect_file", "description": "Detect PII targets in one local file.",
         "inputSchema": {"type": "object", "properties": {
             "path": {"type": "string"}},
             "required": ["path"]}},
        {"name": "v3_redact_batch", "description": "Redact several local files.",
         "inputSchema": {"type": "object", "properties": {
             "jobs": {"type": "array", "items": {"type": "object", "properties": {
                 "path": {"type": "string"}, "output": {"type": "string"},
                 "mode": {"type": "string"}}, "required": ["path", "output"]}}},
             "required": ["jobs"]}},
        {"name": "v3_supported_formats", "description": "List V3 supported formats.",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "v3_audit_verify", "description": "Verify the local V3 audit hash chain.",
         "inputSchema": {"type": "object", "properties": {}}},
    ]


def _call(name: str, args: dict) -> dict:
    if name == "v3_redact_file":
        path, output = args.get("path"), args.get("output")
        mode = args.get("mode", "human")
        if not path or not output:
            return _result("path and output are required", True)
        res = process(str(path), str(output), mode=mode, locale=args.get("locale", "zh-Hans"))
        payload = {"ok": res.ok, "output": res.output,
                   "targets": len(res.targets or []),
                   "reasons": res.reasons, "warnings": res.warnings}
        return _result(json.dumps(payload, ensure_ascii=False), not res.ok)
    if name == "v3_redact_batch":
        out = []
        for item in args.get("jobs") or []:
            res = process(str(item.get("path")), str(item.get("output")),
                          mode=item.get("mode", "human"), locale="zh-Hans")
            out.append({"output": res.output, "ok": res.ok,
                        "targets": len(res.targets or []),
                        "reasons": res.reasons})
        return _result(json.dumps(out, ensure_ascii=False), not all(x["ok"] for x in out))
    if name == "v3_supported_formats":
        from zy_v3.ingest import supported
        return _result(json.dumps(supported(), ensure_ascii=False))
    if name == "v3_audit_verify":
        import hashlib
        audit = APP.parent / "data" / "audit.jsonl"
        prev = ""; count = 0; ok = True
        if audit.is_file():
            for line in audit.read_text(encoding="utf-8").splitlines():
                try:
                    ev = json.loads(line); rec = ev.pop("hash", "")
                    raw = json.dumps(ev, ensure_ascii=False, sort_keys=True)
                    calc = hashlib.sha256((prev + raw).encode()).hexdigest()
                    if calc != rec:
                        ok = False; break
                    prev = rec; count += 1
                except Exception:
                    ok = False; break
        return _result(json.dumps({"ok": ok, "count": count}), not ok)
    if name == "v3_detect_file":
        from zy_v3.ingest import ingest
        from zy_v3.detect import detect
        doc = ingest(str(args.get("path")), locale=args.get("locale", "zh-Hans"))
        entities = detect(doc, locale=args.get("locale", "zh-Hans"))
        payload = [{"type": e.etype, "value": e.value,
                    "pages": sorted({s.page for s in e.spans})}
                   for e in entities]
        return _result(json.dumps(payload, ensure_ascii=False))
    return _result(f"unknown tool: {name}", True)


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        rid = req.get("id")
        method = req.get("method")
        if method == "initialize":
            out = {"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "zy-v3", "version": VERSION}}}
        elif method == "tools/list":
            out = {"jsonrpc": "2.0", "id": rid, "result": {"tools": _tools()}}
        elif method == "resources/list":
            out = {"jsonrpc": "2.0", "id": rid,
                   "result": {"resources": [
                       {"uri": "v3://runtime/status", "name": "V3 runtime status",
                        "mimeType": "application/json"},
                       {"uri": "v3://formats", "name": "Supported formats",
                        "mimeType": "application/json"}]}}
        elif method == "resources/read":
            uri = str(((req.get("params") or {}).get("uri") or ""))
            if uri == "v3://runtime/status":
                text = json.dumps({"version": VERSION, "engine": "zy-v3"}, ensure_ascii=False)
            elif uri == "v3://formats":
                from zy_v3.ingest import supported
                text = json.dumps(supported(), ensure_ascii=False)
            else:
                out = {"jsonrpc": "2.0", "id": rid,
                       "error": {"code": -32602, "message": "unknown resource"}}
                sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n"); sys.stdout.flush(); continue
            out = {"jsonrpc": "2.0", "id": rid,
                   "result": {"contents": [{"uri": uri, "mimeType": "application/json",
                                               "text": text}]}}
        elif method == "prompts/list":
            out = {"jsonrpc": "2.0", "id": rid,
                   "result": {"prompts": [
                       {"name": "redact-document", "description": "Redact a local file with V3",
                        "arguments": [{"name": "path", "required": True}]}]}}
        elif method == "tools/call":
            params = req.get("params") or {}
            out = {"jsonrpc": "2.0", "id": rid,
                   "result": _call(str(params.get("name")), params.get("arguments") or {})}
        elif method in ("notifications/initialized", "initialized"):
            continue
        else:
            out = {"jsonrpc": "2.0", "id": rid,
                   "error": {"code": -32601, "message": f"method not found: {method}"}}
        sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
