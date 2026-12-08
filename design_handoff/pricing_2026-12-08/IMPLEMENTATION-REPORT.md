# Implementation Report — V3 pricing + Seclus Data rebrand

Date: 2026-12-08
Target: `D:\DSH_DESKTOP_WORKSPACE\V3_APP\app\web`
Preview: <http://127.0.0.1:8771/en/pricing> (V3 server on 8771)

## 1. Pricing page

Route: `/en/pricing`
File: `app/web/en/pricing.html`
CSS: `app/web/assets/functional/pricing-2026.css` (new, loaded after `site-functional.css`)

Final offers:

```text
ANNUAL   $149 / year   Start 3-day trial · Buy annual
BUYOUT   $499 / once   Buy lifetime · Contact sales
```

Implemented per handoff:

- H1: “One product. Two ways to own it.”
- Hero sub: $149/year or $499 once; full features, local-only, 3-day trial.
- Exactly two paid cards; Annual highlighted, Buyout quieter.
- “Everything included” strip.
- 3-question FAQ.
- Short fine print: USD, tax/final settlement by sales, de-identification ≠ anonymisation.
- Removed all Pro / Team / Enterprise / Agency / Founding / Pilot copy.
- Removed the old long personal benefit list, buyout section, 3-step flow, and 6-item FAQ.
- Main content 778 extracted characters (<1,200 target).
- Desktop 1,837 px full page (was 2,992), mobile 390 px → 2,455 px (was 5,146).

CTA targets verified 200:

- `/en/download` — start trial
- `/en/purchase` — buy annual / buy lifetime
- `mailto:contact@blctek.com` — contact sales

Domestic `/pricing` CNY prices are unchanged: ¥99 / ¥129 / ¥399.

## 2. Footer repair

The pricing page loads `assets/functional/license.css`, whose generic `.footer { display:flex }` turned the V5 footer into a horizontal flex row: the black `NAMES STAY / FILES TRAVEL` band was only ~74% wide, and `site-functional.css` left muted light colors on the cream footer, so links and legal text were low-contrast.

Fixed in `pricing-2026.css` under the pricing page scope:

- `.footer--v5` restored to block layout, full width.
- Black band restored to 100% width, two columns, full padding.
- Footer background stays paper `#F2EFE6`, text restored to dark ink (`#2F2B24` / `#4E4638` / `#5D5344`).
- Footer links, More links, bottom legal line, ghost CTA all readable.
- Mobile 390: band stacks to one column, full width.

Verified: footer band width 1440/1440 and 390/390; no horizontal overflow.

Screenshots: `implemented/pricing-footer-final-1440.png`, `implemented/pricing-footer-final-full.png`, `implemented/pricing-footer-fixed-390.png`.

## 3. Secondary old-price cleanup

Updated:

- `en/index.html` — pricing section now Annual $149 / Buyout $499.
- `en/license.html` — price card and renewal line now $149 / $499.
- `en/faq.html` — pricing paragraph.
- `en/for_geo.html`, `en/for_lawyers.html`, `en/for_medical.html` — CTA price lines.
- `en/what_is_ai_on_renamed.html`, `en/what_is_file_upload.html`, `en/what_is_rename_vs_redact.html`, `en/what_is_two_exits.html` — CTA price lines.
- `en/demo.html` — JSON-LD Offer updated to $149 and $499.
- `en/purchase.html` — display page rewritten to two offers; removed Pro/Team section and old prices.

Old overseas values (`$99`, `$129`, `$399`, “first year”, “renewal”) now have zero hits in all English HTML/JS source.

## 4. Product rename: Sanitized Data → Seclus Data

Applied across 67 web page/asset files:

- Visible brand: `Sanitized Data` → `Seclus Data`
- Uppercase brand: `SANITIZED_DATA` → `SECLUS_DATA`
- Identifiers/artifacts: `Sanitized_Data*` → `Seclus_Data*`
- Logos/favicons: SVG `<title>` updated.
- `llms.txt` updated.
- English workbench static UI + `console-en.js` updated.
- English demo JS brand strings updated.
- Chinese pages keep 数据隐站 as the Chinese brand; their English subtitle/footer now uses `SECLUS_DATA`.

Verified: zero literal `Sanitized Data`, `SANITIZED_DATA`, `Sanitized_Data`, `SANITIZED DATA` remain in served web HTML/JS/SVG/TXT/CSS/XML.

Exceptions / follow-ups:

- `app/web/downloads/` historical binary filenames still contain `Sanitized_Data`; page display names are updated to `Seclus_Data`, but /dl release artifacts should be renamed when the next build is packaged.
- MCP install paths/examples on the page now show `Seclus_Data`; the packaged installer directory and `Seclus_Data_MCP.exe` must be renamed in the next build, otherwise use the actual installed path.
- `_backup_*` directories under `app/web` are old snapshots and were excluded from rename.
- `og.png` and social images still use the old visual brand; regenerate after the visual identity is finalized.
- MCP machine identifier `sanitized-data` (stdio server key/tool namespace) was kept for client compatibility; it is not the visible product name.
- Generic “SANITIZED / ALIAS” document-state labels were kept; they describe processed content, not the product name.

## 5. QA

- `/en/pricing` 200; 2 cards; no console/pageerror; no failed resources.
- 1440 / 1024 / 390: `scrollWidth == viewport`.
- 27 English pages return 200; no old brand or old prices in visible text.
- `/en/download` and `/en/license` have expected missing local endpoints (`/updates/latest.json`, `/api/license/events`) only; not related to this change.
- English workbench opens at `/en/app` and shows Seclus Data.
- Domestic `/pricing` remains CNY and unchanged.

Screenshots: `design_handoff/pricing_2026-12-08/implemented/`.

## 6. Files

Changed: 67 existing HTML/JS/SVG/TXT files + `en/purchase.html`, `en/pricing.html`.
Added: `app/web/assets/functional/pricing-2026.css`.
Backup: move before commit; see local backup directory `D:\DSH_DESKTOP_WORKSPACE\V3_APP_BACKUP_20261208_pricing_brand` (outside the repo).


## 7. Post-implementation decisions (2026-12-08)

### Brand

- **Seclus Data is confirmed** as the overseas V3 brand.
- Domestic China remains **数据隐站 / Sanitized_Data** and is operated separately.
- Brand rules are documented in `docs/BRAND_OVERSEAS.md`.

### macOS

- macOS installer debugging is **not finished**.
- macOS is **not advertised as supported** and **not offered for download**.
- Pricing page now says Windows 10–11 only.
- Download page now only offers Windows installer / portable; macOS is marked
  “in preparation” without a download link.
- Support matrix marks macOS as “in preparation”.
- Removed macOS claims from English marketing pages and FAQ.
- Historical changelog entries may still mention old macOS builds; they are
  release history, not current support claims.
