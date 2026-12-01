---
name: search-repo
description: Use when the ask is about a file, a repo, or a path. Search tracked files before you guess, then read one file.
compatibility: gagoo search_repo and read_repo_file
allowed-tools: search_repo read_repo_file
metadata:
  source: agentskills.io
---

Search before you name a path.

1. Call search_repo with the user's words.
2. If a hit names the file, call read_repo_file with that repo id and path.
3. Answer from that text.
4. If nothing matches, say you found nothing. Do not invent a path.
