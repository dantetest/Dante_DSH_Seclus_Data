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

## Target hierarchy

1. **Eyebrow + one-line outcome**
2. **One concise subline:** two ways to own it, 3-day trial, local-only
3. **Two cards only**:
   - Annual $149/year
   - Buyout $499 one-time
4. **“Everything included” strip**
5. **3 FAQs**
6. Short fine print

Do not add:

- a third paid card;
- Pro/Team/Enterprise/Agency/Founding/Pilot;
- a comparison table;
- a 3-step process section;
- multiple feature lists per card;
- a wall of FAQ items;
- a “more plans” link.

## Desktop layout

```text
┌──────────────────────────────────────────────────────────┐
│ nav                                                      │
├──────────────────────────────────────────────────────────┤
│ PRICING · OVERSEAS                                       │
│ One product. Two ways to own it.                         │
│ $149/year or $499 once. Full features. 3-day trial.      │
│                                                          │
│ ┌──────────────────┐   ┌──────────────────┐              │
│ │ ANNUAL           │   │ BUYOUT           │              │
│ │ $149 / year      │   │ $499 / once      │              │
│ │ Full features    │   │ Full features    │              │
│ │ 1 device         │   │ 1 device         │              │
│ │ Start trial      │   │ Buy lifetime     │              │
│ └──────────────────┘   └──────────────────┘              │
│                                                          │
│ Everything included: local-only · true deletion · ...    │
│                                                          │
│ FAQ (3)                                                  │
│ Fine print                                               │
└──────────────────────────────────────────────────────────┘
```

## Mobile

- Two cards stack vertically.
- Price is the first bold element; CTA visible without expanding.
- Hero should fit one viewport where possible.
- No horizontal scroll.

## Visual emphasis

- Highlight **one** card only. Default: Annual.
- Use lime for the annual card border/badge and primary CTA.
- Buyout uses a quieter border/background, not a second competing accent.
- Prices use the display face at large size; currency/period secondary.
- Keep card copy to 3–4 lines.

## Copy density target

```text
Desktop page < 1,200 extracted characters
Mobile page < 1,400 extracted characters
Cards: 3–4 lines each
FAQ: 3 questions
```

Current English page is ~4,682 characters; this is a >70% reduction.
