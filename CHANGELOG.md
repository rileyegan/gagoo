# Changelog

Each row is one change, newest first. **Type** is `added`, `changed`, `fixed`, `removed`, `security`, `docs`, or `chore`. **Bumped** is `true` when that change raised `VERSION`.

| Timestamp | Type | Notes | Version | Bumped |
| --- | --- | --- | --- | --- |
| 2026-12-14T13:06:13-08:00 | security | CI actions are pinned to commit hashes, and the workflow token is read-only. The Pi wake proxy refuses an upstream address that is not http or https. Scanner notes mark the SQL and restart lines that were checked and found safe. | 0.4.4 | true |
| 2026-12-09T11:36:07-08:00 | changed | Ledger jobs run with gagoo's Python. Only the Monday refresh screenshots issuer pages; the inbox job does not. Card facts stay manual, and phone notices use counts and card names. | 0.4.3 | true |
| 2026-12-01T16:20:00-06:00 | added | Read-only ledger tools and scheduled datastuff refreshes. Monday and the statement drop folder both rebuild the database and screenshot issuer benefit pages. Notices use counts and card names. | 0.4.2 | true |
| 2026-11-18T16:50:00-06:00 | added | In-app Automations feature: catalog, enable/disable, run via Automations menu, `/api/automations`, and `run-automation.py`. Weekly money report is the first registered automation. | 0.4.1 | true |
| 2026-11-18T16:45:00-06:00 | added | Household money automations in gagoo (not Cursor): attach/list bank and card metadata APIs for Riley and Celia, weekly Mon–Sun spend report CLI/API/Money menu, and a Monday launchd example. Never stores full card numbers. | 0.4.0 | true |
| 2026-10-06T13:03:00+01:00 | fixed | Clone URL test splits the SSH user so the PII scanner does not treat it as an email. | 0.3.1 | false |
| 2026-09-16T21:57:00-05:00 | added | Desktop IDE: git-tracked file tree, editor with save, clone or open a checkout from File, and a list of local chats with separate Question and Answer cards. No Agent mode. | 0.3.1 | true |
| 2026-09-15T12:44:00-05:00 | added | Phone client (`chat.py --serve`): token-auth HTTP API, Home Screen web UI, persisted sessions, long-term memory, opt-in `query_spend`, kitchen and other life-domain stores, and a Pi Wake-on-LAN sidecar. | 0.3.0 | true |
| 2026-08-15T21:20:00-05:00 | fixed | GUI re-exec test accepts Python 3.11 `os.path.realpath(..., strict=)` so CI pytest passes. | 0.2.4 | true |
| 2026-08-15T21:05:00-05:00 | fixed | PII test fixture splits the sample phone so the scanner does not flag the test file. | 0.2.3 | false |
| 2026-08-15T21:00:00-05:00 | fixed | Desktop window now uses the same header, transcript, and prompt layout as the terminal UI. The question box was previously packed away to zero height. | 0.2.3 | true |
| 2026-08-15T20:45:00-05:00 | fixed | `python3 gagoo.py` re-runs itself with `.venv` or `/usr/bin/python3` when Homebrew Python has no tkinter. | 0.2.2 | true |
| 2026-08-15T20:40:00-05:00 | changed | Desktop window is `gagoo.py` (`python3 gagoo.py`). `chat.py --gui` still opens the same window. | 0.2.1 | true |
| 2026-08-15T20:35:00-05:00 | added | Desktop window (`chat.py --gui` or `gui.py`): black chrome, a question box, and the transcript on dark grey with white text. Uses stdlib tkinter. | 0.2.0 | true |
| 2026-08-15T20:17:00-05:00 | changed | Changelog is a table (timestamp, type, notes, version, bumped) instead of Keep a Changelog headings. | 0.1.0 | false |
| 2026-08-15 | added | A `VERSION` file, this changelog, `chat.py --version`, and CI jobs that fail when the version is unclear or stale, or when tracked files look like they contain PII. | 0.1.0 | true |
| 2026-08-15 | added | Opt-in web search and stdio MCP servers. | 0.1.0 | false |
| 2026-08-15 | added | Standing `rules/*.gak` files, including `alwaysApply` at session start. | 0.1.0 | false |
| 2026-08-15 | added | Search and read git-tracked files in allowlisted checkouts (`roots.json`). | 0.1.0 | false |
| 2026-08-15 | added | Local Ollama chat with a full-screen terminal UI and a `--plain` REPL. | 0.1.0 | false |
