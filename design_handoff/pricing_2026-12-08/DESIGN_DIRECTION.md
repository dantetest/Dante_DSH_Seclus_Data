# Design Direction

## Reference

Use the existing Sanitized Data visual language, not a generic SaaS pricing template.

- Reference site: https://sd.blctek.com/
- Current page: `/en/pricing`
- Existing tokens: near-black `#070708`, lime signal `#C8FF3D`, serif display face, IBM Plex Mono labels.
- Existing files:
  - `app/web/en/pricing.html`
  - `app/web/assets/functional/pricing.css`
  - `app/web/assets/functional/pricing.js`

The redesign should feel like an editorial product page, not a spreadsheet.

## Target hierarchy

1. **Eyebrow + one-line outcome**
2. **One concise subline:** 3-day trial, local-only, no account
3. **Optional Founding banner** (single line)
4. **Three cards**:
   - Personal / Pro / Team
   - price first, short label second
   - 2–3 trust/feature lines max
   - one primary CTA
5. **“Included in every plan” strip**
6. **Two compact strips:** Enterprise / Buyout
7. **3 FAQs**
8. Short fine print

Do not add:

- a fourth primary card;
- a long comparison table;
- a separate 3-step process section;
- multiple feature lists per plan;
- a wall of FAQ items.

## Desktop layout

```text
┌──────────────────────────────────────────────────────────┐
│ nav                                                      │
├──────────────────────────────────────────────────────────┤
│ PRICING · OVERSEAS                                       │
│ Simple pricing for serious document work                 │
│ Full redaction, offline. 3-day full trial.               │
│                                                          │
│ [ optional Founding 100 banner ]                         │
│                                                          │
│ ┌────────────┐  ┌────────────┐  ┌────────────┐          │
│ │ PERSONAL   │  │ PRO        │  │ TEAM       │          │
│ │ $149/year  │  │ $249/year  │  │ $799/year  │          │
│ │ 1 device   │  │ 1 device   │  │ 5 seats    │          │
│ │ CTA        │  │ CTA        │  │ CTA        │          │
│ └────────────┘  └────────────┘  └────────────┘          │
│                                                          │
│ Included in every plan: ...                              │
│                                                          │
│ Enterprise from $8,000/year · Contact sales              │
│ Buyout $499 one-time · Contact sales                     │
│                                                          │
│ FAQ (3)                                                  │
│ Fine print                                               │
└──────────────────────────────────────────────────────────┘
```

## Mobile

- Cards stack vertically.
- Price is the first bold element; CTA visible without expanding.
- Remove side-by-side benefit columns.
- Keep hero under one viewport where possible.
- Sticky footer CTA is optional; do not cover content.

## Visual emphasis

- Highlight **one** card only. Default: Pro, but only when business confirms Pro.
- If Pro is not ready, highlight Personal or none.
- Use lime for the selected card border/badge and primary CTA; do not use lime for every line.
- Keep card backgrounds close to page background; use border/depth rather than heavy gradients.
- Prices use the display face at large size; currency and period should be visually secondary.

## Copy density

Target:

```text
Desktop page < 1,800 extracted characters
Mobile page < 2,200 extracted characters
Cards: <= 5 lines of body copy each
FAQ: 3 questions
```

Current English page is ~4,682 characters; cut more than half.
