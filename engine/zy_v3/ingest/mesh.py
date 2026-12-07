"""Minimal 3D mesh metadata ingest for ZY V3.

Supports OBJ/PLY/STL/GLB text metadata (comments, object names, headers,
asset extras). Geometry is not loaded; this mirrors production's metadata-only
approach and keeps the file layout intact.
"""
from __future__ import annotations

import json
import os
import struct
from pathlib import Path

from zy_v3.contracts import Block, Document, Page


def _text_lines(data: bytes, limit: int = 4000):
    for enc in ("utf-8", "gb18030", "latin-1"):
        try:
            return data.decode(enc).splitlines()[:limit]
        except Exception:
            continue
    return []


def parse(path: str) -> Document:
    source = os.fspath(path)
    ext = Path(source).suffix.lower()
    raw = Path(source).read_bytes()
    blocks: list[Block] = []
    mesh_format = ext.lstrip(".")
    if ext in (".obj", ".ply"):
        for i, line in enumerate(_text_lines(raw)):
            text = line.strip()
            if ext == ".obj" and text.startswith(("#", "o ", "g ", "usemtl", "mtllib")):
                blocks.append(Block(id=f"mesh:line{i}", text=text, page=0, kind="text"))
            elif ext == ".ply" and (text.startswith(("comment", "obj_info")) or
                                    (i < 40 and text and not text.startswith("element"))):
                blocks.append(Block(id=f"mesh:line{i}", text=text, page=0, kind="text"))
    elif ext == ".stl":
        header = raw[:80].decode("utf-8", "replace").replace("\x00", " ").strip()
        if header:
            blocks.append(Block(id="mesh:header", text=header, page=0, kind="text"))
    elif ext == ".glb":
        try:
            json_len = struct.unpack_from("<I", raw, 12)[0]
            payload = json.loads(raw[20:20 + json_len].decode("utf-8", "ignore"))
            def walk(obj):
                if isinstance(obj, dict):
                    for key, val in obj.items():
                        if key in ("name", "copyright", "extras") and isinstance(val, str) and val:
                            blocks.append(Block(id=f"mesh:glb:{len(blocks)}", text=val,
                                                page=0, kind="text"))
                        walk(val)
                elif isinstance(obj, list):
                    for item in obj:
                        walk(item)
            walk(payload)
        except Exception:
            pass
    page = Page(index=0, width=0.0, height=0.0, blocks=blocks,
                has_text=bool(blocks))
    return Document(source=source, fmt="mesh", pages=[page],
                    meta={"parser": "mesh-metadata", "mesh_format": mesh_format,
                          "ocr_used": False})
