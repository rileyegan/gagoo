---
name: find-root-cause
description: Use when the user reports a bug, a failing test, or a surprise, before any fix. Name one cause from tracked files.
compatibility: gagoo search_repo and read_repo_file
allowed-tools: search_repo read_repo_file
metadata:
  upstream: https://github.com/obra/superpowers/blob/main/skills/systematic-debugging/SKILL.md
  upstream-license: MIT
---

Name the cause before any fix. The practice is the one published in obra/superpowers systematic-debugging (MIT). This text is rewritten for search_repo. The upstream skill is not copied.

1. Read the error the user pasted. Keep the file path and the line.
2. search_repo for that path or the failing name. read_repo_file on the best hit.
3. State one cause: what the code does, and why that matches the error.
4. Name the smallest check that would show this cause is wrong.
5. Stop after three failed causes. Say the structure is the problem. Do not offer a fourth guess.
