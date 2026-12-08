# Acceptance Checklist

## Pricing correctness

- [ ] English overseas page shows **Personal $149/year**
- [ ] English overseas page shows **Pro $249/year**
- [ ] English overseas page shows **Team $799/year for 5 seats**
- [ ] Enterprise shows **from $8,000/year**, not a fake fixed number in a card
- [ ] Buyout shows **$499 one-time**
- [ ] Founding $99 is clearly limited and optional
- [ ] No old overseas values remain: `$99 first year`, `$129 renewal`, `$399 buyout`
- [ ] USD is explicit; no CNY on English overseas page
- [ ] Domestic CNY page is unchanged unless approved separately

## Content

- [ ] Three primary cards only
- [ ] No fourth primary enterprise card
- [ ] No separate long buyout section
- [ ] No 3-step process section
- [ ] FAQ reduced to 3 items
- [ ] English extracted text < 2,000 chars
- [ ] No unverified “batch”, “SSO”, “audit”, “HIPAA”, “GDPR certification” claims
- [ ] 3-day trial and local-only proof remain visible
- [ ] Fine print says tax/final settlement confirmed by sales

## Navigation and commerce

- [ ] Personal CTA reaches a valid trial/purchase/licence route
- [ ] Pro/Team/Enterprise CTAs use contact-sales path, not a broken new SKU
- [ ] Existing `data-sku` and `/purchase` hooks preserved where used
- [ ] `/download`, `/license`, `/purchase` links are valid
- [ ] No dead `mailto` or placeholder links
- [ ] No “Buy” button that implies a checkout that does not exist

## Responsive

- [ ] 1440px desktop
- [ ] 1024px laptop
- [ ] 390px mobile
- [ ] Cards do not overflow
- [ ] Price and CTA remain above the fold on mobile
- [ ] Nav and footer do not overlap content
- [ ] Text contrast meets the existing site standard

## SEO / metadata

- [ ] `<title>` updated to new overseas price positioning
- [ ] Meta description no longer mentions $99 first year / $129 / $399
- [ ] OG/Twitter description updated
- [ ] JSON-LD Offer price updated if present
- [ ] Canonical/`hreflang` remain correct
- [ ] No old price in page source, not just hidden by CSS

## Handoff

- [ ] Desktop screenshot
- [ ] Mobile screenshot
- [ ] Changed files list
- [ ] Open questions / business decisions called out
- [ ] No unrelated page redesign mixed into the same change

## Suggested verification commands

```powershell
# local workbench is running on 8771
# open:
#   http://127.0.0.1:8771/en/pricing
#   http://127.0.0.1:8771/pricing
```

Search for stale overseas prices before finishing:

```powershell
Select-String -Path app\web\en\*.html,app\web\en\*.js `
  -Pattern '\$99|\$129|\$399|first year|renewal|buyout'
```

The only allowed `$99` should be the limited Founding banner.
