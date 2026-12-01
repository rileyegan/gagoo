---
name: pantry-out
description: Use when the user is out of a food, or asks what is in the pantry. Mark it out or list the pantry.
compatibility: gagoo pantry tools
allowed-tools: pantry_out pantry_list pantry_update
metadata:
  source: rules/life.gak.example
---

1. If they are out of an item, call pantry_out with that name.
2. If they ask what is on hand, call pantry_list.
3. Do not claim you checked a store account.
