# Pricing Page Redesign — Handoff

Prepared: 2026-12-08  
For: designer session  
Product: V3 / Sanitized Data overseas site  
Primary page: `/en/pricing`

## TL;DR

The current overseas pricing page still shows the **old display prices**:

```text
$99 first year / $129 renewal / $399 buyout
```

The overseas pricing target from the internal product-selection report is:

```text
Founding 100     $99 / year   (optional limited campaign)
Personal         $149 / year  (1 device)
Pro              $249 / year  (professional use)
Team             $799 / year  (5 seats)
Enterprise       from $8,000 / year
Buyout           $499 one-time
```

Primary job:

> Update the overseas pricing page to the new USD prices and simplify the page.  
> Keep the domestic Chinese CNY page out of scope unless explicitly asked.

## What is in this package

| File | Purpose |
|---|---|
| `BRIEF.md` | Scope, business rules, non-goals |
| `PRICING_SPEC.md` | Final price table, tier logic, CTA rules |
| `CURRENT_AUDIT.md` | What is wrong today, all old-price locations |
| `COPY.md` | Ready-to-use EN/CN copy, max lengths |
| `DESIGN_DIRECTION.md` | Layout, hierarchy, visual direction, wireframe |
| `ACCEPTANCE.md` | QA checklist before handoff/merge |
| `sources.md` | Internal pricing source and competitor anchors |
| `pricing.spec.json` | Machine-readable prices |
| `screens/` | Current desktop/mobile screenshots + extracted page text |

## Important boundary

This is a **design + copy handoff**, not a payment integration.

- Do not invent new product capabilities.
- Do not wire new payment SKUs.
- Keep existing `data-sku` and `/purchase` hooks unless engineering confirms.
- Pro / Team / Enterprise are **contact sales** until the commercial flow is actually enabled.
- English page is **USD display pricing**; final tax/settlement still confirmed by sales.

## Definition of done

```text
[ ] /en/pricing shows $149 Personal, not $99 first year
[ ] Three primary cards only: Personal / Pro / Team
[ ] Enterprise is a compact contact strip, not a fourth full card
[ ] Buyout is one short line/link, not a full section
[ ] Old $99 / $129 / $399 overseas copy removed
[ ] Domestic CNY pricing untouched
[ ] EN body copy reduced from ~4.6k chars to target <2k chars
[ ] Desktop + 390px mobile verified
[ ] No broken /purchase, /license, /download links
```
