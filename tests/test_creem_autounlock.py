# -*- coding: utf-8 -*-
"""Creem 自动解锁：claim/machine 解析、webhook 兜底、补单与机器找回。

Covers the live regression found on 2026-12-16: a real Creem payment completed
(`checkout.completed` stored the paid order) but the delivery carried no
`metadata`, so the claim stayed `pending` and the app never unlocked. The server
now also resolves the claim from `request_id` + the pending claim record, and
`/api/claim` / `/api/order` can reconcile a missed webhook against the Creem API.
"""
import hashlib
import hmac
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "app")):
    if _p not in sys.path:
        sys.path.insert(0, _p)
os.environ.setdefault("V3_DATA_DIR", tempfile.mkdtemp(prefix="v3_creem_ut_"))
import server  # noqa: E402

TOKEN = "a" * 32
MACHINE = "V3-AAAA-BBBB-CCCC-DDDD"
MACHINE2 = "V3-1111-2222-3333-4444"
CHECKOUT = "ch_test_paid_1"
SECRET = "whsec_test_secret"


@pytest.fixture(scope="module")
def httpd():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _http(base, path, method="GET", body=None, headers=None):
    req = urllib.request.Request(base + path, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"raw": raw}


def _seed_pending_claim(token=TOKEN, machine=MACHINE, checkout=CHECKOUT, plan="annual"):
    data = server._creem_orders_load()
    data.setdefault("claims", {})[token] = {
        "token": token, "product": plan, "plan": plan, "machine": machine,
        "status": "pending", "checkout_id": checkout,
        "created_at": "2026-12-16T05:50:07Z",
    }
    server._creem_orders_save(data)


def _event(*, checkout=CHECKOUT, claim=None, machine=None, request_id=None,
           event_id="evt_test_1", metadata_at="object", paid=True, amount=14900):
    obj = {
        "id": checkout,
        "object": "checkout",
        "status": "completed",
        "order": {"object": "order", "id": "ord_test_1", "product": "prod_252nxLgfi95cXw3pXzHPIu",
                  "amount": amount, "currency": "USD", "status": "paid" if paid else "pending"},
        "product": {"id": "prod_252nxLgfi95cXw3pXzHPIu", "object": "product"},
        "customer": {"id": "cust_test", "object": "customer", "email": "buyer@example.com"},
    }
    if request_id is not None:
        obj["request_id"] = request_id
    meta = {}
    if claim is not None:
        meta["claim"] = claim
    if machine is not None:
        meta["machine"] = machine
    if meta:
        if metadata_at == "object":
            obj["metadata"] = meta
        elif metadata_at == "order":
            obj["order"] = dict(obj["order"], metadata=meta)
        elif metadata_at == "checkout":
            obj["checkout"] = {"metadata": meta}
        elif metadata_at == "event_root":
            pass
    event = {"id": event_id, "eventType": "checkout.completed", "created_at": 1765850000000,
             "object": obj}
    if metadata_at == "event_root" and meta:
        event["metadata"] = meta
    return event


def _post_webhook(base, event, secret=SECRET):
    raw = json.dumps(event).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
    return _http(base, "/api/webhook", "POST", raw,
                 {"Content-Type": "application/json", "creem-signature": sig})


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    if server.CREEM_ORDERS_FILE.exists():
        server.CREEM_ORDERS_FILE.unlink()
    server._CLAIM_RECOVER_STATE.clear()
    monkeypatch.setattr(server, "CREEM_API_KEY", "creem_test_fake")
    monkeypatch.setattr(server, "CREEM_WEBHOOK_SECRET", SECRET)
    monkeypatch.setattr(server, "CREEM_PRODUCT_PLANS", {
        "prod_252nxLgfi95cXw3pXzHPIu": "annual",
        "prod_5jNO2LDdmb4Dccpz25Vz8j": "buyout",
    })
    calls = []

    def fake_issue(plan, machine="", expires=None):
        calls.append((plan, machine))
        return "V3.fake." + plan + "." + machine.replace("-", "")

    monkeypatch.setattr(server, "_issue_licence_key", fake_issue)
    yield calls


# ── payload parsing ──────────────────────────────────────────────────────────

def test_extract_metadata_from_object_order_event(monkeypatch):
    claims = {}
    for at in ("object", "order", "event_root"):
        ev = _event(claim=TOKEN, machine=MACHINE, metadata_at=at)
        ctx = server._creem_extract_claim_context(ev, ev["object"], claims)
        assert ctx["claim"] == TOKEN, at
        assert ctx["machine"] == MACHINE, at
        assert ctx["claim_source"] == "metadata", at
        assert ctx["machine_source"] == "metadata", at


def test_extract_falls_back_to_request_id_and_stored_claim():
    claims = {TOKEN: {"token": TOKEN, "machine": MACHINE, "plan": "annual", "status": "pending"}}
    ev = _event(request_id=TOKEN)  # no metadata at all
    ctx = server._creem_extract_claim_context(ev, ev["object"], claims)
    assert ctx["claim"] == TOKEN
    assert ctx["request_id"] == TOKEN
    assert ctx["claim_source"] == "request_id"
    assert ctx["machine"] == MACHINE
    assert ctx["machine_source"] == "stored"


def test_extract_prefers_stored_machine_on_conflict():
    claims = {TOKEN: {"token": TOKEN, "machine": MACHINE, "plan": "annual"}}
    ev = _event(claim=TOKEN, machine=MACHINE2, request_id=TOKEN)
    ctx = server._creem_extract_claim_context(ev, ev["object"], claims)
    assert ctx["machine"] == MACHINE
    assert ctx["machine_source"] == "stored"


def test_extract_ignores_invalid_claim_or_machine():
    ev = _event(claim="short", machine="V3-NOPE", request_id="bad")
    ctx = server._creem_extract_claim_context(ev, ev["object"], {})
    assert ctx["claim"] == ""
    assert ctx["machine"] == ""


def test_checkout_paid_detection():
    assert server._creem_checkout_paid({"status": "completed", "order": {"status": "paid"}})
    assert server._creem_checkout_paid(
        {"status": "completed", "order": {"status": "pending", "amount": 14900,
                                          "amount_paid": 14900, "amount_due": 0}})
    # 100% discount: amount_paid=0, amount_due=0, order.status=paid
    assert server._creem_checkout_paid(
        {"status": "completed", "order": {"status": "paid", "amount": 14900,
                                          "amount_paid": 0, "amount_due": 0}})
    assert not server._creem_checkout_paid({"status": "pending", "order": {"status": "pending"}})
    assert not server._creem_checkout_paid({"status": "completed", "order": {"status": "pending"}})


# ── webhook ──────────────────────────────────────────────────────────────────

def test_webhook_with_metadata_issues_bound_licence(httpd):
    _, base = httpd
    st, body = _post_webhook(base, _event(claim=TOKEN, machine=MACHINE))
    assert st == 200 and body.get("licence_issued") is True, body
    st, claim = _http(base, f"/api/claim?token={TOKEN}")
    assert claim["status"] == "paid" and claim["licence"].startswith("V3.fake.annual."), claim
    st, order = _http(base, f"/api/order?checkout_id={CHECKOUT}")
    assert order["licence_issued"] and order["bound"] and order["plan"] == "annual", order
    saved = server._creem_orders_load()
    assert saved["orders"][CHECKOUT]["machine"] == MACHINE


def test_webhook_without_metadata_uses_request_id_and_pending_claim(httpd):
    """The exact live failure: checkout.completed carried no metadata, only request_id."""
    _, base = httpd
    _seed_pending_claim()
    st, body = _post_webhook(base, _event(request_id=TOKEN, event_id="evt_nometa"))
    assert st == 200 and body.get("licence_issued") is True, body
    saved = server._creem_orders_load()
    assert saved["claims"][TOKEN]["status"] == "paid"
    assert saved["orders"][CHECKOUT]["licence_issued"] is True
    assert saved["orders"][CHECKOUT]["machine"] == MACHINE
    # diagnostics summary proves the payload shape we received
    log = (server._CREEM_WEBHOOK_LOG).read_text(encoding="utf-8").strip().splitlines()
    rec = json.loads(log[-1])
    assert rec["metadata_claim"] is False and rec["claim_source"] == "request_id"
    assert rec["machine_source"] == "stored"


def test_webhook_nested_metadata(httpd):
    _, base = httpd
    st, body = _post_webhook(base, _event(claim=TOKEN, machine=MACHINE, metadata_at="order"))
    assert st == 200 and body.get("licence_issued") is True, body
    assert server._creem_orders_load()["orders"][CHECKOUT]["machine"] == MACHINE


def test_webhook_manual_order_then_bind(httpd):
    _, base = httpd
    st, body = _post_webhook(base, _event(event_id="evt_manual"))
    assert st == 200 and body.get("licence_issued") is False, body
    saved = server._creem_orders_load()
    assert saved["orders"][CHECKOUT]["status"] == "paid"
    assert saved["orders"][CHECKOUT]["licence_issued"] is False
    # manual fallback: bind from order-complete page
    st, bound = _http(base, "/api/order/bind", "POST",
                      json.dumps({"checkout_id": CHECKOUT, "machine_code": MACHINE}).encode("utf-8"),
                      {"Content-Type": "application/json"})
    assert st == 200 and bound.get("ok") and bound.get("licence"), bound
    st, order = _http(base, f"/api/order?checkout_id={CHECKOUT}")
    assert order["licence_issued"] and order["bound"], order


def test_webhook_idempotent_replay_and_resend_recovery(httpd):
    _, base = httpd
    # 1) first delivery without metadata/claim: stored as paid, unbound
    st, body = _post_webhook(base, _event(event_id="evt_first"))
    assert st == 200 and body.get("licence_issued") is False
    # 2) claim exists now (e.g. pending claim recorded); Creem resends with a new event id
    _seed_pending_claim()
    st, body = _post_webhook(base, _event(request_id=TOKEN, event_id="evt_resend"))
    assert st == 200 and body.get("idempotent") is True and body.get("licence_issued") is True, body
    saved = server._creem_orders_load()
    lic = saved["orders"][CHECKOUT]["licence"]
    assert saved["claims"][TOKEN]["licence"] == lic
    # 3) replay of the resend is a duplicate and does not reissue
    st, body = _post_webhook(base, _event(request_id=TOKEN, event_id="evt_resend"))
    assert st == 200 and body.get("duplicate") is True
    assert server._creem_orders_load()["orders"][CHECKOUT]["licence"] == lic


def test_webhook_signing_failure_returns_500_without_recording(httpd, monkeypatch):
    _, base = httpd
    _seed_pending_claim()

    def boom(plan, machine="", expires=None):
        raise RuntimeError("issuer_key_missing")

    monkeypatch.setattr(server, "_issue_licence_key", boom)
    st, body = _post_webhook(base, _event(claim=TOKEN, machine=MACHINE, event_id="evt_fail"))
    assert st == 500 and "licence_issue_failed" in json.dumps(body), (st, body)
    saved = server._creem_orders_load()
    assert CHECKOUT not in saved["orders"] and "evt_fail" not in saved["events"]
    # key back: Creem retry succeeds
    monkeypatch.setattr(server, "_issue_licence_key",
                        lambda plan, machine="", expires=None: "V3.fake.retry." + machine.replace("-", ""))
    st, body = _post_webhook(base, _event(claim=TOKEN, machine=MACHINE, event_id="evt_fail"))
    assert st == 200 and body.get("licence_issued") is True, body


# ── claim lookup / reconcile ─────────────────────────────────────────────────

def test_claim_machine_lookup_and_pending(httpd, monkeypatch):
    _, base = httpd
    monkeypatch.setattr(server, "_creem_fetch_checkout", lambda cid: None)
    _seed_pending_claim()
    st, body = _http(base, f"/api/claim?machine_code={MACHINE}")
    assert st == 200 and body["status"] == "pending" and body["token"] == TOKEN, body
    st, body = _http(base, f"/api/claim?machine_code={MACHINE2}")
    assert st == 200 and body["status"] == "unknown", body
    # pay it, then lookup by machine returns the paid licence (works after app restart)
    st, _ = _post_webhook(base, _event(claim=TOKEN, machine=MACHINE, event_id="evt_paid"))
    st, body = _http(base, f"/api/claim?machine_code={MACHINE}")
    assert body["status"] == "paid" and body["licence"] and body["token"] == TOKEN, body


def test_claim_requires_token_or_machine(httpd):
    _, base = httpd
    st, body = _http(base, "/api/claim")
    assert st == 400 and body["error"]["code"] == "bad_request", body


def test_claim_reconcile_recovers_missed_webhook(httpd, monkeypatch):
    _, base = httpd
    _seed_pending_claim()
    calls = []

    def fake_fetch(checkout_id):
        calls.append(checkout_id)
        return {
            "id": checkout_id, "status": "completed",
            "order": {"id": "ord_recovered", "status": "paid", "amount": 14900,
                      "currency": "USD", "product": "prod_252nxLgfi95cXw3pXzHPIu"},
            "customer": {"email": "buyer@example.com"},
            "product": {"id": "prod_252nxLgfi95cXw3pXzHPIu"},
            "metadata": {"claim": TOKEN, "machine": MACHINE, "product": "annual"},
        }

    monkeypatch.setattr(server, "_creem_fetch_checkout", fake_fetch)
    st, body = _http(base, f"/api/claim?token={TOKEN}")
    assert st == 200 and body["status"] == "paid" and body.get("licence"), body
    assert calls == [CHECKOUT]
    saved = server._creem_orders_load()
    assert saved["orders"][CHECKOUT]["fulfilled_by"] == "reconcile"
    assert saved["orders"][CHECKOUT]["machine"] == MACHINE
    assert saved["orders"][CHECKOUT]["order_id"] == "ord_recovered"
    assert saved["claims"][TOKEN]["licence"] == saved["orders"][CHECKOUT]["licence"]
    # already paid: subsequent polls do not hit the Creem API again
    st, body = _http(base, f"/api/claim?token={TOKEN}")
    assert body["status"] == "paid" and len(calls) == 1


def test_claim_reconcile_not_paid_stays_pending_and_rate_limited(httpd, monkeypatch):
    _, base = httpd
    _seed_pending_claim()
    calls = []

    def fake_fetch(checkout_id):
        calls.append(checkout_id)
        return {"id": checkout_id, "status": "pending",
                "order": {"status": "pending", "amount": 14900}}

    monkeypatch.setattr(server, "_creem_fetch_checkout", fake_fetch)
    st, body = _http(base, f"/api/claim?token={TOKEN}")
    assert body["status"] == "pending", body
    st, body = _http(base, f"/api/claim?token={TOKEN}")
    assert body["status"] == "pending" and len(calls) == 1, calls  # rate-limited


def test_order_reconcile_recovers_missed_webhook(httpd, monkeypatch):
    _, base = httpd
    data = server._creem_orders_load()
    data["orders"][CHECKOUT] = {
        "checkout_id": CHECKOUT, "order_id": "ord_test_1", "plan": "annual",
        "status": "paid", "licence": "", "licence_issued": False, "machine": "", "claim": "",
        "email": "buyer@example.com", "amount": 14900, "currency": "USD",
        "created_at": "2026-12-16T05:50:50Z",
    }
    server._creem_orders_save(data)
    _seed_pending_claim()

    def fake_fetch(checkout_id):
        return {"id": checkout_id, "status": "completed",
                "order": {"id": "ord_test_1", "status": "paid", "amount": 14900,
                          "currency": "USD", "product": "prod_252nxLgfi95cXw3pXzHPIu"},
                "customer": {"email": "buyer@example.com"},
                "product": {"id": "prod_252nxLgfi95cXw3pXzHPIu"},
                "metadata": {"claim": TOKEN, "machine": MACHINE, "product": "annual"}}

    monkeypatch.setattr(server, "_creem_fetch_checkout", fake_fetch)
    st, order = _http(base, f"/api/order?checkout_id={CHECKOUT}")
    assert st == 200 and order["licence_issued"] and order["bound"] and order.get("licence"), order
    st, claim = _http(base, f"/api/claim?token={TOKEN}")
    assert claim["status"] == "paid" and claim["licence"] == order["licence"]


def test_order_without_related_claim_stays_unbound(httpd, monkeypatch):
    _, base = httpd
    data = server._creem_orders_load()
    data["orders"][CHECKOUT] = {
        "checkout_id": CHECKOUT, "plan": "annual", "status": "paid",
        "licence": "", "licence_issued": False, "machine": "", "claim": "",
    }
    server._creem_orders_save(data)
    monkeypatch.setattr(server, "_creem_fetch_checkout",
                        lambda cid: (_ for _ in ()).throw(AssertionError("should not fetch")))
    st, order = _http(base, f"/api/order?checkout_id={CHECKOUT}")
    assert st == 200 and order["status"] == "paid" and not order["licence_issued"], order
