"""Sign a local V3_APP update manifest (Ed25519)."""
import base64, hashlib, json, sys
from pathlib import Path
from cryptography.hazmat.primitives import serialization

ROOT = Path(__file__).resolve().parent.parent
PRIVATE = ROOT / "license" / "issuer_private.pem"


def main():
    package = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "packaging" / "dist" / "V3_APP.zip"
    version = sys.argv[2] if len(sys.argv) > 2 else "3.0.1"
    payload = {"product": "V3_APP", "version": version,
               "file": package.name,
               "sha256": hashlib.sha256(package.read_bytes()).hexdigest() if package.is_file() else "",
               "notes": "V3_APP signed update"}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    priv = serialization.load_pem_private_key(PRIVATE.read_bytes(), password=None)
    sig = priv.sign(raw)
    token = "V3U." + base64.urlsafe_b64encode(raw).decode().rstrip("=") + "." + base64.urlsafe_b64encode(sig).decode().rstrip("=")
    (ROOT / "update_manifest.json").write_text(json.dumps({"token": token, **payload}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(ROOT / "update_manifest.json")


if __name__ == "__main__":
    main()
