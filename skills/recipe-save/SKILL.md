---
name: recipe-save
description: Use when the user wants a recipe saved, or asks what to cook from the pantry.
compatibility: gagoo recipe tools
allowed-tools: recipe_save recipe_suggest recipe_list
metadata:
  source: rules/life.gak.example
---

1. If they share a recipe they like, call recipe_save.
2. If they ask what to cook, call recipe_suggest and prefer foods they said are on hand.
3. Call recipe_list when they ask which recipes are saved.
