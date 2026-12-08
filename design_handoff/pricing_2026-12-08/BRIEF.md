# Brief

## Goal

Redesign the overseas pricing page so it:

1. Shows the **final overseas prices**:
   - **$149/year**
   - **$499 one-time**
2. Removes all other tiers and “contact sales for more plans” clutter;
3. Is much shorter than the current page;
4. Keeps the existing brand, local-processing proof, and 3-day trial;
5. Does not overpromise or invent payment flows.

## Audience

- Small law firms / legal ops
- Translation and localisation companies handling Chinese documents
- Finance / compliance teams
- Individual professionals who need offline redaction before using AI

They need one clear choice, not a tier matrix.

## Page scope

Primary:

```text
app/web/en/pricing.html
app/web/assets/functional/pricing.css
```

Secondary copy cleanup for old overseas prices:

```text
app/web/en/index.html
app/web/en/license.html
app/web/en/faq.html
app/web/en/for_lawyers.html
app/web/en/for_medical.html
app/web/en/for_geo.html
app/web/en/what_is_*.html
app/web/en/demo.html (JSON-LD offer price)
```

Do **not** change:

- domestic CNY prices on `app/web/pricing.html` unless separately approved;
- payment/backend logic;
- `/purchase`, `/license`, `/download` routes;
- the public homepage layout beyond the small pricing section.

## Final business rules

- Only two paid offers.
- **$149/year** is the primary offer.
- **$499 one-time** is the secondary offer.
- No Pro, Team, Enterprise, Agency, Founding, or Pilot offer.
- No free tier; 3-day full trial.
- USD only on the English overseas page.
- Pro/team capabilities or “contact sales” tiers must not appear.
- Do not claim HIPAA/GDPR certification or 100% anonymisation.

## Non-goals

- New payment provider integration.
- New billing logic.
- Redesigning the whole site.
- Changing the domestic Chinese pricing.
- Inventing features or entitlements.
