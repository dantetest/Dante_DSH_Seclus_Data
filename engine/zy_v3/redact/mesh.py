"""Mesh redaction: metadata text + coordinate-offset recentering."""
from __future__ import annotations

import struct
from pathlib import Path

from ..contracts import Decision, Document, ExportResult


def _rep(dec: Decision, value: str, mode: str) -> str:
    if mode == "human" or getattr(dec, "strategy", "black") in ("black", "mask"):
        return "█" * len(value)
    return str(getattr(dec, "replacement", None) or ("█" * len(value)))


def _recenter_obj(text: str) -> tuple[str, str | None]:
    lines = text.splitlines()
    verts = []
    for line in lines:
        if line.startswith("v "):
            parts = line.split()
            if len(parts) >= 4:
                try:
                    verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
                except ValueError:
                    pass
    if not verts:
        return text, None
    center = [(min(v[i] for v in verts) + max(v[i] for v in verts)) / 2
              for i in range(3)]
    out = []
    for line in lines:
        if line.startswith("v "):
            parts = line.split()
            if len(parts) >= 4:
                try:
                    parts[1] = f"{float(parts[1]) - center[0]:.6f}"
                    parts[2] = f"{float(parts[2]) - center[1]:.6f}"
                    parts[3] = f"{float(parts[3]) - center[2]:.6f}"
                except ValueError:
                    pass
            out.append(" ".join(parts))
        else:
            out.append(line)
    return "\n".join(out) + "\n", "OBJ coordinates recentered"


def _recenter_ply_ascii(text: str) -> tuple[str, str | None]:
    lines = text.splitlines()
    if not any(l.strip().lower() == "format ascii 1.0" for l in lines[:12]):
        return text, "PLY binary geometry recenter not implemented; metadata only"
    try:
        end = next(i for i, l in enumerate(lines) if l.strip().lower() == "end_header")
    except StopIteration:
        return text, None
    nverts = 0
    for line in lines[:end]:
        parts = line.split()
        if len(parts) >= 3 and parts[0] == "element" and parts[1] == "vertex":
            nverts = int(parts[2]); break
    if nverts <= 0 or end + nverts > len(lines):
        return text, None
    verts = []
    for i in range(end + 1, end + 1 + nverts):
        parts = lines[i].split()
        if len(parts) >= 3:
            try: verts.append([float(parts[0]), float(parts[1]), float(parts[2])])
            except ValueError: pass
    if not verts:
        return text, None
    center = [(min(v[i] for v in verts) + max(v[i] for v in verts)) / 2 for i in range(3)]
    for i in range(end + 1, end + 1 + nverts):
        parts = lines[i].split()
        if len(parts) >= 3:
            try:
                parts[0] = f"{float(parts[0]) - center[0]:.6f}"
                parts[1] = f"{float(parts[1]) - center[1]:.6f}"
                parts[2] = f"{float(parts[2]) - center[2]:.6f}"
            except ValueError: pass
            lines[i] = " ".join(parts)
    return "\n".join(lines) + "\n", "PLY coordinates recentered"


def _recenter_stl(raw: bytes) -> tuple[bytes, str | None]:
    if len(raw) < 84:
        return raw, None
    count = struct.unpack_from("<I", raw, 80)[0]
    if 84 + count * 50 > len(raw):
        return raw, None
    pts = []
    for i in range(count):
        pts.extend(struct.unpack_from("<9f", raw, 84 + i * 50 + 12))
    if not pts:
        return raw, None
    xs, ys, zs = pts[0::3], pts[1::3], pts[2::3]
    center = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2,
              (min(zs) + max(zs)) / 2)
    out = bytearray(raw)
    for i in range(count):
        off = 84 + i * 50 + 12
        tri = list(struct.unpack_from("<9f", out, off))
        for j in range(0, 9, 3):
            tri[j] -= center[0]
            tri[j + 1] -= center[1]
            tri[j + 2] -= center[2]
        struct.pack_into("<9f", out, off, *tri)
    return bytes(out), "STL coordinates recentered"


def _recenter_glb(raw: bytes) -> tuple[bytes, str | None]:
    """Recenter GLB POSITION accessors (float32 VEC3, common buffer views)."""
    try:
        import json
        magic, version, _total = struct.unpack_from("<III", raw, 0)
        off = 12
        chunks = []
        while off + 8 <= len(raw):
            clen, ctype = struct.unpack_from("<II", raw, off)
            data = raw[off + 8:off + 8 + clen]
            chunks.append((ctype, data))
            off += 8 + clen
        json_chunk = next((d for t, d in chunks if t == 0x4E4F534A), None)
        bin_chunk = next((d for t, d in chunks if t == 0x004E4942), None)
        if json_chunk is None or bin_chunk is None:
            return raw, None
        doc = json.loads(json_chunk.decode("utf-8", "ignore"))
        accessors = doc.get("accessors") or []
        views = doc.get("bufferViews") or []
        positions = set()
        for mesh in doc.get("meshes") or []:
            for prim in mesh.get("primitives") or []:
                idx = (prim.get("attributes") or {}).get("POSITION")
                if isinstance(idx, int) and 0 <= idx < len(accessors):
                    positions.add(idx)
        if not positions:
            return raw, None
        bin_data = bytearray(bin_chunk)
        centers = []
        ranges = []
        for idx in positions:
            acc = accessors[idx]
            if acc.get("componentType") != 5126 or acc.get("type") != "VEC3":
                continue
            count = int(acc.get("count") or 0)
            bv = views[int(acc.get("bufferView") or -1)] if acc.get("bufferView") is not None else {}
            base = int(bv.get("byteOffset") or 0) + int(acc.get("byteOffset") or 0)
            stride = int(bv.get("byteStride") or 12)
            if count <= 0 or base + (count - 1) * stride + 12 > len(bin_data):
                continue
            pts = [struct.unpack_from("<3f", bin_data, base + i * stride) for i in range(count)]
            xs, ys, zs = [p[0] for p in pts], [p[1] for p in pts], [p[2] for p in pts]
            centers.append(((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2,
                            (min(zs) + max(zs)) / 2))
            ranges.append((base, count, stride))
        if not centers:
            return raw, None
        cx = sum(c[0] for c in centers) / len(centers)
        cy = sum(c[1] for c in centers) / len(centers)
        cz = sum(c[2] for c in centers) / len(centers)
        for base, count, stride in ranges:
            for i in range(count):
                x, y, z = struct.unpack_from("<3f", bin_data, base + i * stride)
                struct.pack_into("<3f", bin_data, base + i * stride,
                                 x - cx, y - cy, z - cz)
        new_json = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        new_json += b" " * ((-len(new_json)) % 4)
        bin_data += b"\x00" * ((-len(bin_data)) % 4)
        body = struct.pack("<II", len(new_json), 0x4E4F534A) + new_json
        body += struct.pack("<II", len(bin_data), 0x004E4942) + bin_data
        return struct.pack("<III", magic, version, 12 + len(body)) + body, "GLB positions recentered"
    except Exception:
        return raw, None


def write(doc: Document, value_map: dict[str, Decision], output: str,
          mode: str) -> ExportResult:
    src, out = Path(doc.source), Path(output)
    fmt = src.suffix.lower()
    pairs = [(v, _rep(d, v, mode)) for v, d in value_map.items() if v]
    warnings: list[str] = []
    try:
        raw = src.read_bytes()
        if fmt in (".obj", ".ply"):
            text = None
            for enc in ("utf-8", "gb18030", "latin-1"):
                try:
                    text = raw.decode(enc)
                    break
                except Exception:
                    continue
            if text is None:
                raise RuntimeError("decode_failed")
            if fmt == ".obj":
                text, msg = _recenter_obj(text)
                if msg:
                    warnings.append(msg)
            elif fmt == ".ply":
                text, msg = _recenter_ply_ascii(text)
                if msg:
                    warnings.append(msg)
            for value, rep in pairs:
                text = text.replace(value, rep)
            out.write_bytes(text.encode("utf-8"))
        elif fmt == ".stl":
            raw, msg = _recenter_stl(raw)
            if msg:
                warnings.append(msg)
            header = raw[:80]
            text = header.decode("utf-8", "replace")
            for value, rep in pairs:
                text = text.replace(value, rep)
            new_header = text.encode("utf-8")[:80].ljust(80, b" ")
            out.write_bytes(new_header + raw[80:])
        elif fmt == ".glb":
            raw, geo_msg = _recenter_glb(raw)
            if geo_msg:
                warnings.append(geo_msg)
            magic, version, _total = struct.unpack_from("<III", raw, 0)
            json_len = struct.unpack_from("<I", raw, 12)[0]
            payload = raw[20:20 + json_len].decode("utf-8", "ignore")
            for value, rep in pairs:
                payload = payload.replace(value, rep)
            new_json = payload.encode("utf-8")
            new_json += b" " * ((-len(new_json)) % 4)
            rest = raw[20 + json_len:]
            body = struct.pack("<II", len(new_json), 0x4E4F534A) + new_json + rest
            out.write_bytes(struct.pack("<III", magic, version, 12 + len(body)) + body)
        else:
            raise RuntimeError("unsupported_mesh")
        return ExportResult(ok=out.is_file(), output=str(out),
                            method="mesh-metadata", warnings=warnings)
    except Exception as exc:  # noqa: BLE001
        return ExportResult(ok=False, output=str(out), method="mesh-metadata",
                            warnings=[f"{type(exc).__name__}: {exc}"],
                            meta={"reason": "export_failed"})
