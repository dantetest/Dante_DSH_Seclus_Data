# Pricing Spec — Overseas

Source: internal product-selection report
`D:\DSH_Oversea\output\线上产品选型_数据隐站出海版与V3国际版.md` §6.2.

Treat values as **approved target display prices** for the overseas page. If
business has changed them, update `pricing.spec.json` and tell the designer;
do not silently mix old and new values.

## Currency and billing

- Currency: **USD**
- Billing: annual unless stated
- Trial: **3 days, full feature, once**
- No free tier
- Tax / settlement currency: confirmed by sales
- Domestic CNY pricing is separate and out of scope

## Tiers

| Tier | Price | Seats | CTA | Notes |
|---|---:|---:|---|---|
| Founding 100 | **$99/year** | 1 | Start trial / buy | Optional limited campaign; max 100; do not make it a permanent card |
| Personal | **$149/year** | 1 | Start 3-day trial / buy | Main entry tier |
| Pro | **$249/year** | 1 | Start trial / contact sales | Professional use; highlight as “Most popular” only if product can support the claims |
| Team | **$799/year** | 5 | Contact sales | $160/seat equivalent; extra seat **$149/year** |
| Enterprise / on-prem | **from $8,000/year** | Custom | Contact sales | Do not put a fake fixed price in the main cards |
| Buyout | **$499 one-time** | 1 | Contact sales | Includes 1 year of updates; not unconditional lifetime upgrades |
| Agency / white-label | **$1,999/year** | Custom | Contact sales | Can be one line in Enterprise strip; optional |
| Pilot | free / $99 credit | 5–10 docs / 14 days | Apply for pilot | Do not show as a main tier |

## Recommended page model

Only **three primary cards**:

```text
PERSONAL          PRO                 TEAM
$149 / year       $249 / year         $799 / year
1 device          professional        5 seats
Start trial       Start trial         Contact sales
```

Then two compact strips:

```text
Enterprise / on-prem: from $8,000/year · Talk to sales
Buyout: $499 one-time · Contact sales
```

Founding $99 is an **optional top banner**, not a fourth card.

## CTA mapping

| Tier | Primary | Secondary |
|---|---|---|
| Personal | Start 3-day trial | Buy Personal / contact sales |
| Pro | Start 3-day trial | Buy Pro / contact sales |
| Team | Contact sales | Book demo |
| Enterprise | Contact sales | Book demo |
| Buyout | Contact sales | — |

Current payment / sales readiness is not assumed. Use `/purchase` and
`mailto:contact@blctek.com`; keep existing hooks in HTML/JS.
