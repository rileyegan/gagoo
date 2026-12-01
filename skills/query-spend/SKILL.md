---
name: query-spend
description: Use when the user asks what they spent, what something cost, or about a budget. Call query_spend and do not invent amounts.
compatibility: gagoo query_spend
allowed-tools: query_spend
metadata:
  source: rules/life.gak.example
---

Lately means the last 30 days unless a FACT names other dates.

1. Call query_spend for the window they asked about.
2. Answer with the totals the tool returned.
3. Do not invent an amount. Do not claim you read a statement file.
