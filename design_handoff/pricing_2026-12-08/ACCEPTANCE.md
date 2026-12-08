# Acceptance Checklist

## Pricing correctness

- [ ] English overseas page shows **$149/year**
- [ ] English overseas page shows **$499 one-time**
- [ ] Exactly two paid offers; no third card
- [ ] No Pro / Team / Enterprise / Agency / Founding / Pilot copy
- [ ] No old overseas values remain: `$99 first year`, `$129 renewal`, `$399 buyout`
- [ ] USD is explicit; no CNY on English overseas page
- [ ] Domestic CNY page unchanged unless approved separately

## Content

- [ ] Two cards only
- [ ] No comparison table
- [ ] No 3-step process section
- [ ] FAQ reduced to 3 items
- [ ] English extracted text < 1,200 chars
- [ ] Annual is the primary offer; Buyout is secondary
- [ ] 3-day trial and local-only proof remain visible
- [ ] Fine print says tax/final settlement confirmed by sales
- [ ] No unverified “batch”, “SSO”, “audit”, “HIPAA”, “GDPR certification” claims

## Navigation and commerce

- [ ] Annual CTA reaches a valid trial/purchase/licence route
- [ ] Buyout CTA reaches a valid purchase/licence/contact route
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
  -Pattern '\$99|\$129|\$399|first year|renewal|buyout|Pro|Team|Enterprise'
```

Allowed overseas prices are only `$149` and `$499`.
