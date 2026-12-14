# Checkout pages

Pages:

```text
/en/purchase           main checkout page
/en/order-complete     Creem success return
/en/order-cancelled    Creem cancel/failure return
```

Assets:

```text
app/web/assets/purchase-v2.css
app/web/assets/purchase-v2.js
app/web/assets/order-status-v2.js
```

## Current state

- S0 works without JS: prices and Buy links are plain HTML.
- Buy links go to `/api/checkout?product=annual|buyout`.
- Without Creem checkout URLs configured, `/api/checkout` redirects back to
  `/en/purchase?error=unavailable`; the page shows S6. It never fakes a payment.
- `/api/order` returns `status: unknown` until a real order store/webhook exists.
- `/api/webhook` fails closed:
  - no secret: `503 webhook_not_configured`
  - secret present but handler not implemented: `501 webhook_processing_not_implemented`

## Configure Creem checkout URLs

```powershell
$env:V3_CREEM_CHECKOUT_ANNUAL="https://creem.io/checkout/..."
$env:V3_CREEM_CHECKOUT_BUYOUT="https://creem.io/checkout/..."
$env:V3_CREEM_WEBHOOK_SECRET="..."
```

Restart the V3 server after setting them.

## Not yet implemented

The page layer is complete, but the following require Creem credentials and
order fulfillment work:

- real `/api/checkout` hosted links;
- Creem webhook signature verification + idempotency;
- SQLite order store (`data/orders.db`);
- Ed25519 licence issuance;
- email delivery;
- refund/revocation webhook.

Do not enable a paid traffic campaign until those are completed and tested in
Creem test mode. The current fallback is intentionally fail-closed.
