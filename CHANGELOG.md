# Changelog

Each row is one change, newest first. **Type** is `added`, `changed`, `fixed`, `removed`, `security`, `docs`, or `chore`. **Bumped** is `true` when that change raised `VERSION`.

| Timestamp | Type | Notes | Version | Bumped |
| --- | --- | --- | --- | --- |
| 2026-08-15T20:17:00-05:00 | changed | Changelog is a table (timestamp, type, notes, version, bumped) instead of Keep a Changelog headings. | 0.1.0 | false |
| 2026-08-15 | added | A `VERSION` file, this changelog, `chat.py --version`, and CI jobs that fail when the version is unclear or stale, or when tracked files look like they contain PII. | 0.1.0 | true |
| 2026-08-15 | added | Opt-in web search and stdio MCP servers. | 0.1.0 | false |
| 2026-08-15 | added | Standing `rules/*.gak` files, including `alwaysApply` at session start. | 0.1.0 | false |
| 2026-08-15 | added | Search and read git-tracked files in allowlisted checkouts (`roots.json`). | 0.1.0 | false |
| 2026-08-15 | added | Local Ollama chat with a full-screen terminal UI and a `--plain` REPL. | 0.1.0 | false |
