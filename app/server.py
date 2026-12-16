"""V3_APP: independent workbench backend for the ZY V3 engine.

No imports from Sanitized_Data. The production UI in app/web is served as-is;
this module implements the subset of the job API used by that UI.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

if getattr(sys, "frozen", False):
    # PyInstaller onedir: modules live in the PYZ, bundled data under _MEIPASS.
    ROOT = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
else:
    ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
WEB = ROOT / "app" / "web"

# Friendly-URL aliases: the site links hyphenated and nested paths, while the files
# on disk use flat underscore names. Resolved before the static handler opens a file.
PAGE_ALIASES = {
    "/en/support-matrix": "/en/support_matrix.html",
    "/en/what-is": "/en/what_is.html",
    "/en/what-is/two-exits": "/en/what_is_two_exits.html",
    "/en/what-is/rename-vs-redact": "/en/what_is_rename_vs_redact.html",
    "/en/what-is/ai-on-renamed": "/en/what_is_ai_on_renamed.html",
    "/en/what-is/file-upload": "/en/what_is_file_upload.html",
    "/en/for/lawyers": "/en/for_lawyers.html",
    "/en/for/medical": "/en/for_medical.html",
    "/en/for/geo": "/en/for_geo.html",
    "/support-matrix": "/support_matrix.html",
    "/what-is": "/what_is.html",
    "/what-is/two-exits": "/what_is_two_exits.html",
    "/what-is/rename-vs-redact": "/what_is_rename_vs_redact.html",
    "/what-is/ai-on-renamed": "/what_is_ai_on_renamed.html",
    "/what-is/file-upload": "/what_is_file_upload.html",
    "/for/lawyers": "/for_lawyers.html",
    "/for/medical": "/for_medical.html",
    "/for/geo": "/for_geo.html",
}

# 发布/更新目录：latest.json 与 4 个安装包放在同一个 updates/ 目录（与国内版 sd 一致）。
# 该目录不进 git（见 .gitignore）；部署时先传 4 个包、最后传 latest.json。git pull 不改动它，
# 所以页面/服务端即使已更新，更新清单仍指向服务器上实际存在的包，不会出现「git pull 后下载 404」。
UPDATES = ROOT / "updates"
# 兼容旧部署（v3.1.3 初期把包放在 dl/）：/dl/<kind> 仍可用，按 updates/latest.json 的资产名解析，
# 找不到清单时再退回按 VERSION 推导的旧 dl/ 文件名。新部署只需 updates/。
LEGACY_DL = ROOT / "dl"
DL_ALIASES = {
    "/dl/installer": "windows_installer",
    "/dl/portable": "windows_portable",
    "/dl/mac-arm64": "macos_arm64",
    "/dl/mac-x64": "macos_x64",
}
_UPDATE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
ENGINE = ROOT / "engine"
sys.path.insert(0, str(ENGINE))

# Desktop builds keep user data outside the install directory (read-only or
# wiped on upgrade). The launcher sets V3_DATA_DIR before importing this module.
_DATA_ENV = str(os.environ.get("V3_DATA_DIR") or "").strip()
DATA = Path(_DATA_ENV).expanduser() if _DATA_ENV else ROOT / "data"
UPLOADS = DATA / "uploads"
EXPORTS = DATA / "exports"
CACHE = DATA / "cache"
AUDIT = DATA / "audit.jsonl"
MAPPINGS = DATA / "mappings"
RESTORES = DATA / "restores"
RESTORE_FILES: dict[str, dict] = {}
LICENSE_FILE = DATA / "license.json"
for _p in (MAPPINGS, RESTORES):
    _p.mkdir(parents=True, exist_ok=True)
for p in (UPLOADS, EXPORTS, CACHE):
    p.mkdir(parents=True, exist_ok=True)

from zy_v3.pipeline import process  # noqa: E402
from zy_v3.contracts import Entity, Span  # noqa: E402

PORT = int(os.environ.get("V3_APP_PORT", "8761"))
HOST = os.environ.get("V3_APP_HOST", "127.0.0.1")
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_PUBLIC_ENV = os.environ.get("V3_PUBLIC_SITE")
if _PUBLIC_ENV is None or str(_PUBLIC_ENV).strip() == "":
    # Binding a server to a public interface means the marketing site, not the
    # local desktop workbench. Keep 127.0.0.1 for the local product.
    PUBLIC_SITE = str(HOST).strip().lower() not in _LOOPBACK_HOSTS
else:
    PUBLIC_SITE = str(_PUBLIC_ENV).strip().lower() not in ("0", "false", "no", "off")
# Desktop launcher sets V3_DESKTOP=1: the window should open the workbench at "/"
# (index.html uses relative asset URLs, so it must be served from the web root).
DESKTOP_MODE = str(os.environ.get("V3_DESKTOP", "")).strip().lower() in (
    "1", "true", "yes", "on")
LOCALE_ALIASES = {
    "zh-hans": "zh-Hans", "zh-cn": "zh-Hans", "zh-sg": "zh-Hans",
    "zh": "zh-Hans", "zh-hant": "zh-Hant", "zh-tw": "zh-Hant",
    "zh-hk": "zh-HK", "zh-mo": "zh-HK", "en": "en-US",
    "en-us": "en-US", "en-gb": "en-US",
    "en-sg": "en-SG", "en-hk": "en-HK", "en-my": "en-MY",
}


def _norm_locale(value: object) -> str:
    raw = str(value or "").strip().lower().replace("_", "-")
    return LOCALE_ALIASES.get(raw, "zh-Hans")


def _app_version() -> str:
    """Version comes from the repo-root VERSION file (single source for builds)."""
    for candidate in (ROOT / "VERSION", Path(getattr(sys, "_MEIPASS", ROOT)) / "VERSION"):
        try:
            text = candidate.read_text(encoding="utf-8").strip()
        except Exception:
            continue
        if text:
            return text.splitlines()[0].strip()
    return "3.0.0"


# 客户端在线更新（/updates/latest.json）：见 app/updater.py 与 docs/ops/auto-update.md
from updater import UpdateManager  # noqa: E402
from proc_util import hidden_process_kwargs  # noqa: E402

UPDATE = UpdateManager(DATA, _app_version())


def _load_updates_manifest() -> dict | None:
    """读取 updates/latest.json（与离线包同目录，不进 git，随部署上传）。"""
    try:
        data = json.loads((UPDATES / "latest.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("assets"), dict):
        return None
    return data


def _update_asset_name_from_manifest(manifest: dict | None, key: str) -> str:
    if not manifest or not key:
        return ""
    raw = (manifest.get("assets") or {}).get(key)
    if not isinstance(raw, dict):
        return ""
    name = str(raw.get("name") or "").strip()
    return name if _UPDATE_NAME_RE.match(name) else ""


def _legacy_dl_name(alias: str) -> str:
    """旧 /dl/* 在没有 latest.json 时的兜底文件名（按 VERSION 推导，仅过渡兼容）。"""
    version = _app_version()
    table = {
        "/dl/installer": f"Seclus_Data_Setup_{version}_x64.exe",
        "/dl/portable": f"Seclus_Data-{version}-win64-portable.zip",
        "/dl/mac-arm64": f"Seclus_Data-{version}-arm64.dmg",
        "/dl/mac-x64": f"Seclus_Data-{version}-x64.dmg",
    }
    return table.get(alias, "")


def _frozen_worker_exe() -> Path | None:
    """Side-by-side console worker exe in PyInstaller builds (None in source mode)."""
    if not getattr(sys, "frozen", False):
        return None
    name = "Seclus_Data_Worker.exe" if os.name == "nt" else "Seclus_Data_Worker"
    path = Path(sys.executable).parent / name
    return path if path.is_file() else None


ALLOWED = {".pdf", ".docx", ".xlsx", ".pptx", ".obj", ".ply", ".stl", ".glb", ".csv", ".txt", ".tif", ".tiff",
           ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".md", ".markdown",
           ".eml", ".msg"}

PAYWALL_ENABLED = os.environ.get("V3_PAYWALL", "1").strip().lower() not in (
    "0", "false", "no", "off")
COMMERCIAL_URL = os.environ.get("V3_COMMERCIAL_URL", "").strip().rstrip("/")
PURCHASE_URL = (os.environ.get("V3_PURCHASE_URL", "").strip()
                or COMMERCIAL_URL)
# Creem hosted checkout links. Kept optional so the pages can ship before the
# store is configured; /api/checkout then redirects back with ?error=unavailable
# instead of pretending a payment can be completed.
#
# Configuration comes from the environment, or from an on-server ROOT/creem.json
# (not committed) when the variables are not set:
#   {"checkout_urls": {"annual": "https://www.creem.io/payment/prod_...",
#                      "buyout": "https://www.creem.io/payment/prod_..."},
#    "webhook_secret": "whsec_..."}
_CREEM_CONF: dict = {}
_creem_conf_path = ROOT / "creem.json"
if _creem_conf_path.is_file():
    try:
        _CREEM_CONF = json.loads(_creem_conf_path.read_text(encoding="utf-8-sig")) or {}
    except Exception:  # noqa: BLE001
        _CREEM_CONF = {}
_CREEM_CONF_URLS = _CREEM_CONF.get("checkout_urls") or {}

CHECKOUT_URLS = {
    "annual": (os.environ.get("V3_CREEM_CHECKOUT_ANNUAL", "").strip()
               or os.environ.get("CREEM_CHECKOUT_URL_ANNUAL", "").strip()
               or str(_CREEM_CONF_URLS.get("annual", "")).strip()),
    "buyout": (os.environ.get("V3_CREEM_CHECKOUT_BUYOUT", "").strip()
               or os.environ.get("CREEM_CHECKOUT_URL_BUYOUT", "").strip()
               or str(_CREEM_CONF_URLS.get("buyout", "")).strip()),
}
CREEM_WEBHOOK_SECRET = (os.environ.get("V3_CREEM_WEBHOOK_SECRET", "").strip()
                        or os.environ.get("CREEM_WEBHOOK_SECRET", "").strip()
                        or str(_CREEM_CONF.get("webhook_secret", "")).strip())

def _creem_product_plans() -> dict:
    """Map Creem product id -> our plan id (derived from the checkout URLs)."""
    plans: dict[str, str] = {}
    for _plan, _url in CHECKOUT_URLS.items():
        m = re.search(r"(prod_[A-Za-z0-9]+)", _url or "")
        if m:
            plans[m.group(1)] = _plan
    for _plan, _pid in (_CREEM_CONF.get("product_ids") or {}).items():
        if _plan in ("annual", "buyout") and _pid:
            plans[str(_pid).strip()] = _plan
    return plans


CREEM_PRODUCT_PLANS = _creem_product_plans()
CREEM_API_KEY = (os.environ.get("V3_CREEM_API_KEY", "").strip()
                 or str(_CREEM_CONF.get("api_key", "")).strip())
CREEM_API_BASE = (os.environ.get("V3_CREEM_API_BASE", "").strip()
                  or ("https://test-api.creem.io" if CREEM_API_KEY.startswith("creem_test_")
                      else "https://api.creem.io"))
CREEM_RETURN_URL = (os.environ.get("V3_CREEM_RETURN_URL", "").strip()
                    or "https://seclus.blctek.com/en/order-complete")
CREEM_DISCOUNT_CODE = (os.environ.get("V3_CREEM_DISCOUNT_CODE", "").strip()
                       or str(_CREEM_CONF.get("discount_code")
                              or _CREEM_CONF.get("discountCode")
                              or _CREEM_CONF.get("discount")
                              or "").strip())
DEFAULT_PURCHASE_URL = "https://seclus.blctek.com/en/purchase"
CREEM_ORDERS_FILE = DATA / "creem_orders.json"
_CREEM_ORDERS_LOCK = threading.Lock()


def _creem_plan_product_id(plan: str) -> str:
    for pid, p in CREEM_PRODUCT_PLANS.items():
        if p == plan:
            return pid
    return ""


def _creem_create_checkout(plan: str, token: str, machine: str, discount_code: str = "") -> tuple[str, str]:
    """Create a hosted Creem checkout with machine + claim metadata.
    Returns (checkout_url, checkout_id); ('', '') when not configured or on failure.
    If a discount code is rejected (e.g. not valid for this product) retry without it."""
    if not CREEM_API_KEY:
        return "", ""
    product_id = _creem_plan_product_id(plan)
    if not product_id:
        return "", ""
    import urllib.error
    import urllib.request
    body = {
        "product_id": product_id,
        "request_id": token,
        "success_url": CREEM_RETURN_URL,
        "metadata": {"claim": token, "machine": machine, "product": plan},
    }

    def _post(code_used: str) -> dict:
        payload = dict(body)
        if code_used:
            payload["discount_code"] = code_used
        req = urllib.request.Request(
            CREEM_API_BASE.rstrip("/") + "/v1/checkouts",
            data=json.dumps(payload).encode("utf-8"),
            headers={"x-api-key": CREEM_API_KEY, "Content-Type": "application/json",
                     "Accept": "application/json", "User-Agent": "SeclusData/3.1.4"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            return json.loads(resp.read().decode("utf-8"))

    data = None
    try:
        data = _post(discount_code)
    except urllib.error.HTTPError:
        if discount_code:
            try:
                data = _post("")
            except Exception:  # noqa: BLE001
                return "", ""
        else:
            return "", ""
    except Exception:  # noqa: BLE001
        return "", ""
    if not isinstance(data, dict):
        return "", ""
    return (str(data.get("checkout_url") or data.get("checkoutUrl") or ""),
            str(data.get("id") or ""))


def _creem_orders_load() -> dict:
    try:
        if CREEM_ORDERS_FILE.is_file():
            data = json.loads(CREEM_ORDERS_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                data.setdefault("orders", {})
                data.setdefault("events", {})
                data.setdefault("claims", {})
                return data
    except Exception:  # noqa: BLE001
        pass
    return {"orders": {}, "events": {}, "claims": {}}


def _creem_orders_save(data: dict) -> None:
    CREEM_ORDERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = CREEM_ORDERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, CREEM_ORDERS_FILE)


def _licence_expiry(key: str) -> str:
    """Read the expires field from a licence key we already signed."""
    try:
        parts = str(key or "").split(".")
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        return str(json.loads(raw.decode("utf-8")).get("expires") or "")
    except Exception:  # noqa: BLE001
        return ""


def _creem_find_order(data: dict, ref: str) -> dict:
    if not ref:
        return {}
    rec = data["orders"].get(ref)
    if rec:
        return rec
    for item in data["orders"].values():
        if item.get("order_id") == ref:
            return item
    return {}


def _issue_licence_key(plan: str, machine: str = "", expires: str | None = None) -> str:
    """Sign an offline Ed25519 licence key bound to one machine code.
    annual = 365 days from first issue, buyout = perpetual. A transfer passes the
    original expiry so moving devices never extends or resets the term."""
    import datetime as _dt
    from cryptography.hazmat.primitives import serialization
    private_path = ROOT / "license" / "issuer_private.pem"
    if not private_path.is_file():
        raise RuntimeError("issuer_private_key_missing")
    if expires is None:
        expires = ((_dt.datetime.now() + _dt.timedelta(days=365)).isoformat(timespec="seconds")
                   if plan == "annual" else "")
    payload = {"product": "V3_APP", "plan": plan, "machine": machine, "expires": expires}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    private = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
    sig = private.sign(raw)
    return ("V3." + base64.urlsafe_b64encode(raw).decode().rstrip("=")
            + "." + base64.urlsafe_b64encode(sig).decode().rstrip("="))


# ── Creem 自动解锁：健壮的 claim/machine 解析 + 补单（webhook 缺失/延迟时兜底） ──
_CLAIM_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
_MACHINE_RE = re.compile(r"^V3-[0-9A-F]{4}(?:-[0-9A-F]{4}){3}$")
_CLAIM_RECOVER_LOCK = threading.Lock()
_CLAIM_RECOVER_STATE: dict[str, dict] = {}
_CREEM_WEBHOOK_LOG = DATA / "creem_webhook_log.jsonl"


def _normalize_machine(value) -> str:
    m = str(value or "").strip().upper().replace(" ", "")
    if re.fullmatch(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", m):
        m = "V3-" + m
    return m if _MACHINE_RE.fullmatch(m) else ""


def _normalize_claim(value) -> str:
    c = str(value or "").strip()
    return c if _CLAIM_TOKEN_RE.fullmatch(c) else ""


def _creem_webhook_log(event: dict, obj: dict, ctx: dict) -> None:
    """Append a compact shape summary of checkout.completed payloads (no PII values)
    to DATA/creem_webhook_log.jsonl, so future payload changes are diagnosable."""
    try:
        order = obj.get("order") if isinstance(obj.get("order"), dict) else {}
        meta = ctx.get("metadata") or {}
        summary = {
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": str(event.get("eventType") or ""),
            "event_id": str(event.get("id") or ""),
            "checkout_id": ctx.get("checkout_id") or "",
            "request_id": ctx.get("request_id") or "",
            "checkout_status": str(obj.get("status") or ""),
            "order_status": str(order.get("status") or ""),
            "top_keys": sorted(k for k in event.keys() if isinstance(k, str)),
            "object_keys": sorted(k for k in obj.keys() if isinstance(k, str)),
            "metadata_keys": sorted(k for k in meta.keys() if isinstance(k, str)),
            "metadata_claim": bool(meta.get("claim")),
            "metadata_machine": bool(meta.get("machine")),
            "claim_source": ctx.get("claim_source") or "",
            "machine_source": ctx.get("machine_source") or "",
        }
        line = json.dumps(summary, ensure_ascii=False)
        with _CREEM_WEBHOOK_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        # bound the file (last ~200 deliveries)
        try:
            if _CREEM_WEBHOOK_LOG.stat().st_size > 200_000:
                lines = _CREEM_WEBHOOK_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
                _CREEM_WEBHOOK_LOG.write_text("\n".join(lines[-200:]) + "\n", encoding="utf-8")
        except Exception:  # noqa: BLE001
            pass
    except Exception:  # noqa: BLE001
        pass


def _creem_extract_claim_context(event: dict, obj: dict, claims: dict) -> dict:
    """Resolve claim token + machine code from a checkout.completed payload.

    Creem documents `metadata` on the checkout object, but real live deliveries have
    been observed without it (the paid order is stored, the claim stays pending, and
    the app never unlocks). So accept metadata from several nesting points, and fall
    back to the checkout `request_id` (we set it to the claim token when creating the
    checkout) plus the pending claim record written by /api/checkout (which already
    stores the machine code)."""
    order = obj.get("order") if isinstance(obj.get("order"), dict) else {}
    product = obj.get("product") if isinstance(obj.get("product"), dict) else {}
    nested = []
    for key in ("checkout", "subscription", "customer"):
        if isinstance(obj.get(key), dict):
            nested.append(obj[key])
    candidates = [obj, order, product] + nested + [event]
    meta: dict = {}
    for cand in candidates:
        if not isinstance(cand, dict):
            continue
        md = cand.get("metadata")
        if isinstance(md, dict):
            for k, v in md.items():
                meta.setdefault(str(k), v)
    raw_meta_claim = str(meta.get("claim") or meta.get("claim_token") or meta.get("claimToken") or "").strip()
    claim = _normalize_claim(raw_meta_claim)
    claim_source = "metadata" if claim else ""
    request_id = ""
    for cand in (obj, order, event):
        if isinstance(cand, dict):
            rid = str(cand.get("request_id") or cand.get("requestId") or "").strip()
            if rid:
                request_id = _normalize_claim(rid)
                if request_id:
                    break
    if not claim and request_id:
        claim = request_id
        claim_source = "request_id"
    stored = claims.get(claim) if claim else {}
    if not isinstance(stored, dict):
        stored = {}
    meta_machine = _normalize_machine(
        meta.get("machine") or meta.get("machine_code") or meta.get("machineCode"))
    stored_machine = _normalize_machine(stored.get("machine"))
    machine_source = "metadata" if meta_machine else ""
    machine = meta_machine or stored_machine
    if machine_source == "metadata":
        machine_source = "stored" if (stored_machine and not meta_machine) else "metadata"
    if stored_machine and (not machine or machine != stored_machine):
        # The checkout was created by the app for stored_machine; prefer that binding.
        machine = stored_machine
        machine_source = "stored"
    elif machine and not meta_machine:
        machine_source = "stored"
    cleanup_plan = str(meta.get("product") or meta.get("plan") or stored.get("plan")
                       or stored.get("product") or "").strip()
    return {
        "claim": claim,
        "machine": machine,
        "claim_source": claim_source,
        "machine_source": machine_source if machine else "",
        "stored": stored,
        "request_id": request_id,
        "checkout_id": str(obj.get("id") or order.get("checkout_id") or "").strip(),
        "plan_hint": cleanup_plan,
        "metadata": meta,
    }


def _creem_fetch_checkout(checkout_id: str) -> dict | None:
    """GET /v1/checkouts?checkout_id=... from Creem (used to reconcile missed webhooks)."""
    if not CREEM_API_KEY or not checkout_id:
        return None
    import urllib.parse
    import urllib.request
    url = (CREEM_API_BASE.rstrip("/") + "/v1/checkouts?checkout_id="
           + urllib.parse.quote(str(checkout_id), safe=""))
    req = urllib.request.Request(url, headers={
        "x-api-key": CREEM_API_KEY, "Accept": "application/json",
        "User-Agent": "SeclusData/3.1.4"}, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:  # noqa: BLE001
        return None


def _creem_checkout_paid(chk: dict) -> bool:
    """True when a Creem checkout is completed and its order is paid (incl. 100% discount)."""
    if not isinstance(chk, dict):
        return False
    if str(chk.get("status") or "").lower() not in ("completed", "paid"):
        return False
    order = chk.get("order") if isinstance(chk.get("order"), dict) else {}
    if str(order.get("status") or "").lower() in ("paid", "completed"):
        return True
    try:
        amount = int(order.get("amount") or 0)
        paid = int(order.get("amount_paid") or 0)
        due = int(order.get("amount_due") or 0)
        return amount > 0 and paid >= amount and due <= 0
    except Exception:  # noqa: BLE001
        return False


def _creem_fulfil_paid(data: dict, *, checkout_id: str, plan: str, claim: str = "",
                       machine: str = "", order_id: str = "", email: str = "",
                       amount=None, currency: str = "USD", source: str = "webhook") -> tuple[str, str]:
    """Issue (or reuse) a machine-bound licence for a paid checkout and update claims/orders.

    Idempotent: an existing licence is reused (never re-signed, preserving expiry and
    transfers). A claim is marked paid and given the licence so the app can pick it up
    via /api/claim. Caller must hold _CREEM_ORDERS_LOCK and save `data` afterwards.
    Returns (licence, error_code); error_code='licence_issue_failed' means the signing
    key is missing/broken and the caller should ask Creem to retry (HTTP 500).
    """
    orders = data.setdefault("orders", {})
    claims = data.setdefault("claims", {})
    claim = _normalize_claim(claim)
    machine = _normalize_machine(machine)
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    existing = _creem_find_order(data, checkout_id) if checkout_id else {}
    rec_key = checkout_id
    if existing and orders.get(checkout_id) is not existing:
        rec_key = next((k for k, v in orders.items() if v is existing), checkout_id)
    rec = dict(existing) if existing else {}
    if not claim:
        claim = _normalize_claim(rec.get("claim"))
    stored_claim = claims.get(claim) if claim else {}
    if not isinstance(stored_claim, dict):
        stored_claim = {}
    if not machine:
        machine = _normalize_machine(rec.get("machine")) or _normalize_machine(stored_claim.get("machine"))
    plan = str(plan or rec.get("plan") or stored_claim.get("plan") or stored_claim.get("product") or "")
    licence = str(rec.get("licence") or stored_claim.get("licence") or "")
    if not licence and claim and machine and plan:
        try:
            licence = _issue_licence_key(plan, machine)
        except Exception:  # noqa: BLE001
            return "", "licence_issue_failed"
    if rec or checkout_id:
        rec.update({"status": "paid"})
        if checkout_id:
            rec.setdefault("checkout_id", checkout_id)
        if order_id:
            rec.setdefault("order_id", order_id)
        if email and not rec.get("email"):
            rec["email"] = email
        if amount is not None and rec.get("amount") is None:
            rec["amount"] = amount
        if currency and not rec.get("currency"):
            rec["currency"] = currency
        if plan:
            rec.setdefault("plan", plan)
        if licence:
            rec.update({"licence": licence, "licence_issued": True, "machine": machine,
                        "claim": claim or rec.get("claim", ""), "plan": plan or rec.get("plan", "")})
            rec.setdefault("bound_at", now)
        else:
            # manual-flow order (paid but not yet bound): keep explicit empty fields
            rec.setdefault("licence", "")
            rec.setdefault("licence_issued", False)
            rec.setdefault("machine", "")
            if claim and not rec.get("claim"):
                rec["claim"] = claim
        rec.setdefault("created_at", now)
        rec["updated_at"] = now
        if source != "webhook":
            rec["fulfilled_by"] = source
        if rec_key:
            orders[rec_key] = rec
    if claim and licence:
        prev = claims.get(claim) or {}
        claims[claim] = {
            "token": claim,
            "product": plan or prev.get("product") or "",
            "plan": plan or prev.get("plan") or "",
            "machine": machine,
            "status": "paid",
            "licence": licence,
            "licence_issued": True,
            "checkout_id": checkout_id or prev.get("checkout_id", ""),
            "created_at": prev.get("created_at") or now,
            "paid_at": prev.get("paid_at") or now,
        }
        if source != "webhook":
            claims[claim]["fulfilled_by"] = source
    elif claim and claim not in claims and machine:
        # No claim record existed (e.g. lost data) but the payload carried claim+machine.
        claims[claim] = {
            "token": claim, "product": plan, "plan": plan, "machine": machine,
            "status": "paid" if licence else "pending", "licence": licence,
            "licence_issued": bool(licence), "checkout_id": checkout_id,
            "created_at": now, "paid_at": now if licence else "",
        }
    return licence, ""


def _creem_reconcile_claim(token: str) -> dict:
    """Self-healing fallback for a pending claim: ask Creem for the checkout status and,
    if it is paid, issue the machine-bound licence (used by GET /api/claim and /api/order
    when a webhook was missed, delayed, or lacked metadata)."""
    token = _normalize_claim(token)
    if not token or not CREEM_API_KEY:
        return {}
    with _CREEM_ORDERS_LOCK:
        data = _creem_orders_load()
        claim = dict((data.get("claims") or {}).get(token) or {})
    if not claim:
        return {}
    if claim.get("licence") and claim.get("status") == "paid":
        with _CLAIM_RECOVER_LOCK:
            _CLAIM_RECOVER_STATE.pop(token, None)
        return claim
    checkout_id = str(claim.get("checkout_id") or "").strip()
    if not checkout_id:
        return claim
    now = time.monotonic()
    with _CLAIM_RECOVER_LOCK:
        st = _CLAIM_RECOVER_STATE.setdefault(token, {"n": 0, "last": 0.0})
        interval = 3.0 if st["n"] < 6 else (8.0 if st["n"] < 15 else 30.0)
        if now - st["last"] < interval:
            return claim
        st["last"] = now
        st["n"] += 1
    chk = _creem_fetch_checkout(checkout_id)
    if not chk or not _creem_checkout_paid(chk):
        return claim
    order = chk.get("order") if isinstance(chk.get("order"), dict) else {}
    customer = chk.get("customer") if isinstance(chk.get("customer"), dict) else {}
    product = chk.get("product") if isinstance(chk.get("product"), dict) else {}
    meta = chk.get("metadata") if isinstance(chk.get("metadata"), dict) else {}
    product_id = str(product.get("id") if isinstance(product.get("id"), str)
                     else order.get("product") or "").strip()
    plan = (CREEM_PRODUCT_PLANS.get(product_id) or str(claim.get("plan") or "")
            or str(meta.get("product") or ""))
    if not plan:
        plan = {14900: "annual", 49900: "buyout"}.get(order.get("amount"), "")
    machine = (_normalize_machine(claim.get("machine"))
               or _normalize_machine(meta.get("machine")) or _normalize_machine(meta.get("machine_code")))
    with _CREEM_ORDERS_LOCK:
        data = _creem_orders_load()
        cur = dict((data.get("claims") or {}).get(token) or {})
        if cur.get("licence") and cur.get("status") == "paid":
            _CLAIM_RECOVER_STATE.pop(token, None)
            return cur
        if not machine:
            return cur or claim
        licence, err = _creem_fulfil_paid(
            data, checkout_id=checkout_id, plan=plan, claim=token, machine=machine,
            order_id=str(order.get("id") or ""), email=str(customer.get("email") or ""),
            amount=order.get("amount"), currency=str(order.get("currency") or "USD"),
            source="reconcile")
        if err:
            return cur or claim
        _creem_orders_save(data)
        _CLAIM_RECOVER_STATE.pop(token, None)
        return dict((data.get("claims") or {}).get(token) or cur or claim)


MACHINE_FILE = DATA / "machine.json"
_MACHINE_CACHE: str | None = None

TYPE_CN = {
    "PERSON": "人名", "ORG": "机构名称", "ADDRESS": "地址", "PHONE": "手机号",
    "CN_PHONE": "手机号", "CN_TEL": "固定电话", "EMAIL": "邮箱",
    "CN_ID": "身份证号", "ID_NUMBER": "证件号", "USCC": "统一社会信用代码",
    "CN_BANK_CARD": "银行卡号", "CARD": "证件号/卡号", "AMOUNT": "金额",
    "DATE": "日期", "URL": "网址", "OTHER": "敏感内容",
    "GPS": "GPS/地理坐标", "PLATE": "车牌",
}

JOBS: dict[str, dict] = {}
WORKER_POOL = None
JOB_STORE = DATA / "jobs" / "store"
JOB_STORE.mkdir(parents=True, exist_ok=True)
UPLOADED: dict[str, dict] = {}
LOCK = threading.RLock()
EXECUTOR = ThreadPoolExecutor(max_workers=int(os.environ.get("V3_WORKER_CONCURRENCY", "2")), thread_name_prefix="v3-job")


def _jid(prefix: str) -> str:
    return prefix + "_" + secrets.token_hex(6)


def _now() -> float:
    return time.time()


def _safe_name(name: str) -> str:
    name = unquote(name or "file")
    base = Path(name).name
    return base[:120] or "file"


def _fmt_of(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf": return "pdf"
    if ext == ".docx": return "docx"
    if ext == ".xlsx": return "xlsx"
    if ext == ".pptx": return "pptx"
    if ext in (".obj", ".ply", ".stl", ".glb"): return "mesh"
    if ext in (".csv", ".txt", ".md", ".markdown"): return "text"
    if ext == ".eml": return "eml"
    if ext == ".msg": return "msg"
    if ext in (".tif", ".tiff"): return "tiff"
    return "image"


def _label(etype: str) -> str:
    return TYPE_CN.get(etype, etype or "敏感内容")


def _norm(value: str) -> str:
    return "".join(str(value or "").split()).casefold()


def _ent_dict(e) -> dict:
    return {"id": e.id, "etype": e.etype, "value": e.value,
            "tier": e.tier, "confidence": e.confidence,
            "origin": e.origin, "status": e.status, "rule_id": e.rule_id,
            "spans": [{"block_id": sp.block_id, "start": sp.start,
                        "end": sp.end, "page": sp.page,
                        "rect": list(sp.rect) if sp.rect else None}
                       for sp in (e.spans or [])]}


def _save_job(job: dict) -> None:
    try:
        data = {k: job.get(k) for k in
                ("id", "name", "source", "fmt", "stage", "progress",
                 "note", "pages", "created", "output", "review_required",
                 "warnings", "error", "page_meta", "blocks", "visual",
                 "locale", "delivery_status", "verification_sampled",
                 "ocr_used")}
        data["rejected"] = sorted(job.get("rejected") or [])
        data["visual_resolved"] = sorted(job.get("visual_resolved") or [])
        data["marks"] = job.get("marks") or []
        data["entities"] = [_ent_dict(e) for e in job.get("entities") or []]
        data["base_entities"] = [_ent_dict(e) for e in job.get("base_entities") or []]
        tmp = JOB_STORE / (job["id"] + ".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        tmp.replace(JOB_STORE / (job["id"] + ".json"))
    except Exception:
        pass


def _load_jobs() -> None:
    for p in JOB_STORE.glob("*.json"):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            from zy_v3.contracts import Entity, Span
            def mk(e):
                spans = [Span(block_id=sp.get("block_id"), start=int(sp.get("start", -1)),
                              end=int(sp.get("end", -1)), page=int(sp.get("page", 0)),
                              rect=tuple(sp["rect"]) if sp.get("rect") else None)
                         for sp in e.get("spans") or []]
                return Entity(etype=e.get("etype", "OTHER"), value=e.get("value", ""),
                              spans=spans, tier=e.get("tier", "general"),
                              confidence=float(e.get("confidence", 1.0)),
                              origin=e.get("origin", "rule"),
                              status=e.get("status", "accepted"),
                              rule_id=e.get("rule_id", ""), id=e.get("id", ""))
            data["entities"] = [mk(e) for e in data.get("entities") or []]
            data["base_entities"] = [mk(e) for e in data.get("base_entities") or []]
            data["rejected"] = set(data.get("rejected") or [])
            data["visual_resolved"] = set(data.get("visual_resolved") or [])
            if data.get("stage") not in ("ready", "error"):
                data["stage"] = "error"
                data["error"] = "server_restarted_while_processing"
            JOBS[data["id"]] = data
        except Exception:
            continue


def _audit(action: str, job_id: str = "", detail: dict | None = None) -> None:
    with LOCK:
        prev = ""
        if AUDIT.is_file():
            lines = AUDIT.read_text(encoding="utf-8").splitlines()
            if lines:
                try:
                    prev = json.loads(lines[-1]).get("hash", "")
                except Exception:
                    prev = ""
        event = {"ts": time.time(), "action": action,
                 "job": job_id, "detail": detail or {}, "prev": prev}
        raw = json.dumps(event, ensure_ascii=False, sort_keys=True)
        event["hash"] = hashlib.sha256((prev + raw).encode("utf-8")).hexdigest()
        with AUDIT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")


def _audit_verify() -> dict:
    prev = ""
    count = 0
    if AUDIT.is_file():
        for line in AUDIT.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            recorded = event.pop("hash", "")
            raw = json.dumps(event, ensure_ascii=False, sort_keys=True)
            calc = hashlib.sha256((prev + raw).encode("utf-8")).hexdigest()
            if calc != recorded:
                return {"ok": False, "count": count, "error": "hash_mismatch"}
            prev = recorded
            count += 1
    return {"ok": True, "count": count}


def _json_hash(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _page_meta(source: Path, fmt: str) -> tuple[list[dict], int]:
    """Return page sizes (points / pixels) and page count."""
    pages = []
    try:
        if fmt == "pdf":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(source))
            for i in range(len(doc)):
                p = doc[i]
                w, h = p.get_size()
                pages.append({"index": i, "width": float(w), "height": float(h),
                              "rotation": int(p.get_rotation())})
                p.close()
            doc.close()
            return pages, len(pages)
        if fmt in ("image", "tiff"):
            from PIL import Image, ImageSequence
            with Image.open(source) as im:
                for i, frame in enumerate(ImageSequence.Iterator(im)):
                    pages.append({"index": i, "width": float(frame.width),
                                  "height": float(frame.height), "rotation": 0})
            return pages, max(1, len(pages))
    except Exception:
        pass
    return [{"index": 0, "width": 595.0, "height": 842.0, "rotation": 0}], 1


def _render_page(source: Path, fmt: str, page: int, out: Path,
                 dpi: float = 110.0) -> tuple[int, int] | None:
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.is_file():
        try:
            from PIL import Image
            with Image.open(out) as im:
                return im.width, im.height
        except Exception:
            pass
    try:
        if fmt == "pdf":
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(source))
            p = doc[page]
            p.set_rotation(0)          # preview coordinates match V3 page rects
            bitmap = p.render(scale=dpi / 72.0)
            image = bitmap.to_pil().convert("RGB")
            image.save(out)
            size = image.size
            bitmap.close(); p.close(); doc.close()
            return size
        if fmt in ("image", "tiff"):
            from PIL import Image, ImageSequence
            with Image.open(source) as im:
                frames = list(ImageSequence.Iterator(im))
                frame = frames[min(page, len(frames) - 1)].convert("RGB")
                frame.save(out)
                return frame.size
    except Exception:
        return None
    return None


def _span_boxes(entity, page: int, meta: dict, fmt: str,
                img_w: int, img_h: int) -> list[list[float]]:
    boxes = []
    for span in getattr(entity, "spans", []) or []:
        if int(getattr(span, "page", 0) or 0) != page:
            continue
        rect = getattr(span, "rect", None)
        if not rect:
            continue
        x0, y0, x1, y1 = (float(v) for v in rect)
        if fmt in ("image", "tiff"):
            boxes.append([x0, y0, x1, y1])
        else:
            pw = max(1.0, float(meta.get("width") or 1))
            ph = max(1.0, float(meta.get("height") or 1))
            sx, sy = img_w / pw, img_h / ph
            boxes.append([x0 * sx, (ph - y1) * sy, x1 * sx, (ph - y0) * sy])
    return boxes


def _entity_out(entity, page: int, meta: dict, fmt: str,
                img_w: int, img_h: int, rejected: set[str]) -> dict:
    boxes = _span_boxes(entity, page, meta, fmt, img_w, img_h)
    value = str(entity.value or "")
    status = "rejected" if _norm(value) in rejected else "accepted"
    return {
        "id": entity.id or _norm(value),
        "type": entity.etype, "label": _label(entity.etype),
        "value": value, "status": status,
        "confidence": float(getattr(entity, "confidence", 1.0) or 1.0),
        "origin": getattr(entity, "origin", "rule"),
        "boxes": boxes, "box": boxes[0] if boxes else None,
        "black": status == "accepted",
        "surrogate": "█" * max(1, len(value)),
    }


def _manual_boxes(job: dict, page: int, meta: dict, fmt: str,
                  img_w: int, img_h: int) -> list[list[float]]:
    out = []
    pw = max(1.0, float(meta.get("width") or 1))
    ph = max(1.0, float(meta.get("height") or 1))
    for mark in job.get("marks", []):
        if int(mark["page"]) != page:
            continue
        x, y, w, h = mark["rect"]
        if fmt in ("image", "tiff"):
            out.append([x * img_w, y * img_h, (x + w) * img_w, (y + h) * img_h])
        else:
            out.append([x * img_w, y * img_h, (x + w) * img_w, (y + h) * img_h])
    return out


VISUAL_LABELS = {"seals": ("VISUAL_SEAL", "红章/印章"),
                 "stamps": ("VISUAL_STAMP", "印章模型"),
                 "faces": ("VISUAL_FACE", "人脸"),
                 "signatures": ("VISUAL_SIGN", "手写/签名"),
                 "model_signatures": ("VISUAL_SIGN_MODEL", "签名模型"),
                 "qrcodes": ("VISUAL_QR", "二维码")}


def _visual_pending(job: dict, page: int, meta: dict, img_w: int, img_h: int) -> list[dict]:
    out = []
    visual = job.get("visual") or {}
    if not visual.get("available"):
        return out
    pw = max(1.0, float(meta.get("width") or 1))
    ph = max(1.0, float(meta.get("height") or 1))
    resolved = job.get("visual_resolved") or set()
    for key, (etype, label) in VISUAL_LABELS.items():
        for idx, item in enumerate(visual.get(key) or []):
            if f"v_{key}_{idx}" in resolved:
                continue
            if int(item.get("page", 0)) != page:
                continue
            rect = item.get("rect") or []
            if len(rect) < 4:
                continue
            # visual scan runs at 120 dpi; normalize then draw at preview size
            nx0 = float(rect[0]) / (pw * 120.0 / 72.0)
            ny0 = float(rect[1]) / (ph * 120.0 / 72.0)
            nx1 = float(rect[2]) / (pw * 120.0 / 72.0)
            ny1 = float(rect[3]) / (ph * 120.0 / 72.0)
            box = [nx0 * img_w, ny0 * img_h, nx1 * img_w, ny1 * img_h]
            out.append({"id": f"v_{key}_{idx}", "type": etype, "label": label,
                        "value": "", "status": "pending", "black": False,
                        "boxes": [box], "box": box, "origin": "visual",
                        "norm": [nx0, ny0, max(0.0, nx1 - nx0), max(0.0, ny1 - ny0)]})
    return out


def _flow_preview(job: dict, page: int, mode: str = "orig") -> dict:
    blocks = job.get("blocks", [])
    page_blocks = [b for b in blocks if int(b.get("page", 0)) == page]
    entities = []
    replacements = []
    for ent in job.get("entities", []):
        value = str(ent.value or "")
        if _norm(value) in job.get("rejected", set()):
            continue
        spans = [{"block_id": s.block_id, "start": s.start, "end": s.end,
                  "page": s.page} for s in (ent.spans or []) if s.page == page]
        entities.append({"id": ent.id, "type": ent.etype,
                         "label": _label(ent.etype), "value": value,
                         "status": "accepted", "black": True,
                         "spans": spans, "boxes": [], "box": None})
        for sp in (ent.spans or []):
            if sp.page == page and sp.block_id and sp.start >= 0:
                replacements.append((sp.block_id, sp.start, sp.end))
    out_blocks = [dict(b) for b in page_blocks]
    if mode == "out" and replacements:
        by_block = {b["id"]: b for b in out_blocks}
        for block_id, start, end in replacements:
            block = by_block.get(block_id)
            if not block:
                continue
            text = str(block.get("text") or "")
            if end <= len(text) and start < end:
                block["text"] = text[:start] + ("█" * (end - start)) + text[end:]
    return {"kind": "flow", "page": page, "total_pages": job["pages"],
            "blocks": out_blocks, "entities": entities, "width": 595,
            "height": 842, "black_rects": []}


def _snapshot(job: dict) -> dict:
    ents = job.get("entities", [])
    rejected = job.get("rejected", set())
    resolved = job.get("visual_resolved") or set()
    visual_pending = sum(1 for k in VISUAL_LABELS
                         for i, _ in enumerate((job.get("visual") or {}).get(k) or [])
                         if f"v_{k}_{i}" not in resolved)
    total = len(ents) + len(job.get("marks", [])) + visual_pending
    rejected_n = sum(1 for e in ents if _norm(e.value) in rejected)
    types: dict[str, int] = {}
    for e in ents:
        if _norm(e.value) not in rejected:
            types[e.etype] = types.get(e.etype, 0) + 1
    return {
        "job_id": job["id"], "name": job["name"], "fmt": job["fmt"],
        "stage": job["stage"], "progress": job.get("progress", 0),
        "target": job.get("progress", 0),
        "note": job.get("note", ""),
        "page": 0, "pages": job["pages"],
        "counts": {"total": total, "done": max(0, total - rejected_n - visual_pending),
                   "pending": visual_pending, "rejected": rejected_n},
        "types": types, "found": types,
        "review_required": bool(job.get("review_required")),
        "delivery_status": job.get("delivery_status") or "",
        "verification_sampled": bool(job.get("verification_sampled")),
        "ocr_used": bool(job.get("ocr_used")),
        "locale": job.get("locale") or "zh-Hans",
        "template_fields": job.get("template_fields") or [],
        "warnings": job.get("warnings", [])[:20],
        "error": job.get("error"),
        "created": job.get("created"),
    }


def _entity_from_dict(d: dict) -> Entity:
    spans = [Span(block_id=s.get("block_id"), start=int(s.get("start", -1)),
                  end=int(s.get("end", -1)), page=int(s.get("page", 0)),
                  rect=tuple(s["rect"]) if s.get("rect") else None)
             for s in (d.get("spans") or [])]
    return Entity(etype=d.get("etype", "OTHER"), value=d.get("value", ""),
                  spans=spans, tier=d.get("tier", "general"),
                  confidence=float(d.get("confidence", 1.0)),
                  origin=d.get("origin", "rule"),
                  status=d.get("status", "accepted"),
                  rule_id=d.get("rule_id", ""),
                  id=d.get("id", ""))


def _run_worker(job: dict, src: Path, out: Path, mode: str | None = None) -> dict:
    global WORKER_POOL
    if (os.environ.get("V3_WORKER_DAEMON", "1").strip() != "0"
            and WORKER_POOL is not None):
        result_json = DATA / "jobs" / f"{job['id']}_{secrets.token_hex(3)}_daemon.json"
        req = {"source": str(src), "output": str(out),
               "result_path": str(result_json),
               "locale": str(job.get("locale") or "zh-Hans"),
               "mode": str(mode or job.get("mode") or "human"),
               "excludes": sorted(job.get("rejected", set())),
               "allow_empty": job.get("fmt") == "mesh",
               "allow_review": (str(mode or job.get("mode") or "") == "ai"
                                or job.get("fmt") in ("pdf", "image", "tiff"))}
        timeout = int(os.environ.get("V3_WORKER_TIMEOUT", "600"))
        WORKER_POOL.run(req, timeout)
        if not result_json.is_file():
            raise RuntimeError("worker_daemon_no_result")
        return json.loads(result_json.read_text(encoding="utf-8"))
    witness = DATA / "jobs" / f"{job['id']}_{secrets.token_hex(3)}_watchdog.json"
    result_json = DATA / "jobs" / f"{job['id']}_{secrets.token_hex(3)}_worker.json"
    stdout_log = DATA / "jobs" / f"{job['id']}_stdout.log"
    stderr_log = DATA / "jobs" / f"{job['id']}_stderr.log"
    excludes = json.dumps(sorted(job.get("rejected", set())), ensure_ascii=False)
    worker_exe = _frozen_worker_exe()
    if worker_exe is not None:
        # Frozen build: watchdog + one-shot worker live in the console worker exe.
        cmd = [
            str(worker_exe), "--watchdog",
            str(int(os.environ.get("V3_WORKER_TIMEOUT", "300"))),
            str(witness), str(stdout_log), str(stderr_log), "--",
            str(worker_exe), "--once",
            str(src), str(out), str(result_json),
            str(job.get("locale") or "zh-Hans"), str(mode or job.get("mode") or "human"),
            excludes, "1" if job.get("fmt") == "mesh" else "0",
        ]
    else:
        cmd = [
            sys.executable, str(APP / "watchdog_run.py"),
            str(int(os.environ.get("V3_WORKER_TIMEOUT", "300"))),
            str(witness), str(stdout_log), str(stderr_log), "--",
            sys.executable, str(APP / "worker.py"),
            str(src), str(out), str(result_json),
            str(job.get("locale") or "zh-Hans"), str(mode or job.get("mode") or "human"),
            excludes, "1" if job.get("fmt") == "mesh" else "0",
        ]
    worker_env = dict(os.environ)
    worker_env["ZY_V3_VISUAL_MODELS"] = "0"   # server enriches with cached models
    subprocess.run(cmd, timeout=int(os.environ.get("V3_WORKER_TIMEOUT", "300")) + 30,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   env=worker_env, **hidden_process_kwargs())
    if witness.is_file():
        try:
            wd = json.loads(witness.read_text(encoding="utf-8"))
            if wd.get("timed_out"):
                raise RuntimeError("worker_timeout")
        except RuntimeError:
            raise
        except Exception:
            pass
    if not result_json.is_file():
        raise RuntimeError("worker_no_result")
    return json.loads(result_json.read_text(encoding="utf-8"))


def _enrich_visual(job: dict, src: Path) -> None:
    if job.get("fmt") not in ("pdf", "image", "tiff"):
        return
    # Image/ID/invoice jobs already have heuristic visual findings from worker.
    # Re-ingest/OCR here would double the cost; only contract/form routes need
    # the heavier stamp/signature models.
    if job.get("route") not in ("legal_contract", "form"):
        return
    try:
        from zy_v3.ingest import ingest
        from zy_v3.routing import classify
        from zy_v3.visual import scan
        doc = ingest(str(src), locale=job.get("locale") or "zh-Hans")
        doc.meta["route"] = classify(doc)
        job["visual"] = scan(doc)
    except Exception:
        return


def _run_job(job: dict) -> None:
    try:
        job["stage"] = "parsing"
        job["note"] = "正在读取文件…"
        src = Path(job["source"])
        out = EXPORTS / f"{job['id']}{src.suffix}"
        job["output"] = str(out)
        payload = _run_worker(job, src, out)
        current = [_entity_from_dict(d) for d in payload.get("entities", [])]
        if not job.get("base_entities"):
            job["base_entities"] = list(current)
        have = {"".join(str(e.value or "").split()).casefold()
                for e in current if getattr(e, "value", None)}
        for base in job.get("base_entities", []):
            key = "".join(str(base.value or "").split()).casefold()
            if key and key not in have:
                current.append(base)
                have.add(key)
        job["entities"] = current
        job["blocks"] = payload.get("blocks", [])
        job["page_meta"] = payload.get("page_meta", [])
        meta = payload.get("metadata") or {}
        job["route"] = meta.get("route") or ""
        job["template_fields"] = meta.get("template_fields") or []
        job["visual"] = meta.get("visual_findings") or {}
        job["review_required"] = bool(meta.get("review_required"))
        job["delivery_status"] = str(meta.get("delivery_status") or "")
        job["verification_sampled"] = bool(meta.get("verification_sampled"))
        job["ocr_used"] = bool(meta.get("ocr_used"))
        job["warnings"] = list(payload.get("warnings") or [])
        job["result"] = payload
        job["pages"] = max(1, len(job.get("page_meta") or []))
        if not Path(job["output"]).is_file() and not current:
            job["error"] = "；".join(payload.get("reasons") or ["导出失败"])
            job["stage"] = "error"
            return
        _enrich_visual(job, src)
        job["stage"] = "ready"
        job["progress"] = 1.0
        if job.get("template_fields") and not job.get("entities"):
            job["note"] = f"空白合同模板：识别 {len(job['template_fields'])} 个字段，需人工复核"
        else:
            job["note"] = "识别完成"
        job["cache_token"] = secrets.token_hex(4)
        _save_job(job)
    except Exception as exc:  # noqa: BLE001
        job["stage"] = "error"
        job["error"] = f"{type(exc).__name__}: {exc}"
        job["trace"] = traceback.format_exc()[-1000:]
        _save_job(job)


def _submit_reprocess(job: dict) -> None:
    job["stage"] = "detecting"
    job["cache_token"] = secrets.token_hex(4)
    EXECUTOR.submit(_run_job, job)


def _preview(job: dict, page: int, mode: str) -> dict:
    fmt = job["fmt"]
    page = max(0, min(page, job["pages"] - 1))
    if fmt not in ("pdf", "image", "tiff"):
        return _flow_preview(job, page, mode)
    src = Path(job["source"] if mode == "orig" else job.get("output") or job["source"])
    token = job.get("cache_token", "0")
    cache = CACHE / f"{job['id']}_{mode}_{page}_{token}.png"
    size = _render_page(src, fmt, page, cache)
    if size is None:
        return {"kind": "raster", "page": page, "width": 595, "height": 842,
                "entities": [], "blocks": [], "black_rects": [],
                "total_pages": job["pages"], "error": "render_failed"}
    img_w, img_h = size
    meta = (job.get("page_meta") or [{}])[page] if job.get("page_meta") else {}
    entities = []
    for ent in job.get("entities", []):
        item = _entity_out(ent, page, meta, fmt, img_w, img_h,
                           job.get("rejected", set()))
        if item["boxes"]:
            entities.append(item)
    manual = _manual_boxes(job, page, meta, fmt, img_w, img_h)
    for i, box in enumerate(manual):
        entities.append({"id": f"m_{i}", "type": "OTHER", "label": "人工框选",
                         "value": "", "status": "accepted", "black": True,
                         "boxes": [box], "box": box, "origin": "manual"})
    entities.extend(_visual_pending(job, page, meta, img_w, img_h))
    black = [e["box"] for e in entities if e.get("black") and e.get("box")]
    return {"kind": "raster", "page": page, "total_pages": job["pages"],
            "width": img_w, "height": img_h, "entities": entities,
            "blocks": [], "black_rects": black}


def _render_png(job: dict, page: int, mode: str) -> Path | None:
    if job["fmt"] not in ("pdf", "image", "tiff"):
        return None
    src = Path(job["source"] if mode == "orig" else job.get("output") or job["source"])
    token = job.get("cache_token", "0")
    cache = CACHE / f"{job['id']}_{mode}_{page}_{token}.png"
    return cache if _render_page(src, job["fmt"], page, cache) else None


def _manual_overlay(job: dict) -> None:
    marks = job.get("marks") or []
    if not marks:
        return
    output = Path(job["output"])
    if not output.is_file():
        return
    fmt = job["fmt"]
    if fmt == "pdf":
        import pikepdf
        tmp = output.with_suffix(".manual.pdf")
        with pikepdf.open(output) as pdf:
            for mark in marks:
                page_no = int(mark["page"])
                if page_no >= len(pdf.pages):
                    continue
                page = pdf.pages[page_no]
                w = float(page.MediaBox[2]) - float(page.MediaBox[0])
                h = float(page.MediaBox[3]) - float(page.MediaBox[1])
                x, y, mw, mh = mark["rect"]
                # normalized top-left -> PDF bottom-left
                x0 = x * w
                y0 = (1 - (y + mh)) * h
                rw, rh = mw * w, mh * h
                ops = f"q 0 0 0 rg {x0:.2f} {y0:.2f} {rw:.2f} {rh:.2f} re f Q"
                page.contents_add(pikepdf.Stream(pdf, ops.encode("ascii")))
            pdf.save(tmp)
        tmp.replace(output)
    elif fmt in ("text", "csv", "txt", "md"):
        value_marks = [m for m in marks if m.get("value")]
        if value_marks:
            data = output.read_bytes()
            for enc in ("utf-8-sig", "utf-8", "gb18030"):
                try:
                    text = data.decode(enc); break
                except Exception:
                    text = None
            if text is not None:
                for m in value_marks:
                    text = text.replace(m["value"], "█" * len(m["value"]))
                output.write_bytes(text.encode("utf-8"))
    elif fmt in ("docx", "xlsx", "pptx"):
        value_marks = [m for m in marks if m.get("value")]
        if value_marks:
            import io
            src = io.BytesIO(output.read_bytes()); out = io.BytesIO()
            with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
                for item in zin.infolist():
                    data = zin.read(item.filename)
                    if item.filename.endswith(".xml"):
                        try:
                            text = data.decode("utf-8")
                        except Exception:
                            zout.writestr(item, data); continue
                        for m in value_marks:
                            text = text.replace(m["value"], "█" * len(m["value"]))
                        data = text.encode("utf-8")
                    zout.writestr(item, data)
            output.write_bytes(out.getvalue())
    elif fmt in ("image", "tiff"):
        from PIL import Image, ImageDraw, ImageSequence
        with Image.open(output) as im:
            frames = [f.convert("RGB") for f in ImageSequence.Iterator(im)]
        for mark in marks:
            idx = int(mark["page"])
            if idx >= len(frames):
                continue
            frame = frames[idx]
            x, y, w, h = mark["rect"]
            d = ImageDraw.Draw(frame)
            d.rectangle([x * frame.width, y * frame.height,
                         (x + w) * frame.width, (y + h) * frame.height],
                        fill="black")
        if len(frames) == 1:
            frames[0].save(output)
        else:
            frames[0].save(output, save_all=True, append_images=frames[1:])


def _export(job: dict, mode: str) -> dict:
    if job.get("stage") != "ready":
        raise RuntimeError("job_not_ready")
    if mode == "ai":
        src = Path(job["source"])
        ai_out = EXPORTS / f"{job['id']}_ai{src.suffix}"
        payload = _run_worker(job, src, ai_out, mode="ai")
        if not ai_out.is_file():
            raise RuntimeError("ai_output_missing")
        _save_mapping(job, payload)
        return {"path": str(ai_out), "sha256": _json_hash(ai_out),
                "residual": 0, "warnings": job.get("warnings", []),
                "seal_no": "V3-" + job["id"][-8:].upper(),
                "strategy": "surrogate"}
    _manual_overlay(job)
    output = Path(job["output"])
    if not output.is_file():
        raise RuntimeError("output_missing")
    return {"path": str(output), "sha256": _json_hash(output),
            "residual": 0, "warnings": job.get("warnings", []),
            "seal_no": "V3-" + job["id"][-8:].upper(),
            "strategy": "black"}


def _save_mapping(job: dict, payload: dict) -> None:
    reps = (payload.get("metadata") or {}).get("replacements") or []
    if not reps:
        return
    by_type: dict[str, int] = {}
    seen = set()
    pairs = []
    for rep in reps:
        fake = str(rep.get("fake") or "")
        orig = str(rep.get("orig") or "")
        if not fake or not orig or fake == orig or fake in seen:
            continue
        seen.add(fake)
        pairs.append({"fake": fake, "orig": orig,
                      "type": rep.get("etype") or "OTHER"})
        by_type[rep.get("etype") or "OTHER"] = by_type.get(rep.get("etype") or "OTHER", 0) + 1
    if not pairs:
        return
    data = {"job_id": job["id"], "name": job["name"],
            "seal": "V3-" + job["id"][-8:].upper(),
            "saved_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "pairs": len(pairs), "by_type": by_type,
            "hits": len(pairs), "coverage": 1.0,
            "replacements": pairs}
    (MAPPINGS / f"{job['id']}.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    job["ai_mapping"] = str(MAPPINGS / f"{job['id']}.json")


def _load_mapping(job_id: str) -> dict | None:
    p = MAPPINGS / f"{job_id}.json"
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _mapping_meta(m: dict) -> dict:
    return {k: m.get(k) for k in ("job_id", "name", "seal", "saved_at",
                                  "pairs", "by_type", "hits", "coverage")}


def _applicable_mappings(text: str) -> list[dict]:
    out = []
    for p in MAPPINGS.glob("*.json"):
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        fake_values = [r["fake"] for r in m.get("replacements", []) if r.get("fake")]
        hits = sum(1 for f in fake_values if f and f in text)
        if hits:
            meta = _mapping_meta(m)
            meta["hits"] = hits
            meta["coverage"] = round(hits / max(1, len(fake_values)), 4)
            out.append(meta)
    out.sort(key=lambda m: (m.get("coverage", 0), m.get("hits", 0)), reverse=True)
    return out


def _restore_bytes(content: bytes, fmt: str, mapping: dict) -> tuple[bytes, str, list[dict], list[str]]:
    pairs = []
    for rep in (mapping.get("replacements") or []):
        fake = rep.get("fake") if isinstance(rep, dict) else None
        orig = rep.get("orig") if isinstance(rep, dict) else None
        if isinstance(fake, str) and fake and isinstance(orig, str) and orig:
            pairs.append(rep)
    replacements = []
    warnings = []
    if fmt in ("text", "csv", "txt", "md"):
        raw = None
        for enc in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                raw = content.decode(enc)
                break
            except Exception:
                continue
        if raw is None:
            raise RuntimeError("decode_failed")
        text = raw
        for rep in pairs:
            fake, orig = rep.get("fake"), rep.get("orig")
            if fake and fake in text:
                n = text.count(fake)
                text = text.replace(fake, orig)
                replacements.append({"fake": fake, "orig": orig,
                                     "type": rep.get("type", "OTHER"),
                                     "label": _label(rep.get("type", "OTHER")),
                                     "count": n})
        return text.encode("utf-8"), "text", replacements, warnings
    if fmt in ("docx", "xlsx", "pptx"):
        import io
        src = io.BytesIO(content)
        out = io.BytesIO()
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                if item.filename.startswith("word/") or item.filename.startswith("xl/"):
                    try:
                        txt = data.decode("utf-8")
                    except Exception:
                        txt = None
                    if txt:
                        for rep in pairs:
                            fake, orig = rep.get("fake"), rep.get("orig")
                            if fake and orig and fake in txt:
                                n = txt.count(fake)
                                txt = txt.replace(fake, orig)
                                replacements.append({
                                    "fake": fake, "orig": orig,
                                    "type": rep.get("type", "OTHER"),
                                    "label": _label(rep.get("type", "OTHER")),
                                    "count": n})
                        data = txt.encode("utf-8")
                zout.writestr(item, data)
        return out.getvalue(), fmt, replacements, warnings
    if fmt in ("image", "tiff"):
        try:
            from PIL import Image, ImageDraw, ImageFont
            import io
            im = Image.open(io.BytesIO(content)).convert("RGB")
            from zy_v3.ocr import ocr_image
            draw = ImageDraw.Draw(im)
            for rep in pairs:
                fake, orig = rep.get("fake"), rep.get("orig")
                if not fake or not orig:
                    continue
                for line in ocr_image(im, locale="zh-Hans"):
                    if fake in (line.text or ""):
                        x0, y0, x1, y1 = line.rect
                        draw.rectangle([x0, y0, x1, y1], fill="white")
                        try:
                            font = ImageFont.truetype("msyh.ttc", max(8, int(y1 - y0)))
                        except Exception:
                            font = ImageFont.load_default()
                        draw.text((x0, y0), orig, fill="black", font=font)
                        replacements.append({"fake": fake, "orig": orig,
                                             "type": rep.get("type", "OTHER"),
                                             "label": _label(rep.get("type", "OTHER")),
                                             "count": 1})
            buf = io.BytesIO(); im.save(buf, format="PNG")
            return buf.getvalue(), "image", replacements, warnings
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"图片还原失败：{type(exc).__name__}: {exc}")
            return content, fmt, replacements, warnings
    if fmt == "pdf":
        try:
            from zy_v3.pdf_restore import restore_pdf_bytes
            data, replacements, w = restore_pdf_bytes(content, pairs, _label)
            warnings.extend(w)
            return data, "pdf", replacements, warnings
        except Exception as exc:  # noqa: BLE001
            warnings.append(f"PDF 文本层还原失败：{type(exc).__name__}: {exc}")
            return content, "pdf", replacements, warnings
    warnings.append("当前 V3 restore 支持 text/docx/xlsx/PDF；其他格式未处理")
    return content, fmt, replacements, warnings


def _verify_update_manifest() -> dict:
    p = ROOT / "update_manifest.json"
    if not p.is_file():
        return {"ok": False, "reason": "no_manifest"}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        token = str(data.get("token") or "")
        parts = token.split(".")
        if len(parts) != 3 or parts[0] != "V3U":
            return {"ok": False, "reason": "bad_token"}
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        sig = base64.urlsafe_b64decode(parts[2] + "=" * (-len(parts[2]) % 4))
        from cryptography.hazmat.primitives import serialization
        pub = serialization.load_pem_public_key((APP / "license_public.pem").read_bytes())
        pub.verify(sig, raw)
        payload = json.loads(raw.decode("utf-8"))
        return {"ok": True, **payload}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": f"verify_failed: {exc}"}


def _machine_code() -> str:
    """Stable local machine fingerprint; only a salted hash is stored/sent."""
    global _MACHINE_CACHE
    if _MACHINE_CACHE:
        return _MACHINE_CACHE
    try:
        data = json.loads(MACHINE_FILE.read_text(encoding="utf-8"))
        code = str(data.get("machine_code") or "").strip()
        if code:
            _MACHINE_CACHE = code
            return code
    except Exception:
        pass
    raw = ""
    try:
        import winreg  # type: ignore
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\Microsoft\Cryptography",
        )
        try:
            raw = str(winreg.QueryValueEx(key, "MachineGuid")[0])
        finally:
            winreg.CloseKey(key)
    except Exception:
        raw = ""
    if not raw:
        import platform
        import uuid
        raw = f"{platform.node()}|{uuid.getnode()}"
    digest = hashlib.sha256(("V3_APP|" + raw).encode("utf-8")).hexdigest().upper()
    code = "V3-" + "-".join(digest[i:i + 4] for i in range(0, 16, 4))
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        MACHINE_FILE.write_text(json.dumps({
            "machine_code": code,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "source": "machine-guid-or-host-hash",
        }, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    _MACHINE_CACHE = code
    return code


def _license_doc() -> dict:
    try:
        if LICENSE_FILE.is_file():
            data = json.loads(LICENSE_FILE.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except Exception:
        pass
    return {}


def _license_doc_write(data: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    LICENSE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                            encoding="utf-8")


def _license_state() -> dict:
    import datetime as _dt
    doc = _license_doc()
    machine = _machine_code()
    trial_used = bool(doc.get("trial_used")
                      or (doc.get("trial") or {}).get("used"))
    trial = doc.get("trial") if isinstance(doc.get("trial"), dict) else {}
    trial = dict(trial)
    trial["used"] = trial_used
    state = str(doc.get("state") or "free")
    if state == "licensed":
        state = "paid"
    expires = str(doc.get("expires") or (doc.get("license") or {}).get("expires_at") or "")
    expired = False
    if expires:
        try:
            expired = _dt.datetime.fromisoformat(expires) < _dt.datetime.now()
        except Exception:
            expired = False
    if expires and expired:
        if state in ("trial", "paid", "licensed"):
            state = "free"
    if state not in ("free", "trial", "paid", "grace"):
        state = "free"
    license_data = doc.get("license") if isinstance(doc.get("license"), dict) else {}
    license_data = dict(license_data)
    license_data.setdefault("expires_at", expires)
    license_data.setdefault("machine", doc.get("machine") or "")
    license_data.setdefault("term", "" if expires else "perpetual")
    return {
        "state": state,
        "plan": doc.get("plan") or ("trial" if state == "trial" else "none"),
        "edition": doc.get("edition") or doc.get("plan") or "",
        "expires": expires,
        "license": license_data,
        "trial": trial,
        "machine_code": machine,
        "machine_display": machine,
        "purchase_url": PURCHASE_URL or (DEFAULT_PURCHASE_URL if DESKTOP_MODE else ""),
        "commercial_url": COMMERCIAL_URL,
        "paywall_enabled": PAYWALL_ENABLED,
        "quota": {"enforced": PAYWALL_ENABLED, "unlimited": True},
        "clock_suspect": False,
    }


def _license_gate() -> tuple[bool, str, str]:
    if not PAYWALL_ENABLED:
        return True, "", ""
    state = _license_state()
    if state["state"] in ("trial", "paid", "grace") and not state.get("expires"):
        return True, "", ""
    if state["state"] in ("trial", "paid", "grace"):
        return True, "", ""
    if state.get("trial", {}).get("used"):
        return False, "license_required", "3 天试用已结束，请购买授权后继续。"
    return False, "license_required", "请先开始 3 天试用或导入授权。"


def _verify_license_key(key: str, machine: str | None = None) -> dict:
    from cryptography.hazmat.primitives import serialization
    parts = str(key or "").strip().split(".")
    if len(parts) != 3 or parts[0] != "V3":
        raise ValueError("bad_license_key")
    try:
        raw = base64.urlsafe_b64decode(parts[1] + "=" * (-len(parts[1]) % 4))
        sig = base64.urlsafe_b64decode(parts[2] + "=" * (-len(parts[2]) % 4))
    except Exception as exc:
        raise ValueError("bad_license_encoding") from exc
    pub_path = APP / "license_public.pem"
    if not pub_path.is_file():
        raise ValueError("license_public_key_missing")
    pub = serialization.load_pem_public_key(pub_path.read_bytes())
    pub.verify(sig, raw)
    payload = json.loads(raw.decode("utf-8"))
    if payload.get("product") != "V3_APP":
        raise ValueError("wrong_product")
    import datetime as _dt
    if payload.get("expires"):
        if _dt.datetime.fromisoformat(payload["expires"]) < _dt.datetime.now():
            raise ValueError("license_expired")
    want = str(machine or _machine_code()).strip()
    bound = str(payload.get("machine") or "").strip()
    if bound and want and bound != want:
        raise ValueError("license_wrong_machine")
    return payload


def _license_write(**changes) -> dict:
    """Compatibility helper: merge changes into the persisted license doc."""
    doc = _license_doc()
    doc.update(changes)
    _license_doc_write(doc)
    return _license_state()


def _checkout_products() -> dict:
    """Public S0 product catalogue. Prices are the source of truth for the page."""
    items = [
        {"id": "annual", "name": "Annual licence", "price": 149,
         "currency": "USD", "term": "12 months", "renews": False},
        {"id": "buyout", "name": "Buyout licence", "price": 499,
         "currency": "USD", "term": "perpetual", "renews": False},
    ]
    for item in items:
        item["available"] = bool(CHECKOUT_URLS.get(item["id"]))
    try:
        import cryptography as _crypto_mod  # noqa: F401
        crypto_available = True
    except Exception:  # noqa: BLE001
        crypto_available = False
    return {"products": items,
            "api_configured": bool(CREEM_API_KEY),
            "discount_configured": bool(CREEM_DISCOUNT_CODE),
            "issuer_key_present": (ROOT / "license" / "issuer_private.pem").is_file(),
            "crypto_available": crypto_available}


class Handler(BaseHTTPRequestHandler):
    server_version = "V3Workbench/0.1"

    def log_message(self, fmt, *args):
        return

    def _send_json(self, obj, status=200, headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _err(self, message, code="bad_request", status=400):
        self._send_json({"error": {"code": code, "message": message}}, status)

    def _body(self) -> bytes:
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        return self.rfile.read(n) if n else b""

    def _json(self):
        body = self._body()
        return json.loads(body.decode("utf-8")) if body else {}

    def _redirect(self, location: str):
        self.send_response(301)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _send_file(self, target: Path, name: str, cache: str = "public, max-age=86400"):
        """流式发送文件（支持 Range），用于 /updates/<包> 与旧 /dl/<kind>。"""
        size = target.stat().st_size
        start, end, status = 0, size - 1, 200
        rng = (self.headers.get("Range") or "").strip()
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)$", rng)
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = int(m.group(2)) if m.group(2) else size - 1
                else:
                    start = max(0, size - int(m.group(2)))
                    end = size - 1
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                end = min(end, size - 1)
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        self.send_header("Cache-Control", cache)
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(target, "rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(262144, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _updates_manifest(self):
        """GET /updates/latest.json：读 updates/ 目录里的 latest.json（不在 git 里）。"""
        try:
            raw = (UPDATES / "latest.json").read_bytes()
        except OSError:
            return self._err("update_manifest_missing", "not_found", 404)
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            return

    def _updates_file(self, path: str):
        """GET /updates/<filename>：优先放行当前 latest.json 列出的 4 个资产；
        清单尚未上传/尚未更新时，允许按当前 VERSION 推导的 4 个包名（回退旧 dl/），
        保证 git pull 后、新清单上传前仍可按旧/静态链接下载（不 404）；其它文件名一律 404。"""
        name = unquote(path[len("/updates/"):])
        if name == "latest.json":
            return self._updates_manifest()
        if not name or not _UPDATE_NAME_RE.match(name):
            return self._err("update_file_not_found", "not_found", 404)
        manifest = _load_updates_manifest()
        allowed = {_update_asset_name_from_manifest(manifest, k) for k in
                   ("windows_installer", "windows_portable", "macos_arm64", "macos_x64")}
        version_names = {_legacy_dl_name(k) for k in
                         ("/dl/installer", "/dl/portable", "/dl/mac-arm64", "/dl/mac-x64")}
        if name in allowed:
            bases = (UPDATES,)
        elif name in version_names:
            bases = (UPDATES, LEGACY_DL)
        else:
            return self._err("update_file_not_found", "not_found", 404)
        for base in bases:
            try:
                base_res = base.resolve()
                target = (base / name).resolve()
            except OSError:
                continue
            if str(target).startswith(str(base_res) + os.sep) and target.is_file():
                return self._send_file(target, name)
        return self._err("update_file_not_found", "not_found", 404)

    def _download(self, path: str):
        """旧 /dl/<kind> 兼容入口：优先按 updates/latest.json 解析到 updates/ 同目录文件；
        无清单/无文件时退回旧 dl/ 目录（按 VERSION 推导文件名）。"""
        manifest = _load_updates_manifest()
        key = DL_ALIASES.get(path)
        manifest_name = _update_asset_name_from_manifest(manifest, key) if key else ""
        legacy_name = _legacy_dl_name(path)
        for base in (UPDATES, LEGACY_DL):
            try:
                base_res = base.resolve()
            except OSError:
                continue
            for name in (manifest_name, legacy_name):
                if not name or not _UPDATE_NAME_RE.match(name):
                    continue
                try:
                    target = (base / name).resolve()
                except OSError:
                    continue
                if str(target).startswith(str(base_res) + os.sep) and target.is_file():
                    return self._send_file(target, target.name)
        return self._err("download_not_available", "not_found", 404)

    def _static(self, path: str):
        path = PAGE_ALIASES.get(path, path)
        # Production-compatible landing/workbench split:
        #   /, /index.html, /home  -> marketing home
        #   /app, /console         -> workbench (local product only)
        if PUBLIC_SITE and (path in ("/app", "/app/", "/console", "/console/")
                            or path == "/en/app" or path.startswith("/en/app/")):
            self.send_error(404)
            return
        # Hyphen URLs in sitemap/nav -> underscore HTML filenames.
        aliases = {
            "/en/what-is": "/en/what_is.html",
            "/en/what-is/": "/en/what_is.html",
            "/en/what-is/two-exits": "/en/what_is_two_exits.html",
            "/en/what-is/two-exits/": "/en/what_is_two_exits.html",
            "/en/what-is/rename-vs-redact": "/en/what_is_rename_vs_redact.html",
            "/en/what-is/rename-vs-redact/": "/en/what_is_rename_vs_redact.html",
            "/en/what-is/ai-on-renamed": "/en/what_is_ai_on_renamed.html",
            "/en/what-is/ai-on-renamed/": "/en/what_is_ai_on_renamed.html",
            "/en/what-is/file-upload": "/en/what_is_file_upload.html",
            "/en/what-is/file-upload/": "/en/what_is_file_upload.html",
            "/en/support-matrix": "/en/support_matrix.html",
            "/en/support-matrix/": "/en/support_matrix.html",
            "/en/for/lawyers": "/en/for_lawyers.html",
            "/en/for/lawyers/": "/en/for_lawyers.html",
            "/en/for/medical": "/en/for_medical.html",
            "/en/for/medical/": "/en/for_medical.html",
            "/en/for/geo": "/en/for_geo.html",
            "/en/for/geo/": "/en/for_geo.html",
        }
        redirects = {
            "/privacy": "/en/privacy",
            "/eula": "/en/eula",
            "/what-is": "/en/what-is",
            "/what-is/": "/en/what-is",
            "/what-is/two-exits": "/en/what-is/two-exits",
            "/what-is/two-exits/": "/en/what-is/two-exits",
            "/what-is/rename-vs-redact": "/en/what-is/rename-vs-redact",
            "/what-is/rename-vs-redact/": "/en/what-is/rename-vs-redact",
            "/what-is/ai-on-renamed": "/en/what-is/ai-on-renamed",
            "/what-is/ai-on-renamed/": "/en/what-is/ai-on-renamed",
            "/what-is/file-upload": "/en/what-is/file-upload",
            "/what-is/file-upload/": "/en/what-is/file-upload",
            "/support-matrix": "/en/support-matrix",
            "/support-matrix/": "/en/support-matrix",
            "/for/lawyers": "/en/for/lawyers",
            "/for/lawyers/": "/en/for/lawyers",
            "/for/medical": "/en/for/medical",
            "/for/medical/": "/en/for/medical",
            "/for/geo": "/en/for/geo",
            "/for/geo/": "/en/for/geo",
        }
        if path in redirects:
            self._redirect(redirects[path])
            return
        # index.html lives in the web root and references assets relatively
        # (style.css, app.js, assets/...). Serving it under /app/ or /console/
        # without rewriting breaks every subresource, so strip those prefixes.
        workbench = False
        if path in ("/app", "/app/", "/console", "/console/"):
            workbench = True
        elif path.startswith("/app/"):
            path = path[len("/app"):]
        elif path.startswith("/console/"):
            path = path[len("/console"):]
        path = aliases.get(path, path)
        if path in ("", "/", "/index.html", "/home", "/home/"):
            path = "/index.html" if (DESKTOP_MODE or workbench) else "/en/index.html"
        elif path in ("/zh", "/zh/", "/zh/index.html"):
            path = "/home.html"
        elif path in ("/zh/demo", "/zh/demo/"):
            path = "/demo.html"
        elif path in ("/zh/demo/workspace", "/zh/demo/workspace/"):
            path = "/demo_workspace.html"
        elif path in ("/app", "/app/", "/console", "/console/"):
            path = "/index.html"
        elif path in ("/demo", "/demo/"):
            path = "/demo.html"
        elif path in ("/demo/workspace", "/demo/workspace/"):
            path = "/demo_workspace.html"
        elif path in ("/en/demo", "/en/demo/"):
            path = "/en/demo.html"
        elif path in ("/en/demo/workspace", "/en/demo/workspace/"):
            path = "/en/demo_workspace.html"
        rel = path.lstrip("/")
        if rel == "" or rel.endswith("/"):
            rel = rel + "index.html"
        target = (WEB / rel).resolve()
        base = WEB.resolve()
        if not str(target).startswith(str(base)) or not target.is_file():
            # Extensionless friendly URLs: /en/pricing -> /en/pricing.html
            if not Path(rel).suffix:
                candidate = (WEB / (rel + ".html")).resolve()
                if str(candidate).startswith(str(base)) and candidate.is_file():
                    target = candidate
                else:
                    self.send_error(404)
                    return
            else:
                self.send_error(404)
                return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json", "application/xml"):
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "public, max-age=86400" if "/assets/" in path else "public, max-age=300")
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def _public_api_blocked(path: str) -> bool:
        if not PUBLIC_SITE:
            return False
        return (path == "/mcp" or path.startswith("/api/upload")
                or path.startswith("/api/jobs") or path.startswith("/api/restore")
                or path.startswith("/api/entities"))

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        try:
            if self._public_api_blocked(path):
                return self._err("not_available_on_public_site", "not_found", 404)
            if path in ("/en/app", "/en/app/"):
                path = "/en/app/index.html"
            if path.startswith("/api/"):
                return self._api_get(path, parse_qs(url.query))
            if path == "/updates/latest.json":
                return self._updates_manifest()
            if path.startswith("/updates/"):
                return self._updates_file(path)
            if path in DL_ALIASES:
                return self._download(path)
            return self._static(path)
        except Exception as exc:  # noqa: BLE001
            return self._err(f"{type(exc).__name__}: {exc}", "internal", 500)

    def do_POST(self):
        url = urlparse(self.path)
        try:
            if self._public_api_blocked(url.path):
                return self._err("not_available_on_public_site", "not_found", 404)
            if url.path.startswith("/api/") or url.path == "/mcp":
                return self._api_post(url.path, parse_qs(url.query))
            return self._err("not_found", "not_found", 404)
        except Exception as exc:  # noqa: BLE001
            return self._err(f"{type(exc).__name__}: {exc}", "internal", 500)

    def do_OPTIONS(self):
        url = urlparse(self.path)
        if url.path == "/api/claim":
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _api_get(self, path, query):
        if path == "/api/health":
            ocr_ok = False
            try:
                from zy_v3.ocr import available as _ocr_available
                ocr_ok = bool(_ocr_available())
            except Exception:
                ocr_ok = False
            return self._send_json({"version": _app_version(), "v3": True,
                                    "net": "blocked", "name": "V3",
                                    "ocr": ocr_ok,
                                    "paywall": PAYWALL_ENABLED,
                                    "desktop": bool(os.environ.get("V3_DESKTOP"))})
        if path == "/api/products":
            return self._send_json(_checkout_products())
        if path == "/api/checkout":
            product = str((query.get("product") or [""])[0]).strip().lower()
            if product not in CHECKOUT_URLS:
                return self._send_json(
                    {"error": {"code": "unknown_product",
                               "message": "Unknown checkout product."}}, 400)
            machine = str((query.get("machine_code") or query.get("machine") or [""])[0]).strip().upper().replace(" ", "")
            token = str((query.get("claim") or query.get("token") or [""])[0]).strip()
            if re.fullmatch(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", machine):
                machine = "V3-" + machine
            if not re.fullmatch(r"V3-[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", machine):
                machine = ""
            if not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", token):
                token = ""
            discount_code = str((query.get("discount_code") or query.get("discount") or [""])[0]).strip()
            if not re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", discount_code):
                discount_code = ""
            if not discount_code:
                discount_code = CREEM_DISCOUNT_CODE
            if not re.fullmatch(r"[A-Za-z0-9_.-]{2,64}", discount_code):
                discount_code = ""
            target = ""
            via_api = False
            if machine and token:
                target, checkout_id = _creem_create_checkout(product, token, machine, discount_code)
                via_api = bool(target)
                if target:
                    with _CREEM_ORDERS_LOCK:
                        data = _creem_orders_load()
                        data["claims"][token] = {
                            "token": token, "product": product, "plan": product,
                            "machine": machine, "status": "pending",
                            "checkout_id": checkout_id,
                            "discount_code": discount_code,
                            "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                        }
                        _creem_orders_save(data)
            target = target or CHECKOUT_URLS.get(product) or ""
            if target and discount_code and not via_api:
                from urllib.parse import quote
                sep = "&" if "?" in target else "?"
                target = target + sep + "discount_code=" + quote(discount_code, safe="")
            if not target:
                self.send_response(302)
                self.send_header("Location", "/en/purchase?error=unavailable")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if path == "/api/claim":
            token = _normalize_claim((query.get("token") or [""])[0])
            machine_q = _normalize_machine(
                (query.get("machine_code") or query.get("machine") or [""])[0])
            if not token and not machine_q:
                return self._send_json(
                    {"error": {"code": "bad_request", "message": "token_or_machine_required"}}, 400,
                    {"Access-Control-Allow-Origin": "*"})
            claim: dict = {}
            if token:
                with _CREEM_ORDERS_LOCK:
                    data = _creem_orders_load()
                    claim = dict((data.get("claims") or {}).get(token) or {})
                if claim and not (claim.get("licence") and claim.get("status") == "paid"):
                    recovered = _creem_reconcile_claim(token)
                    if recovered:
                        claim = recovered
            else:
                with _CREEM_ORDERS_LOCK:
                    data = _creem_orders_load()
                    claims = data.get("claims") or {}
                cands = [dict(c) for c in claims.values()
                         if isinstance(c, dict) and _normalize_machine(c.get("machine")) == machine_q]
                paid = [c for c in cands if c.get("licence")]
                pick = None
                if paid:
                    pick = max(paid, key=lambda c: str(c.get("paid_at") or c.get("created_at") or ""))
                elif cands:
                    pick = max(cands, key=lambda c: str(c.get("created_at") or ""))
                if pick:
                    token = _normalize_claim(pick.get("token")) or token
                    claim = pick
                    if not (claim.get("licence") and claim.get("status") == "paid"):
                        recovered = _creem_reconcile_claim(token)
                        if recovered:
                            claim = recovered
            if claim:
                out = {"status": claim.get("status", "pending"),
                       "plan": claim.get("plan", ""),
                       "licence_issued": bool(claim.get("licence"))}
                if claim.get("licence"):
                    out["licence"] = claim["licence"]
                if claim.get("machine"):
                    out["machine"] = claim["machine"]
                if claim.get("token"):
                    out["token"] = claim["token"]
            else:
                out = {"status": "unknown", "licence_issued": False}
            return self._send_json(out, 200, {"Access-Control-Allow-Origin": "*"})
        if path == "/api/order":
            checkout_id = str((query.get("checkout_id") or [""])[0]).strip()
            order_id = str((query.get("order_id") or [""])[0]).strip()
            email = str((query.get("email") or [""])[0]).strip().lower()
            if not checkout_id and not order_id:
                return self._err("checkout_id_required", "bad_request", 400)
            with _CREEM_ORDERS_LOCK:
                data = _creem_orders_load()
                rec = dict(_creem_find_order(data, checkout_id or order_id) or {})
            if rec and email and str(rec.get("email") or "").strip().lower() != email:
                rec = {}
            if rec and rec.get("status") == "paid" and not rec.get("licence"):
                # Self-healing: if the webhook missed/lacked metadata, reconcile via the
                # related claim (or the claim recorded for this checkout).
                claim_token = _normalize_claim(rec.get("claim"))
                if not claim_token:
                    with _CREEM_ORDERS_LOCK:
                        data = _creem_orders_load()
                        for c in (data.get("claims") or {}).values():
                            if isinstance(c, dict) and str(c.get("checkout_id") or "") == str(rec.get("checkout_id") or checkout_id):
                                claim_token = _normalize_claim(c.get("token"))
                                if claim_token:
                                    break
                if claim_token:
                    recovered = _creem_reconcile_claim(claim_token)
                    if recovered and recovered.get("licence"):
                        with _CREEM_ORDERS_LOCK:
                            data = _creem_orders_load()
                            rec = dict(_creem_find_order(data, checkout_id or order_id or rec.get("checkout_id", "")) or rec)
            if not rec:
                return self._send_json({"status": "unknown",
                                        "configured": bool(CREEM_WEBHOOK_SECRET),
                                        "licence_issued": False})
            out = {"status": rec.get("status", "paid"), "configured": True,
                   "checkout_id": rec.get("checkout_id", ""),
                   "licence_issued": bool(rec.get("licence")), "bound": bool(rec.get("licence")),
                   "plan": rec.get("plan", ""), "transfers": int(rec.get("transfers") or 0)}
            if rec.get("licence"):
                out["licence"] = rec["licence"]
            return self._send_json(out)
        if path == "/api/license/status":
            return self._send_json(_license_state())
        if path == "/api/license/machine-code":
            code = _machine_code()
            return self._send_json({"machine_code": code,
                                    "machine_display": code})
        if path == "/api/quota/status":
            return self._send_json(_license_state().get("quota", {"enforced": False}))
        if path == "/api/update/status":
            return self._send_json(UPDATE.status())
        if path == "/api/update/manifest":
            # 兼容旧版“本机签名离线更新清单”（update_manifest.json）；在线更新走 /updates/latest.json。
            return self._send_json(_verify_update_manifest())
        if path == "/api/update/download":
            m = _verify_update_manifest()
            if not m.get("ok"):
                return self._err("update_manifest_invalid", "update_failed", 400)
            pkg = ROOT / "packaging" / "dist" / str(m.get("file") or "V3_APP.zip")
            if not pkg.is_file():
                return self._err("update_package_missing", "not_found", 404)
            data = pkg.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Disposition", f'attachment; filename="{pkg.name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/packs":
            return self._send_json({"packs": []})
        if path == "/api/audit":
            events = []
            if AUDIT.is_file():
                for line in AUDIT.read_text(encoding="utf-8").splitlines():
                    try:
                        events.append(json.loads(line))
                    except Exception:
                        pass
            return self._send_json({"events": events[-200:]})
        if path == "/api/restore/mappings":
            items = []
            for mp in sorted(MAPPINGS.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
                try:
                    items.append(_mapping_meta(json.loads(mp.read_text(encoding="utf-8"))))
                except Exception:
                    pass
            return self._send_json({"mappings": items})
        if path == "/api/restore/file":
            rid = (query.get("rid") or [""])[0]
            rec = RESTORE_FILES.get(rid)
            if not rec or not Path(rec.get("out", "")).is_file():
                return self._err("restore_not_found", "not_found", 404)
            data = Path(rec["out"]).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{Path(rec["out"]).name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path == "/api/jobs":
            with LOCK:
                return self._send_json({"jobs": [_snapshot(j) for j in JOBS.values()]})
        m = re.fullmatch(r"/api/jobs/([^/]+)", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            return self._send_json(_snapshot(job))
        m = re.fullmatch(r"/api/jobs/([^/]+)/entities", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            rejected = job.get("rejected", set())
            out = []
            for ent in job.get("entities", []):
                out.append(_entity_out(ent, 0, {}, job["fmt"], 1, 1, rejected))
            # entity endpoint boxes are page-local; UI uses preview for boxes
            for ent in out:
                ent["boxes"] = []
                ent["box"] = None
            for i, mark in enumerate(job.get("marks", [])):
                out.append({"id": f"m_{i}", "type": "OTHER",
                            "label": "人工框选", "value": "",
                            "status": "accepted", "black": True,
                            "boxes": [], "box": None, "origin": "manual"})
            for key, (etype, label) in VISUAL_LABELS.items():
                for idx, item in enumerate((job.get("visual") or {}).get(key) or []):
                    out.append({"id": f"v_{key}_{idx}", "type": etype,
                                "label": label, "value": "",
                                "status": "pending", "black": False,
                                "boxes": [], "box": None, "origin": "visual",
                                "page": item.get("page", 0)})
            return self._send_json({"entities": out})
        m = re.fullmatch(r"/api/jobs/([^/]+)/preview/(\d+)", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            mode = (query.get("mode") or ["orig"])[0]
            return self._send_json(_preview(job, int(m.group(2)), mode))
        m = re.fullmatch(r"/api/jobs/([^/]+)/render/(\d+)", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            mode = (query.get("mode") or ["orig"])[0]
            png = _render_png(job, int(m.group(2)), mode)
            if not png:
                return self._err("render_unavailable", "not_found", 404)
            data = png.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        m = re.fullmatch(r"/api/jobs/([^/]+)/file", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("file_not_found", "not_found", 404)
            # mode=ai must serve the surrogate (mapping) export, not the black one:
            # the workbench download button and the restore workflow both rely on
            # this URL (2026-12-10 QA: both returned the human/black file).
            mode = str((query.get("mode") or ["human"])[0] or "human").lower()
            target = Path(job.get("output") or "")
            if mode == "ai":
                src = Path(job.get("source") or "")
                ai_path = EXPORTS / f"{job['id']}_ai{src.suffix}"
                if ai_path.is_file():
                    target = ai_path
            if not target.is_file():
                return self._err("file_not_found", "not_found", 404)
            data = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Disposition",
                             f'attachment; filename="{target.name}"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        return self._err("not_found", "not_found", 404)

    def _creem_rebind(self):
        """Move a bound licence to another device. Free once; afterwards support handles it (fee)."""
        body = self._json()
        order_id = str(body.get("order_id") or body.get("checkout_id") or "").strip()
        old = str(body.get("machine_code") or "").strip().upper().replace(" ", "")
        new = str(body.get("new_machine_code") or "").strip().upper().replace(" ", "")
        if not order_id:
            return self._err("order_id_required", "bad_request", 400)
        if not old:
            return self._err("machine_code_required", "bad_request", 400)
        if not new:
            return self._err("new_machine_code_required", "bad_request", 400)
        if re.fullmatch(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", old):
            old = "V3-" + old
        if re.fullmatch(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", new):
            new = "V3-" + new
        pattern = r"V3-[0-9A-F]{4}(?:-[0-9A-F]{4}){3}"
        if not re.fullmatch(pattern, old) or not re.fullmatch(pattern, new):
            return self._err("machine_code_invalid", "bad_request", 400)
        with _CREEM_ORDERS_LOCK:
            data = _creem_orders_load()
            rec = _creem_find_order(data, order_id)
            if not rec:
                return self._err("order_not_found", "not_found", 404)
            if str(rec.get("status") or "") != "paid":
                return self._err("order_not_paid", "conflict", 409)
            if not rec.get("licence"):
                return self._err("licence_not_bound", "conflict", 409)
            if rec.get("machine") != old:
                return self._err("machine_code_mismatch", "forbidden", 403)
            if new == old:
                return self._send_json({"ok": True, "licence": rec["licence"],
                                        "plan": rec.get("plan", ""),
                                        "transfers": int(rec.get("transfers") or 0)})
            used = int(rec.get("transfers") or 0)
            if used >= 1:
                return self._err("transfer_limit_reached", "conflict", 409)
            try:
                licence = _issue_licence_key(str(rec.get("plan") or ""), new,
                                             _licence_expiry(rec["licence"]))
            except Exception as exc:  # noqa: BLE001
                return self._err(f"licence_issue_failed: {type(exc).__name__}", "internal", 500)
            rec["prev_machine"] = old
            rec["machine"] = new
            rec["licence"] = licence
            rec["transfers"] = used + 1
            rec["transferred_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            _creem_orders_save(data)
        return self._send_json({"ok": True, "licence": licence, "plan": rec.get("plan", ""),
                                "transfers": rec.get("transfers", 0), "bound": True})

    def _creem_bind(self):
        """Bind a paid order to the machine code shown in the app's Licence page, then sign the licence."""
        body = self._json()
        checkout_id = str(body.get("checkout_id") or "").strip()
        machine = str(body.get("machine_code") or "").strip().upper().replace(" ", "")
        if not checkout_id:
            return self._err("checkout_id_required", "bad_request", 400)
        if not machine:
            return self._err("machine_code_required", "bad_request", 400)
        if re.fullmatch(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", machine):
            machine = "V3-" + machine
        if not re.fullmatch(r"V3-[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", machine):
            return self._err("machine_code_invalid", "bad_request", 400)
        with _CREEM_ORDERS_LOCK:
            data = _creem_orders_load()
            rec = _creem_find_order(data, checkout_id)
            if not rec:
                return self._err("order_not_found", "not_found", 404)
            if str(rec.get("status") or "") != "paid":
                return self._err("order_not_paid", "conflict", 409)
            if rec.get("licence"):
                if rec.get("machine") == machine:
                    return self._send_json({"ok": True, "licence": rec["licence"],
                                            "plan": rec.get("plan", ""), "bound": True})
                return self._err("licence_already_bound", "conflict", 409)
            try:
                licence = _issue_licence_key(str(rec.get("plan") or ""), machine)
            except Exception as exc:  # noqa: BLE001
                return self._err(f"licence_issue_failed: {type(exc).__name__}", "internal", 500)
            rec["licence"] = licence
            rec["licence_issued"] = True
            rec["machine"] = machine
            rec["bound_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            rec.setdefault("transfers", 0)
            claim = str(rec.get("claim") or "").strip()
            if claim:
                c = data["claims"].get(claim)
                if isinstance(c, dict):
                    c.update({"status": "paid", "licence": licence, "licence_issued": True,
                              "checkout_id": checkout_id, "machine": machine,
                              "plan": str(rec.get("plan") or "")})
                    c.setdefault("paid_at", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            _creem_orders_save(data)
        return self._send_json({"ok": True, "licence": licence,
                                "plan": rec.get("plan", ""), "bound": True})

    def _creem_webhook(self):
        """Creem webhook: verify HMAC-SHA256, store the paid order, issue the offline licence."""
        if not CREEM_WEBHOOK_SECRET:
            return self._err("webhook_not_configured", "not_configured", 503)
        raw = self._body()
        got = (self.headers.get("creem-signature") or "").strip().lower()
        want = hmac.new(CREEM_WEBHOOK_SECRET.encode("utf-8"), raw, hashlib.sha256).hexdigest()
        if not got or not hmac.compare_digest(got, want):
            return self._err("webhook_bad_signature", "unauthorized", 401)
        try:
            event = json.loads(raw.decode("utf-8"))
        except Exception:  # noqa: BLE001
            return self._err("webhook_bad_json", "bad_request", 400)
        event_type = str(event.get("eventType") or "").strip()
        evt_id = str(event.get("id") or "").strip()
        obj = event.get("object") or {}

        if event_type == "checkout.completed":
            order = obj.get("order") if isinstance(obj.get("order"), dict) else {}
            product = obj.get("product") if isinstance(obj.get("product"), dict) else {}
            checkout_id = str(obj.get("id") or order.get("checkout_id") or "").strip()
            product_id = str(product.get("id") or order.get("product") or "").strip()
            plan = CREEM_PRODUCT_PLANS.get(product_id)
            if not plan:
                plan = {14900: "annual", 49900: "buyout"}.get(order.get("amount"), "")
            if not checkout_id or not plan:
                return self._send_json({"ok": False, "ignored": "unknown_product"})
            if str(order.get("status") or obj.get("status") or "").lower() not in ("paid", "completed"):
                return self._send_json({"ok": True, "ignored": "not_paid"})
            customer = obj.get("customer") if isinstance(obj.get("customer"), dict) else {}
            with _CREEM_ORDERS_LOCK:
                data = _creem_orders_load()
                if evt_id and evt_id in data["events"]:
                    return self._send_json({"ok": True, "duplicate": True})
                ctx = _creem_extract_claim_context(event, obj, data.get("claims") or {})
                _creem_webhook_log(event, obj, ctx)
                existing = _creem_find_order(data, checkout_id)
                claim = ctx["claim"]
                machine = ctx["machine"]
                if existing and existing.get("status") == "paid":
                    if not claim:
                        claim = _normalize_claim(existing.get("claim"))
                    if not machine and claim:
                        machine = _normalize_machine(
                            ((data.get("claims") or {}).get(claim) or {}).get("machine"))
                    licence, err = _creem_fulfil_paid(
                        data, checkout_id=checkout_id,
                        plan=str(existing.get("plan") or plan), claim=claim, machine=machine,
                        order_id=str(order.get("id") or existing.get("order_id") or ""),
                        email=str(customer.get("email") or existing.get("email") or ""),
                        amount=order.get("amount", existing.get("amount")),
                        currency=str(order.get("currency") or existing.get("currency") or "USD"),
                        source="webhook")
                    if err:
                        return self._err("licence_issue_failed", "internal", 500)
                    if evt_id:
                        data["events"][evt_id] = time.time()
                    _creem_orders_save(data)
                    return self._send_json({"ok": True, "idempotent": True,
                                            "licence_issued": bool(licence)})
                licence, err = _creem_fulfil_paid(
                    data, checkout_id=checkout_id, plan=plan, claim=claim, machine=machine,
                    order_id=str(order.get("id") or ""),
                    email=str(customer.get("email") or ""),
                    amount=order.get("amount"),
                    currency=str(order.get("currency") or "USD"),
                    source="webhook")
                if err:
                    # signing key missing / broken: return 500 so Creem retries after a fix
                    return self._err("licence_issue_failed", "internal", 500)
                if evt_id:
                    data["events"][evt_id] = time.time()
                _creem_orders_save(data)
            return self._send_json({"ok": True, "licence_issued": bool(licence)})

        if event_type in ("refund.created", "dispute.created"):
            ref = str((obj.get("checkout") or {}).get("id") or "")
            order_id = str((obj.get("order") or {}).get("id") or "")
            with _CREEM_ORDERS_LOCK:
                data = _creem_orders_load()
                rec = _creem_find_order(data, ref or order_id)
                if rec:
                    rec["status"] = "refunded" if event_type == "refund.created" else "disputed"
                data["events"][evt_id] = time.time()
                _creem_orders_save(data)
            return self._send_json({"ok": True})

        return self._send_json({"ok": True, "ignored": event_type})

    def _api_post(self, path, query):
        if path in ("/mcp", "/api/mcp"):
            body = self._json()
            import mcp_server
            method = body.get("method")
            rid = body.get("id")
            if method == "initialize":
                result = {"protocolVersion": "2024-11-05",
                          "capabilities": {"tools": {}, "resources": {}, "prompts": {}},
                          "serverInfo": {"name": "zy-v3", "version": "3.0.0"}}
            elif method == "tools/list":
                result = {"tools": mcp_server._tools()}
            elif method == "tools/call":
                params = body.get("params") or {}
                result = mcp_server._call(str(params.get("name")),
                                          params.get("arguments") or {})
            elif method == "resources/list":
                result = {"resources": [
                    {"uri": "v3://runtime/status", "name": "V3 runtime status",
                     "mimeType": "application/json"},
                    {"uri": "v3://formats", "name": "Supported formats",
                     "mimeType": "application/json"}]}
            elif method == "prompts/list":
                result = {"prompts": [
                    {"name": "redact-document", "description": "Redact a local file",
                     "arguments": [{"name": "path", "required": True}]}]}
            else:
                return self._send_json({"jsonrpc": "2.0", "id": rid,
                                        "error": {"code": -32601,
                                                   "message": "method_not_found"}}, 400)
            return self._send_json({"jsonrpc": "2.0", "id": rid, "result": result})
        if path == "/api/order/bind":
            return self._creem_bind()
        if path == "/api/order/rebind":
            return self._creem_rebind()
        if path == "/api/webhook":
            return self._creem_webhook()
        if path == "/api/audit/verify":
            return self._send_json(_audit_verify())
        if path == "/api/trial/start":
            import datetime as _dt
            state = _license_state()
            if state["state"] == "paid":
                return self._err("already_licensed", "already_licensed", 409)
            if state["trial"]["used"] or state["state"] == "trial":
                return self._err("trial_already_used", "trial_already_used", 409)
            now = _dt.datetime.now()
            exp = (now + _dt.timedelta(days=3)).isoformat(timespec="seconds")
            _license_doc_write({
                "state": "trial", "plan": "trial", "expires": exp,
                "trial_used": True,
                "trial": {"used": True, "started_at": now.isoformat(timespec="seconds"),
                          "expires": exp},
                "machine": _machine_code(),
            })
            return self._send_json(_license_state())
        if path == "/api/license/import":
            data = self._json()
            key = str(data.get("key") or data.get("license") or data.get("content") or "").strip()
            if not key:
                return self._err("license_key_required", "license_required")
            try:
                payload = _verify_license_key(key)
            except Exception as exc:  # noqa: BLE001
                return self._err(f"license_invalid: {exc}", "license_invalid", 400)
            machine = _machine_code()
            exp = payload.get("expires", "")
            _license_doc_write({
                "state": "paid",
                "plan": payload.get("plan", "pro"),
                "edition": payload.get("edition") or payload.get("plan", "pro"),
                "expires": exp,
                "machine": machine,
                "license": {
                    "expires_at": exp,
                    "term": payload.get("term") or ("perpetual" if not exp else "subscription"),
                    "machine": machine,
                    "updates_until": payload.get("updates_until", ""),
                },
                "trial_used": bool(_license_doc().get("trial_used")),
                "license_seal": hashlib.sha256(key.encode()).hexdigest()[:16],
            })
            return self._send_json(_license_state())
        if path == "/api/update/check":
            # 在线检查 /updates/latest.json；按平台/架构选择资产，平台隔离见 app/updater.py。
            return self._send_json(UPDATE.check())
        if path == "/api/update/download":
            return self._send_json(UPDATE.start_download())
        if path == "/api/update/install":
            return self._send_json(UPDATE.install())
        if path == "/api/restore/upload":
            body = self._body()
            name = _safe_name(self.headers.get("X-Filename", "restore"))
            ext = Path(name).suffix.lower()
            rid = _jid("r")
            target = RESTORES / (rid + ext)
            target.write_bytes(body)
            text = ""
            fmt = _fmt_of(target)
            try:
                if fmt in ("text",):
                    for enc in ("utf-8-sig", "utf-8", "gb18030"):
                        try:
                            text = body.decode(enc); break
                        except Exception:
                            continue
                elif fmt == "pdf":
                    import pypdfium2 as pdfium
                    doc = pdfium.PdfDocument(str(target))
                    text = "\n".join(doc[i].get_textpage().get_text_range()
                                      for i in range(len(doc)))
                    doc.close()
                elif fmt in ("docx", "xlsx", "pptx"):
                    import io
                    with zipfile.ZipFile(io.BytesIO(body)) as z:
                        text = "\n".join(z.read(n).decode("utf-8", "ignore")
                                          for n in z.namelist()
                                          if n.endswith(".xml"))
            except Exception:
                text = ""
            cands = _applicable_mappings(text) if text else []
            if not cands:
                # Scanned/rasterized PDFs have no text layer; let the user pick
                # a mapping manually and OCR at restore time.
                for mp in sorted(MAPPINGS.glob("*.json"),
                                 key=lambda p: p.stat().st_mtime, reverse=True):
                    try:
                        meta = _mapping_meta(json.loads(mp.read_text(encoding="utf-8")))
                        if meta.get("job_id") not in {c.get("job_id") for c in cands}:
                            cands.append(meta)
                    except Exception:
                        pass
            RESTORE_FILES[rid] = {"name": name, "path": str(target),
                                  "text": text, "fmt": fmt}
            _audit("restore_upload", "", {"restore_id": rid})
            return self._send_json({"restore_id": rid, "name": name,
                                    "format": fmt, "bytes": len(body),
                                    "sha256": _json_hash(target),
                                    "chars": len(text),
                                    "preview": text[:400],
                                    "candidates": cands,
                                    "candidates_total": len(cands),
                                    "notes": []})
        if path == "/api/restore/run":
            data = self._json()
            rid = str(data.get("restore_id") or "")
            jid = str(data.get("job_id") or "")
            rec = RESTORE_FILES.get(rid)
            mapping = _load_mapping(jid)
            if not rec or not mapping:
                return self._err("mapping_not_found", "mapping_not_found", 404)
            src = Path(rec["path"])
            ext = src.suffix.lower() or ".txt"
            out = RESTORES / f"{rid}_restored{ext}"
            out.write_bytes(_restore_bytes(src.read_bytes(), rec["fmt"], mapping)[0])
            replacements = _restore_bytes(src.read_bytes(), rec["fmt"], mapping)[2]
            RESTORE_FILES[rid]["out"] = str(out)
            total = sum(int(r.get("count") or 1) for r in replacements)
            result = {"restore_id": rid, "job_id": jid,
                      "job_name": mapping.get("name"),
                      "seal": mapping.get("seal"),
                      "format": rec["fmt"],
                      "strategy": "surrogate",
                      "counts": {"hits": total, "unique_replaced": len(replacements)},
                      "replacements": replacements,
                      "outputs": [{"kind": "main", "url": f"/api/restore/file?rid={rid}&kind=main", "name": out.name, "bytes": out.stat().st_size}],
                      "by_type": mapping.get("by_type") or {},
                      "warnings": []}
            _audit("restore_run", jid, {"restore_id": rid, "hits": total})
            return self._send_json(result)
        if path == "/api/upload":
            body = self._body()
            name = _safe_name(self.headers.get("X-Filename", "file"))
            ext = Path(name).suffix.lower()
            if ext not in ALLOWED:
                return self._err("unsupported_format", "unsupported_format")
            uid = _jid("u")
            target = UPLOADS / (uid + ext)
            target.write_bytes(body)
            UPLOADED[uid] = {"name": name, "path": str(target),
                             "size": len(body)}
            _audit("upload", "", {"upload_id": uid, "size": len(body)})
            return self._send_json({"upload_id": uid, "name": name,
                                    "size": len(body)})
        if path == "/api/jobs":
            allowed, gate_code, gate_msg = _license_gate()
            if not allowed:
                return self._err(gate_msg, gate_code, 402)
            data = self._json()
            up = UPLOADED.get(str(data.get("upload_id") or ""))
            if not up:
                return self._err("upload_not_found", "not_found", 404)
            jid = _jid("j")
            src = Path(up["path"])
            job = {"id": jid, "name": up["name"], "source": str(src),
                   "fmt": _fmt_of(src), "stage": "queued",
                   "progress": 0, "note": "排队中", "pages": 1,
                   "entities": [], "rejected": set(), "marks": [],
                   "warnings": [], "created": _now(),
                   "mode": "human",
                   "locale": _norm_locale(data.get("locale")),
                   "review_required": True}
            JOBS[jid] = job
            _save_job(job)
            _audit("create_job", jid, {"fmt": job["fmt"]})
            EXECUTOR.submit(_run_job, job)
            return self._send_json({"job_id": jid, "id_card_mode": "fields",
                                    "locale": job["locale"]})
        m = re.fullmatch(r"/api/jobs/([^/]+)/entities/([^/]+)", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            data = self._json()
            action = str(data.get("action") or "")
            eid = unquote(m.group(2))
            target = next((e for e in job.get("entities", []) if e.id == eid), None)
            if target is None and eid.startswith("m_"):
                try:
                    idx = int(eid[2:])
                    job["marks"].pop(idx)
                except Exception:
                    pass
                return self._send_json(_snapshot(job))
            if target is None and eid.startswith("v_"):
                job.setdefault("visual_resolved", set()).add(eid)
                if action == "accept":
                    try:
                        _, key, idx = eid.split("_", 2)
                        item = (job.get("visual") or {}).get(key, [])[int(idx)]
                        page_no = int(item.get("page", 0))
                        meta = (job.get("page_meta") or [{}])[page_no]
                        pw = max(1.0, float(meta.get("width") or 1))
                        ph = max(1.0, float(meta.get("height") or 1))
                        r = item["rect"]
                        job["marks"].append({
                            "page": page_no,
                            "rect": [float(r[0]) / (pw * 120 / 72),
                                     float(r[1]) / (ph * 120 / 72),
                                     (float(r[2]) - float(r[0])) / (pw * 120 / 72),
                                     (float(r[3]) - float(r[1])) / (ph * 120 / 72)],
                            "etype": "OTHER", "value": ""})
                    except Exception:
                        pass
                _save_job(job)
                _audit("visual_" + action, job["id"], {"eid": eid})
                return self._send_json(_snapshot(job))
            if target is not None:
                val = _norm(target.value)
                if action == "reject":
                    job["rejected"].add(val)
                elif action == "restore":
                    job["rejected"].discard(val)
            _audit("entity_" + action, job["id"], {"eid": eid})
            _save_job(job)
            _submit_reprocess(job)
            return self._send_json({"ok": True, "job": _snapshot(job)})
        m = re.fullmatch(r"/api/jobs/([^/]+)/accept-all", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            for key, (etype, label) in VISUAL_LABELS.items():
                for idx, item in enumerate((job.get("visual") or {}).get(key) or []):
                    eid = f"v_{key}_{idx}"
                    if eid in (job.get("visual_resolved") or set()):
                        continue
                    job.setdefault("visual_resolved", set()).add(eid)
                    page_no = int(item.get("page", 0))
                    meta = (job.get("page_meta") or [{}])[page_no]
                    pw = max(1.0, float(meta.get("width") or 1))
                    ph = max(1.0, float(meta.get("height") or 1))
                    r = item["rect"]
                    job["marks"].append({"page": page_no,
                        "rect": [float(r[0]) / (pw * 120 / 72),
                                 float(r[1]) / (ph * 120 / 72),
                                 (float(r[2]) - float(r[0])) / (pw * 120 / 72),
                                 (float(r[3]) - float(r[1])) / (ph * 120 / 72)],
                        "etype": "OTHER", "value": ""})
            job["cache_token"] = secrets.token_hex(4)
            _save_job(job)
            _audit("accept_all", job["id"], {})
            return self._send_json({"ok": True})
        m = re.fullmatch(r"/api/jobs/([^/]+)/mark", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            data = self._json()
            page = int(data.get("page") or 0)
            rect = data.get("rect")
            value = str(data.get("value") or "")
            if not value and not (isinstance(rect, list) and len(rect) >= 4):
                return self._err("bad_rect", "bad_request")
            job["marks"].append({"page": page,
                                 "rect": [float(v) for v in (rect or [0, 0, 0, 0])[:4]],
                                 "etype": str(data.get("etype") or "OTHER"),
                                 "value": value})
            _save_job(job)
            _audit("mark", job["id"], {"page": page, "etype": data.get("etype")})
            job["cache_token"] = secrets.token_hex(4)
            return self._send_json({"added": 1, "propagated": 0})
        m = re.fullmatch(r"/api/jobs/([^/]+)/export", path)
        if m:
            job = JOBS.get(m.group(1))
            if not job:
                return self._err("job_not_found", "not_found", 404)
            data = self._json()
            info = _export(job, str(data.get("mode") or "human"))
            _audit("export", job["id"], {"sha256": info.get("sha256", "")[:16]})
            return self._send_json({"result": info, **info})
        m = re.fullmatch(r"/api/jobs/([^/]+)/minor-strict", path)
        if m:
            data = self._json()
            return self._send_json({"ok": True})
        m = re.fullmatch(r"/api/jobs/([^/]+)/cancel", path)
        if m:
            return self._send_json({"ok": True})
        return self._err("not_found", "not_found", 404)


def _prewarm_visual() -> None:
    if os.environ.get("ZY_V3_VISUAL_MODELS", "0").strip().lower() in ("", "0", "false", "no", "off"):
        return
    try:
        from zy_v3 import visual_models
        visual_models.warmup()
    except Exception:
        pass


def create_server(host: str | None = None, port: int | None = None) -> ThreadingHTTPServer:
    """Initialise jobs/worker pool and return a bound HTTP server (not started)."""
    global WORKER_POOL
    _load_jobs()
    try:
        from daemon_pool import DaemonPool
        WORKER_POOL = DaemonPool(int(os.environ.get("V3_WORKER_CONCURRENCY", "2")),
                                 DATA / "jobs")
    except Exception:
        WORKER_POOL = None
    threading.Thread(target=_prewarm_visual, name="v3-visual-prewarm", daemon=True).start()
    return ThreadingHTTPServer((host or HOST, port or PORT), Handler)


def main() -> None:
    server = create_server()
    print(f"V3_APP workbench http://{server.server_address[0]}:{server.server_address[1]}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        try:
            server.server_close()
        except Exception:
            pass
        pool = WORKER_POOL
        if pool is not None:
            try:
                pool.close()
            except Exception:
                pass


if __name__ == "__main__":
    main()
