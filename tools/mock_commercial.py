"""Local mock commercial service for V3_APP development.

Run:
    python tools/mock_commercial.py

Then start V3_APP with:
    set V3_COMMERCIAL_URL=http://127.0.0.1:8787

This is NOT a payment integration. It implements the same catalog/order/license
contract as the future overseas service so the client can be tested end-to-end.
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
PRIVATE_KEY = ROOT / "license" / "issuer_private.pem"
MACHINE_RE = re.compile(r"^V3-[A-F0-9]{4}(?:-[A-F0-9]{4}){3}$")
ORDERS: dict[str, dict] = {}
LOCK = threading.Lock()

SKUS = {
    "personal": {
        "id": "personal", "name": "个人版", "edition": "个人版",
        "term": "annual", "term_label": "/ 年", "price_cents": 29900,
        "devices": 1, "renewal_price_cents": 19900,
        "features": ["本地脱敏", "回件还原", "离线授权"],
    },
}


def _json(handler: BaseHTTPRequestHandler, obj: dict, status: int = 200) -> None:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Access-Control-Allow-Origin", "*")
    handler.send_header("Access-Control-Allow-Headers", "Content-Type")
    handler.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(body)


def _license(machine: str, plan: str = "personal", days: int = 365) -> str:
    from cryptography.hazmat.primitives import serialization
    payload = {
        "product": "V3_APP",
        "plan": plan,
        "edition": plan,
        "machine": machine,
        "expires": (dt.datetime.now() + dt.timedelta(days=days)).isoformat(timespec="seconds"),
        "term": "subscription",
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    priv = serialization.load_pem_private_key(PRIVATE_KEY.read_bytes(), password=None)
    sig = priv.sign(raw)
    return ("V3." + base64.urlsafe_b64encode(raw).decode().rstrip("=")
            + "." + base64.urlsafe_b64encode(sig).decode().rstrip("="))


class Handler(BaseHTTPRequestHandler):
    server_version = "V3MockCommercial/0.1"

    def log_message(self, fmt, *args):
        return

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
        except Exception:
            return {}

    def do_OPTIONS(self):
        _json(self, {})

    def do_GET(self):
        url = urlparse(self.path)
        if url.path == "/api/catalog":
            return _json(self, {"skus": list(SKUS.values())})
        m = re.fullmatch(r"/api/orders/([^/]+)", url.path)
        if m:
            order = ORDERS.get(m.group(1))
            if not order:
                return _json(self, {"error": {"code": "order_not_found", "message": "order not found"}}, 404)
            if url.query and "token=" in url.query:
                token = url.query.split("token=", 1)[1].split("&", 1)[0]
                if token != order["order_token"]:
                    return _json(self, {"error": {"code": "order_token_invalid", "message": "bad token"}}, 403)
            out = {"order_no": order["order_no"], "status": order["status"],
                   "sku": order["sku"], "expires_at": order["expires_at"]}
            if order["status"] == "paid" and order.get("license"):
                out["license"] = {"text": order["license"]}
            return _json(self, out)
        return _json(self, {"error": {"code": "not_found", "message": "not found"}}, 404)

    def do_POST(self):
        url = urlparse(self.path)
        body = self._body()
        if url.path == "/api/orders":
            machine = str(body.get("machine_code") or "").strip().upper()
            if not MACHINE_RE.match(machine):
                return _json(self, {"error": {"code": "machine_code_invalid",
                                              "message": "bad machine code"}}, 400)
            sku = str(body.get("sku") or "personal")
            if sku not in SKUS:
                return _json(self, {"error": {"code": "sku_invalid", "message": "bad sku"}}, 400)
            order_no = "MOCK-" + secrets.token_hex(6).upper()
            token = secrets.token_urlsafe(18)
            expires_at = (dt.datetime.now() + dt.timedelta(minutes=15)).isoformat(timespec="seconds")
            qr = ('<svg xmlns="http://www.w3.org/2000/svg" width="220" height="220">'
                  '<rect width="220" height="220" fill="#fff"/>'
                  '<rect x="10" y="10" width="200" height="200" fill="none" stroke="#111" stroke-width="4"/>'
                  '<text x="110" y="105" text-anchor="middle" font-size="16" fill="#111">MOCK PAY</text>'
                  '<text x="110" y="130" text-anchor="middle" font-size="12" fill="#555">local test order</text></svg>')
            with LOCK:
                ORDERS[order_no] = {
                    "order_no": order_no, "order_token": token, "sku": sku,
                    "machine": machine, "status": "pending",
                    "expires_at": expires_at, "license": "",
                }
            return _json(self, {
                "order_no": order_no, "order_token": token, "sku": sku,
                "subject": "V3 个人版（Mock）", "amount_cents": SKUS[sku]["price_cents"],
                "qr_svg": qr, "pay_url": "", "qr_pay_mode": "mock",
                "expires_at": expires_at, "mock_available": True,
            })
        m = re.fullmatch(r"/api/mock/pay", url.path)
        if m:
            order_no = str(body.get("order_no") or "")
            order = ORDERS.get(order_no)
            if not order:
                return _json(self, {"error": {"code": "order_not_found", "message": "order not found"}}, 404)
            if body.get("order_token") and body.get("order_token") != order["order_token"]:
                return _json(self, {"error": {"code": "order_token_invalid", "message": "bad token"}}, 403)
            if order["status"] != "paid":
                order["license"] = _license(order["machine"])
                order["status"] = "paid"
            return _json(self, {"order_no": order_no, "status": "paid",
                                "license": {"text": order["license"]}})
        return _json(self, {"error": {"code": "not_found", "message": "not found"}}, 404)


if __name__ == "__main__":
    if not PRIVATE_KEY.is_file():
        raise SystemExit(f"missing dev signing key: {PRIVATE_KEY}")
    print("V3 mock commercial: http://127.0.0.1:8787")
    ThreadingHTTPServer(("127.0.0.1", 8787), Handler).serve_forever()
