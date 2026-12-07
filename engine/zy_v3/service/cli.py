"""V3 CLI：detect / redact / verify / packs / version。

退出码：0 成功；2 复检失败；3 不支持格式；4 解析失败；5 其他。
"""
from __future__ import annotations

import argparse
import json
import sys

from .. import __version__


def _print(obj, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    else:
        if isinstance(obj, dict):
            for k, v in obj.items():
                print(f"{k}: {v}")
        else:
            print(obj)


def _code_for(result) -> int:
    if result.ok:
        return 0
    reasons = set(getattr(result, "reasons", []) or [])
    if reasons & {"unsupported_format", "unsupported_output"}:
        return 3
    if reasons & {"encrypted_document", "corrupt_document", "ingest_failed"}:
        return 4
    return 2


def cmd_detect(args) -> int:
    from ..ingest import ingest
    from ..detect import detect
    doc = ingest(args.file, locale=args.locale)
    entities = detect(doc, pack_ids=args.packs, profile=args.profile,
                      locale=args.locale)
    out = {
        "file": args.file,
        "fmt": doc.fmt,
        "char_count": doc.char_count(),
        "pages": len(doc.pages),
        "entities": [
            {"etype": e.etype, "value": e.value, "tier": e.tier,
             "status": e.status, "confidence": e.confidence,
             "spans": len(e.spans), "rule_id": e.rule_id}
            for e in entities
        ],
    }
    _print(out, args.json)
    return 0


def cmd_redact(args) -> int:
    from .jobs import JobManager
    manager = JobManager(args.root)
    result = manager.run(args.source, args.output, mode=args.mode,
                         profile=args.profile, locale=args.locale,
                         pack_ids=args.packs,
                         allow_empty=getattr(args, "allow_empty", False))
    _print(result, args.json)
    return 0 if result.get("ok") else _code_from_payload(result)

def _code_from_payload(payload: dict) -> int:
    reasons = set(payload.get("reasons") or [])
    if reasons & {"unsupported_format", "unsupported_output"}:
        return 3
    if reasons & {"encrypted_document", "corrupt_document", "ingest_failed"}:
        return 4
    return 2


def cmd_verify(args) -> int:
    from ..ingest import ingest
    from ..detect import detect
    from ..policy import decide
    from ..verify import verify
    from ..contracts import Decision

    doc = ingest(args.source, locale=args.locale)
    entities = [e for e in detect(doc, profile=args.profile, locale=args.locale)
                if e.status != "rejected"]
    for i, e in enumerate(entities):
        if not e.id:
            e.id = f"e{i:04d}"
    decisions = decide(entities, profile=args.profile, mode="human")
    value_map = {e.value: decisions[e.id] for e in entities if e.id in decisions}
    result = verify(doc, args.output, entities, value_map, "human")
    _print({"ok": result.ok, "residual": result.residual,
            "reasons": result.reasons, "coverage": result.coverage,
            "checks": result.checks}, args.json)
    return 0 if result.ok else 2


def cmd_packs(args) -> int:
    from ..detect import available_packs, load_packs
    packs = load_packs()
    _print({"packs": available_packs(),
            "rules": {k: len(v.get("rules") or []) for k, v in packs.items()}},
           args.json)
    return 0


def cmd_models(args) -> int:
    from ..detect.modelpack import status
    data = status()
    _print(data, args.json)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="zy_v3", description="ZY V3 local redaction engine")
    sub = p.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("detect", help="detect entities")
    d.add_argument("--json", action="store_true")
    d.add_argument("file")
    d.add_argument("--profile", default="baseline")
    d.add_argument("--locale", default="en-US")
    d.add_argument("--packs", nargs="*", default=None)
    d.set_defaults(func=cmd_detect)

    r = sub.add_parser("redact", help="redact a file")
    r.add_argument("--json", action="store_true")
    r.add_argument("source")
    r.add_argument("output")
    r.add_argument("--mode", choices=["human", "ai"], default="human")
    r.add_argument("--profile", default="baseline")
    r.add_argument("--locale", default="en-US")
    r.add_argument("--packs", nargs="*", default=None)
    r.add_argument("--allow-empty", action="store_true",
                   help="allow delivery when no entities detected (records review)")
    r.add_argument("--root", default="out")
    r.set_defaults(func=cmd_redact)

    v = sub.add_parser("verify", help="verify an output against source entities")
    v.add_argument("--json", action="store_true")
    v.add_argument("source")
    v.add_argument("output")
    v.add_argument("--profile", default="baseline")
    v.add_argument("--locale", default="en-US")
    v.set_defaults(func=cmd_verify)

    pk = sub.add_parser("packs", help="list rule packs")
    pk.add_argument("--json", action="store_true")
    pk.set_defaults(func=cmd_packs)

    md = sub.add_parser("models", help="list NER model packs")
    md.add_argument("--json", action="store_true")
    md.set_defaults(func=cmd_models)

    ver = sub.add_parser("version", help="print version")
    ver.set_defaults(func=lambda a: (print(__version__), 0)[1])
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args) or 0)


if __name__ == "__main__":
    sys.exit(main())
