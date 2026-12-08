# Current Pricing Page Audit

## Current overseas page

Route: `/en/pricing`  
File: `app/web/en/pricing.html`  
CSS: `app/web/assets/functional/pricing.css`  
JS: `app/web/assets/functional/pricing.js`

Current headline:

```text
First year $99, renewal $129, buyout $399
```

Current body is too dense:

| Metric | Current |
|---|---:|
| Desktop page height | 2,992 px |
| Mobile page height | 5,146 px |
| Extracted text | ~4,682 chars |
| Main sections | 5 |
| Feature bullets | 2 lists + 3-step + 6 FAQ |

Problems:

1. Old overseas prices still displayed.
2. Personal card has 7 feature rows plus a separate 6-row benefit list.
3. Separate buyout section, separate pro/team section, separate 3-step section, 6 FAQ items.
4. “MCP access” is in the Personal card but the current comparison implies it is an add-on elsewhere.
5. CTA says “Buy / contact sales” while the page also says display pricing only — unclear.
6. Desktop is acceptable visually, but mobile is very long.
7. Some capability copy is ahead of actual product readiness (batch/team still planned).

## Current domestic page

Route: `/pricing`  
File: `app/web/pricing.html`

Current domestic prices:

```text
首年 ¥99 / 续费 ¥129 / 买断 ¥399
```

**Do not change this page’s CNY prices unless business explicitly asks.**
If the layout is shared, only redesign the overseas page first.

## Old-price locations that must be checked

### Overseas / English

- `app/web/en/pricing.html` — hero, personal card, buyout, FAQ
- `app/web/en/index.html` — PRICING section
- `app/web/en/license.html` — price card
- `app/web/en/faq.html` — pricing paragraph
- `app/web/en/for_lawyers.html` — CTA price line
- `app/web/en/for_medical.html` — CTA price line
- `app/web/en/for_geo.html` — CTA price line
- `app/web/en/what_is_ai_on_renamed.html` — CTA price line
- `app/web/en/what_is_file_upload.html` — CTA price line
- `app/web/en/what_is_rename_vs_redact.html` — CTA price line
- `app/web/en/what_is_two_exits.html` — CTA price line
- `app/web/en/demo.html` — JSON-LD Offer price `99`
- `app/web/en/download.html` — pricing link context
- `app/web/en/compare.html`, `eula.html`, `support_matrix.html` — pricing link context

### Domestic / Chinese

- `app/web/pricing.html`
- `app/web/index.html`
- `app/web/license.html`
- `app/web/faq.html`
- `app/web/for_lawyers.html`, `for_medical.html`, `for_geo.html`
- `app/web/what_is_*.html`
- `app/web/purchase.html`

For this handoff, only the English/overseas price copy is in scope. The
Chinese page can use the new simplified layout later, but must keep CNY values
unless a separate business decision is made.

## Page sections to remove/merge

Recommended:

```text
Keep:    Hero
Keep:    3 tier cards
Keep:    “All plans include” strip
Keep:    Enterprise + buyout compact strips
Keep:    3-question FAQ
Remove:  long Personal benefit list
Remove:  separate buyout card
Remove:  3-step “Download / Buy / Import” section
Remove:  long legal paragraph
Remove:  6 FAQ items; keep 3
```
