# Overseas Brand and Operations

## Brand split

| Market | Brand | Domain / product |
|---|---|---|
| Overseas | **Seclus Data** | V3 / English site |
| Domestic China | **数据隐站 / Sanitized_Data** | production domestic product |

V3 is the overseas product line and is operated separately from the domestic
`Sanitized_Data` product.

## Rules

- Customer-facing English pages use **Seclus Data**.
- Chinese domestic pages keep **数据隐站**.
- Do not use `Sanitized_Data` as the overseas visible brand.
- Historical binary filenames from the domestic product may still contain
  `Sanitized_Data`; release artifacts should use `Seclus_Data` names when the
  next overseas package is built.
- `sanitized-data` as an MCP stdio server key is kept for client compatibility;
  it is not a customer-facing brand.

## Platform status

- Windows 10/11 x64: available.
- macOS: installer is being prepared/debugged; **not yet advertised as
  supported and not offered for download**.
- Remove macOS claims from pricing, download, FAQ, support matrix, and
  marketing pages until the installer QA is complete.
