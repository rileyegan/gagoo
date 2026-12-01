---
name: import-order
description: Use when the user pastes a grocery list or a store confirmation. Import those lines. Instacart counts as essential grocery.
compatibility: gagoo import_order
allowed-tools: import_order
metadata:
  source: rules/life.gak.example
---

Instacart is essential grocery delivery, not discretionary convenience delivery.

1. Call import_order with the pasted lines.
2. Do not claim you logged into a grocery site.
