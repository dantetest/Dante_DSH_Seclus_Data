"""Offline V3 license issuer (Ed25519).
Usage: python license/issue.py PLAN DAYS [MACHINE]
"""
import base64, datetime, json, sys
from pathlib import Path
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "license" / "issuer_private.pem"


def main():
    plan = sys.argv[1] if len(sys.argv) > 1 else "pro"
    days = int(sys.argv[2]) if len(sys.argv) > 2 else 365
    machine = sys.argv[3] if len(sys.argv) > 3 else ""
    payload = {"product": "V3_APP", "plan": plan,
               "expires": (datetime.datetime.now() + datetime.timedelta(days=days)).isoformat(timespec="seconds"),
               "machine": machine}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    priv = serialization.load_pem_private_key(PRIVATE.read_bytes(), password=None)
    sig = priv.sign(raw)
    key = "V3." + base64.urlsafe_b64encode(raw).decode().rstrip("=") + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")
    print(key)


if __name__ == "__main__":
    main()
