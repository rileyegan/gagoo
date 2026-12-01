---
name: verify-before-done
description: Use when the user asks if a fix is done or a check passed. Read the file or the result before you agree.
compatibility: gagoo search_repo and read_repo_file
allowed-tools: search_repo read_repo_file
metadata:
  upstream: https://github.com/obra/superpowers/blob/main/skills/verification-before-completion/SKILL.md
  upstream-license: MIT
---

Do not say a thing is fixed unless this turn showed it. The practice is the one published in obra/superpowers verification-before-completion (MIT). This text is rewritten for read_repo_file. The upstream skill is not copied.

1. Name the check: a file path, or a result the user already pasted.
2. read_repo_file on that path when it is in an allowlisted repo.
3. Quote the line that shows the outcome.
4. If you could not read it, say it is not verified.
