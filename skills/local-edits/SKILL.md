---
name: local-edits
description: Use when the ask is to create a text file, patch tracked code, check git, or run one local command.
compatibility: gagoo create_file apply_patch git_status git_diff diagnostics run_shell
allowed-tools: create_file apply_patch git_status git_diff diagnostics run_shell
metadata:
  upstream: https://code.visualstudio.com/docs/agents/reference/tools-reference
  upstream-license: PSF-2.0
---

Change tracked text in an allowlisted repo. Gitignored paths are refused. Nothing here calls a network service.

1. create_file writes a new text file. It refuses office suffixes and secret filenames. cat and diagnostics refuse that file until it is git-tracked.
2. apply_patch applies a unified diff to a tracked file, or adds a new file that is not gitignored. It refuses deletes.
3. git_status and git_diff report the worktree. They skip gitignored paths.
4. diagnostics parses tracked Python with the stdlib parser. Other suffixes have no local checker.
5. run_shell runs one of: git status, git diff, git log, git show, git blame, git rev-parse, ls, pwd, cat, head, tail, wc. No pipes, no network, no inline scripts.
6. Quote the tool output. If the tool refuses the path, say it was refused.
