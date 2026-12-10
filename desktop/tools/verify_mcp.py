# -*- coding: utf-8 -*-
"""Verify a packaged MCP stdio server (works for the Windows/MCP exe or macOS app binary).

    python desktop/tools/verify_mcp.py "dist/Seclus Data.app/Contents/MacOS/Seclus_Data_MCP"

Checks: initialize handshake, tools/list (>=5 tools), resources/read v3://formats,
tools/call v3_detect_file on a generated sample. Exit 0 = OK.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def _resolve_exe(argv1: str) -> Path | None:
    """Accept the MCP binary path, the app bundle dir, or a build dir (search recursively)."""
    path = Path(argv1)
    if path.is_file():
        return path
    for root in (path, Path("dist")):
        if not root.is_dir():
            continue
        candidates = [p for p in root.rglob("Seclus_Data_MCP*")
                      if p.is_file() and not p.name.endswith((".py", ".pyc", ".dSYM"))]
        if candidates:
            # prefer the deepest/real executable over wrapper scripts
            candidates.sort(key=lambda p: (not os.access(p, os.X_OK), len(p.parts)))
            return candidates[0]
    return None


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: verify_mcp.py <mcp-executable-or-app-bundle>", file=sys.stderr)
        return 2
    exe = _resolve_exe(sys.argv[1])
    if exe is None:
        print(f"missing executable (searched {sys.argv[1]!r})", file=sys.stderr)
        return 2
    exe = exe.absolute()
    print(f"MCP binary: {exe}", flush=True)
    work = Path(tempfile.mkdtemp(prefix="seclus_mcp_"))
    sample = work / "sample.txt"
    sample.write_text("张三 110101199003071234 13800138000 zhangsan@example.com\n",
                      encoding="utf-8")
    proc = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                            bufsize=1, cwd=str(exe.parent))
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "verify-mcp", "version": "0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "resources/read",
         "params": {"uri": "v3://formats"}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "v3_detect_file", "arguments": {"path": str(sample)}}},
    ]
    replies = {}
    try:
        for req in requests:
            proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            proc.stdin.flush()
            if "id" not in req:
                continue
            deadline = time.time() + 180
            while time.time() < deadline:
                line = proc.stdout.readline()
                if not line:
                    break
                data = json.loads(line)
                if data.get("id") == req["id"]:
                    replies[req["id"]] = data
                    break
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        try:
            proc.wait(timeout=20)
        except Exception:
            proc.kill()

    tools = [t.get("name") for t in (replies.get(2, {}).get("result") or {}).get("tools") or []]
    formats = ((replies.get(3, {}).get("result") or {}).get("contents") or [{}])[0].get("text", "")
    detect = ((replies.get(4, {}).get("result") or {}).get("content") or [{}])[0].get("text", "")
    print("initialize:", bool(replies.get(1, {}).get("result")))
    print("tools:", tools)
    print("formats has pdf:", ".pdf" in formats)
    print("detect result:", detect[:200])
    ok = (bool(replies.get(1, {}).get("result")) and len(tools) >= 5
          and ".pdf" in formats and bool(detect) and "\"type\"" in detect)
    print("MCP", "OK" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
