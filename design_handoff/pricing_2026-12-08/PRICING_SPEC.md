# Pricing Spec — Final

Business decision: **only two paid offers**.

## Currency and billing

- Currency: **USD**
- Trial: **3 days, full feature, once**
- No free tier
- Annual: $149/year
- Buyout: $499 one-time
- Tax / final settlement confirmed by sales
- Domestic CNY pricing is separate and out of scope

## Offers

| Offer | Price | Billing | CTA | Notes |
|---|---:|---|---|---|
| Personal Annual | **$149** | per year | Start 3-day trial / Buy annual | Primary offer |
| Personal Buyout | **$499** | one-time | Buy lifetime / contact sales | Secondary offer |

Both offers include the same product capability:

- 1 device
- All redaction features
- Local-only processing
- Offline licence
- MCP access
- 3-day full trial
- Update entitlement follows the existing licence policy; do not invent a new policy on the page

## Remove from the page

Do not show any of these as a paid tier or a “contact sales” row:

- Pro
- Team
- Enterprise / on-prem
- Agency / white-label
- Founding 100
- Pilot
- 5-seat / extra-seat pricing

## CTA mapping

Brand and layout can change; hooks should not be invented.

| Offer | Primary CTA | Secondary CTA |
|---|---|---|
| Annual | Start 3-day trial | Buy annual |
| Buyout | Buy lifetime | Contact sales |

Use existing `/download`, `/purchase`, `/license`, and
`mailto:contact@blctek.com` routes only after confirming each target in the
implemented app. Do not create a new checkout SKU.

## Page rule

Two cards, one decision:

```text
ANNUAL                       BUYOUT
$149 / year                  $499 once
Full features                Full features
1 device                     1 device
Start 3-day trial            Buy lifetime
```

No comparison table. No “which plan is right for me?”. No “more plans” link.
