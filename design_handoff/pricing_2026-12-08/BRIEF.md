# Brief

## Goal

Redesign the overseas pricing page so it:

1. Shows the **new overseas USD prices**;
2. Is **simpler and shorter**, not a wall of feature text;
3. Keeps the existing brand and trust signals;
4. Does not overpromise capabilities that are not shipped;
5. Preserves the existing purchase/licence/trial links.

## Audience

- Small law firms / legal ops
- Translation and localisation companies handling Chinese documents
- Finance / compliance teams
- Small teams that need offline document redaction before using AI

They are evaluating trust and clarity, not reading a full feature manual.

## Page scope

Primary:

```text
app/web/en/pricing.html
app/web/assets/functional/pricing.css
```

Secondary copy cleanup (old overseas prices only):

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
- public homepage layout beyond the small pricing section.

## Business rules

- USD only on the English overseas page.
- No free tier; 3-day full trial.
- Personal $149/year; Pro $249/year; Team $799/year for 5 seats.
- Enterprise from $8,000/year; buyout $499 one-time.
- Founding $99/year is optional and limited; use a banner, not a main card.
- Pro/Team/Enterprise can be “contact sales” until commerce is ready.
- Do not claim HIPAA/GDPR certification or 100% anonymisation.
- Keep the “files stay on your machine” proof.

## Non-goals

- New payment provider integration.
- New billing logic.
- Redesigning the whole site.
- Changing the domestic Chinese pricing.
- Inventing product features for Pro/Team.
