# Changelog

Each row is one change, newest first. **Type** is `added`, `changed`, `fixed`, `removed`, `security`, `docs`, or `chore`. **Bumped** is `true` when that change raised `VERSION`.

| Timestamp | Type | Notes | Version | Bumped |
| --- | --- | --- | --- | --- |
| 2026-11-27T00:22:00-06:00 | fixed | The desktop window starts the local model server when nothing is listening, and the chat no longer tells you to run a terminal command. | 0.4.3 | true |
| 2026-11-26T23:42:00-06:00 | added | Local docx, pdf, pptx, and xlsx tools on a documents seat, plus create file, unified diff, git status and diff, Python syntax checks, and one local command. Gitignored paths stay refused. | 0.4.2 | true |
| 2026-11-26T23:40:00-06:00 | added | Packaged Mac app writes chats to Application Support and ships as dist/Gagoo.dmg. This Mac ad-hoc signs it. A Developer ID certificate is what notarizes it for other Macs. | 0.4.1 | true |
| 2026-11-26T23:25:00-06:00 | added | Skill catalog, general and household teams, and a speech-act handoff. The reply returns before the episode is written. Every third episode updates standing facts. | 0.4.0 | true |
| 2026-11-26T22:45:00-06:00 | changed | The desktop window runs the same terminal agent as `chat.py`, hidden inside the process, so replies, startup tasks, and open chats stay in step. | 0.3.12 | true |
| 2026-11-14T02:28:00-06:00 | fixed | “Type here” sits on the prompt box instead of a sky bar above the whole row. | 0.3.11 | true |
| 2026-11-14T02:25:00-06:00 | changed | Desktop type is Avenir Next at one size scale. The file editor keeps a monospace face. | 0.3.10 | true |
| 2026-11-14T02:22:00-06:00 | fixed | Right-click on a desktop chat opens Rename, Copy chat id, and Chat info. The click was rebuilding the row before the menu could open. | 0.3.9 | true |
| 2026-11-14T02:20:00-06:00 | added | Desktop chats can be ordered by opened, name, or updated. Right-click a chat to rename it or read its id. The highlight follows the chat that is open. | 0.3.8 | true |
| 2026-11-14T02:12:00-06:00 | added | Desktop chat list stays in the order chats were opened. Each row has a close control. Closing an empty chat removes it. A chat that already has a message stays on disk. | 0.3.7 | true |
| 2026-11-14T02:05:00-06:00 | fixed | A sent line shows immediately. New Chat opens another thread while a reply is still running and leaves the previous chat in the list. | 0.3.6 | true |
| 2026-11-14T01:55:00-06:00 | changed | Desktop app is its own Qt window, painted with the Bluey party palette. macOS Tk cannot draw that window, and it does not open in a browser. | 0.3.5 | true |
| 2026-11-14T01:50:00-06:00 | changed | Desktop window uses the Bluey party palette (navy text on cream, sky, and peach) so the prompt and file tree stay visible on macOS Tk. | 0.3.4 | true |
| 2026-11-14T01:45:00-06:00 | changed | Desktop window is a Cursor-style split: New Chat and the file tree on the left, the agent terminal on the right. macOS dark mode no longer paints that text the same color as the background. | 0.3.3 | true |
| 2026-11-03T18:30:00-06:00 | added | Terminal UI agent windows: open a new chat while another reply is still running, close a window without deleting its transcript, and restore the open windows next launch. | 0.3.2 | true |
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
