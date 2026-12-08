# Pricing Page Redesign — Handoff

Prepared: 2026-12-08  
Updated: 2026-12-08 — **final price decision**  
For: designer session  
Product: V3 / Sanitized Data overseas site  
Primary page: `/en/pricing`

## Final decision

Only two paid offers remain:

```text
Personal Annual    $149 / year
Personal Buyout    $499 / one-time
```

There is **no** Pro, Team, Enterprise, Agency, Founding, or Pilot offer on this page.
Do not add a third paid card, a “contact sales for more tiers” row, or a hidden
higher tier.

## TL;DR

The current overseas page still shows:

```text
$99 first year / $129 renewal / $399 buyout
```

Replace it with a short, two-offer page:

```text
$149 / year       or       $499 once
```

Primary job:

> Update `/en/pricing` to the final two prices and simplify the page.  
> Keep the domestic Chinese CNY page out of scope.

## What is in this package

| File | Purpose |
|---|---|
| `BRIEF.md` | Scope, business rules, non-goals |
| `PRICING_SPEC.md` | Final two-price model and CTA rules |
| `CURRENT_AUDIT.md` | What is wrong today and where old prices live |
| `COPY.md` | Ready-to-use EN/CN copy |
| `DESIGN_DIRECTION.md` | Two-card layout, hierarchy, wireframe |
| `ACCEPTANCE.md` | QA checklist before merge |
| `sources.md` | Business decision + reference rationale |
| `pricing.spec.json` | Machine-readable final prices |
| `screens/` | Current desktop/mobile screenshots and text |

## Definition of done

```text
[ ] /en/pricing shows exactly two paid offers: $149/year and $499 one-time
[ ] No Pro / Team / Enterprise / Agency / Founding / Pilot copy
[ ] No old $99 / $129 / $399 overseas prices
[ ] Annual card is primary; Buyout is a clear secondary card
[ ] Three-day trial remains visible
[ ] English body copy target < 1,200 extracted characters
[ ] Desktop + 390px mobile verified
[ ] Domestic CNY pricing untouched
```
