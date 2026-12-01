# gagoo

A small Python agent that runs an open-weight language model on your own machine via Ollama. Prompts stay local unless you turn on a network tool. You can point it at other git checkouts on the same computer (for example `datastuff`) and it will search and read **tracked** files there without copying those trees into this repository. Web search and MCP servers are opt-in. Bank statements, secrets, and other gitignored paths in those checkouts are not indexed.

This is not an air-gapped box. The model runs on this Mac; you choose when anything leaves.

## What is indexed

`roots.json` lists git checkouts on this machine. Indexing runs `git ls-files` **inside each root**, so that repo’s `.gitignore` still applies.

- **In:** markdown, Python, `rules/*.gak`, Cursor `.mdc` (search only), toml/yaml, `requirements.txt`
- **Out:** gitignored paths (including `statements/`), binaries, large dumps such as CSV, and `.gak` files **outside** `rules/`

The embedding index lives in `.index/` (gitignored). It is not a second copy of those projects.

## Standing `.gak` files (`rules/` only)

Cursor `.mdc` rules are **not** used. Gagoo only reads **`.gak` files that live in a `rules/` directory** at the root of this repo or of an allowlisted checkout. A `.gak` file anywhere else is ignored.

Each file is markdown. Optional YAML frontmatter at the top:

```markdown
---
alwaysApply: true
webSearch: true
---

Your markdown goes here.
```

- **`alwaysApply: true`** — the session **must** read this file before chat starts and injects it into the system prompt. If it cannot be read, chat will not start.
- **`alwaysApply: false`** or omitted — not injected; it can still be indexed for search.
- **`webSearch: true`** — turns on the `web_search` and `fetch_url` tools for this session (no `--web` flag) and runs those instructions at startup. Query text and fetched URLs leave the machine. Search snippets often omit numbers; `fetch_url` loads a public page or JSON API (localhost is refused).

This repo ships `rules/instructions.gak` with `alwaysApply: true`, and `rules/test-chicago-weather.gak` with `alwaysApply` plus `webSearch`. Add more files as `rules/whatever.gak`. In datastuff, use `datastuff/rules/*.gak`.

Restart the TUI after edits. `--no-rules` skips all of this.

Cursor’s Google Workspace / browser MCP servers live inside Cursor. This agent does not inherit them. Attach your own stdio MCP servers in `mcp.json` if you want MCP tools here.

## Install

Python 3.9+ (system Python 3.9 on this Mac is enough). Ollama is a separate install.

```bash
# =============================================================================
# COMMAND GLOSSARY — tools used in this script
# -----
# brew  Homebrew package manager. Here: installs the Ollama CLI/app.
# ollama  Local LLM runtime. Here: starts the server and pulls model weights.
# python3  Python interpreter. Here: creates a venv and runs pip.
# venv  Stdlib virtualenv module. Here: isolates gagoo packages in `.venv`.
# pip  Python package installer. Here: reads requirements-dev.txt.
# =============================================================================

# --- 1. Ollama (once per machine) ---
# Review the Homebrew formula if you like, then install.
brew install ollama
# Starts a local HTTP server at 127.0.0.1:11434. Does not send your chats out.
ollama serve

# Fast start (~8B, good tool calling). Quality bump on 32 GB unified memory: qwen2.5:14b
ollama pull qwen2.5:7b
# Local embeddings for repo search
ollama pull nomic-embed-text

# --- 2. Python deps (`.venv` is gitignored) ---
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements-dev.txt
```

Optional later: `ollama pull qwen2.5:14b` and `python3 chat.py --model qwen2.5:14b`.

## Configure other repos

```bash
# cp copies the example allowlist. Edit paths to git checkouts on this Mac.
cp roots.example.json roots.json
```

`roots.json` is gitignored. The example uses `/path/to/datastuff`; point yours at a git checkout on this machine.

## Index and chat

```bash
# =============================================================================
# COMMAND GLOSSARY
# -----
# python3  Runs gagoo scripts from this repo root.
# =============================================================================

# Build/refresh .index/ from tracked files in roots.json (needs nomic-embed-text)
python3 index-repo.py

# Full-screen terminal UI (transcript + boxed prompt, like Claude Code).
# Falls back to a gagoo> line prompt if stdin is not a TTY.
python3 chat.py

# Print the VERSION file (gagoo 0.4.0)
python3 chat.py --version

# Same UI, but enable web search and public URL fetch (query text leaves the machine)
python3 chat.py --web

# Desktop IDE: file tree, editor, clone/open a checkout, local chat list
# File > Clone repository… contacts the git remote. Open existing checkout does not.
python3 gagoo.py

# Line-oriented prompt instead of the full-screen UI
python3 chat.py --plain

# Phone / Home Screen client (token printed at start; bind stays off the public internet)
python3 chat.py --serve --web --bind 127.0.0.1
# Same as: python3 serve.py --web --bind 127.0.0.1
# On the tailnet, use --bind tailscale instead of 127.0.0.1
cp rules/life.gak.example rules/life.gak

# Stdio MCP servers from mcp.json (not Cursor in-app MCPs)
cp mcp.example.json mcp.json
python3 chat.py --mcp
```

In the TUI, the IDE, or the REPL: `/help` lists commands, `/quit` exits, `/web on` and `/web off` toggle web search for that chat. `ctrl+c` also quits the terminal UI. In the IDE, **File > Clone repository…** runs `git clone` into a folder you pick (the URL leaves this machine) and adds that checkout to `roots.json`. **File > Open existing checkout…** only needs a local `.git` folder. Neither copies the project into this repo. The tree shows **git-tracked files only**. Chats are stored in `.chats/` (gitignored). The IDE is not Cursor Agent: it does not apply patches or edit the tree for you.

### iPhone (personal Home Screen app)

1. `python3 chat.py --serve --web --bind tailscale` on the Mac (Ollama already running).
2. Copy the bearer token it prints. It also lives in `.gagoo/serve-token` (gitignored).
3. On the iPhone (same Tailscale), open `http://<mac-tailscale-ip>:8765/`, paste the token, then Share → Add to Home Screen.
4. Optional household rules: `cp rules/life.gak.example rules/life.gak` (not committed).
5. Always-on: `contrib/launchd/README.md`. Sleeping Mac: `contrib/pi-sidecar/README.md` (Wake-on-LAN proxy — do not run the 7B model on the Pi).

`--serve` turns on memory, spend aggregates (`query_spend` via datastuff), pantry/recipes, and the other local stores (calendar, mail snippets, home checklists, health, sports wrapper, travel prefs). It does not bind `0.0.0.0`. Gmail stays a stdio MCP you attach in `mcp.json`; gagoo does not inherit Cursor's Workspace servers. Kroger/Mariano's public APIs cannot read real past orders — import grocery line items from chat or from mail confirmations via `import_order`.

## Automations (in gagoo, not Cursor)

Gagoo has an in-app **Automations** feature: list, enable/disable, and run registered jobs from the desktop menu, HTTP API, agent tools, or CLI. The first built-in job is **`weekly-money-report`** (last completed Mon–Sun spend summary for household money talks).

| Surface | What |
| --- | --- |
| Desktop **Automations** menu | List / run / enable the weekly money report |
| Desktop **Money** menu | Attach Riley/Celia bank-card metadata (no full card numbers) |
| HTTP (`chat.py --serve`) | `/api/automations`, `/api/accounts`, `/api/money/weekly-report…` |
| CLI | `python3 run-automation.py list` · `run weekly-money-report` · `due` |
| Schedule | `contrib/launchd/com.gagoo.weekly-money.plist.example` (Mondays) |

Details: `automations.md`. Totals come from datastuff loaders; raw CSVs stay out of the index.

## Ledger

Gagoo answers card and spending questions from datastuff's `statements-amended/ledger.sqlite`. The scripts that rebuild that database stay in datastuff. Gagoo runs them with **its own Python** (the interpreter that launches `chat.py`, usually `.venv/bin/python3`). A gitignored `.gagoo/settings.json` key `ledgerPython` overrides that path. Each refresh checks `import pypdf, textual` first.

`ledger-weekly` (Monday 7:30 a.m.) passes `--capture-benefits` and is the only job that opens issuer websites. `ledger-inbox` files statements and rebuilds the database when a file lands in `statements/inbox`. It never passes `--capture-benefits`. Gagoo does not edit `card-benefits.json` and does not pass `--mark-checked`.

If datastuff's checkout does not have the ledger scripts on disk, gagoo reads them from git branch `riley-november-26-2026` into `.gagoo/ledger-scripts/` without switching that checkout.

Copy `rules/ledger.gak.example` to `rules/ledger.gak` (gitignored). One scheduler: unload datastuff's `make ledger-schedule` job before loading gagoo's weekly plist. Steps are in `contrib/launchd/README.md`.

```bash
# =============================================================================
# COMMAND GLOSSARY
# -----
# python3  Interpreter. Here: gagoo's Python runs one ledger job or the intake app.
# cp       Copies a file. Here: installs the standing ledger rule.
# =============================================================================

# Standing ledger rule. The copy is gitignored.
cp rules/ledger.gak.example rules/ledger.gak

# File the inbox and rebuild the database. No issuer pages.
python3 chat.py --run-automation ledger-inbox

# Weekly job, including benefit-page screenshots.
python3 chat.py --run-automation ledger-weekly

# Open datastuff's statement intake app.
python3 chat.py --launch-intake
```

Chat can call `best_card`, `missed_value`, `card_values`, `ledger_status`, and `query_spend` without asking. `refresh_ledger` runs only after you say yes in that turn. Stale cards are added to the checklist `card review`, with the card's benefits URL. Overdue accounts are added to the checklist `statements` as `download <issuer> <product> statement`. Neither list gets a duplicate open item.

## Tests

Default tests do **not** need Ollama or the network.

```bash
# =============================================================================
# COMMAND GLOSSARY
# -----
# python3  Interpreter. Here: runs pytest.
# pytest  Test runner. -m ollama selects live tests only.
# =============================================================================

python3 -m pytest -m "not ollama"
# Live round-trip (skips if ollama or the model is missing)
python3 -m pytest -m ollama

# Same checks GitHub Actions runs as separate jobs
python3 repo_checks.py version
python3 repo_checks.py pii
```

### Manual smoke (after Ollama is installed)

1. `python3 chat.py` — terminal UI opens; model replies, no web/MCP. (`--plain` for the line prompt, `python3 gagoo.py` for the IDE.)
2. `python3 gagoo.py` — File > Open existing checkout (or Clone) adds a repo; click a tracked file; `cmd-s` saves; `[+]` starts another chat. Question and Answer stay in separate cards.
3. Copy `roots.example.json` to `roots.json` pointing at datastuff; `python3 index-repo.py`; ask about `run-pipeline.py`.
4. A question about bank CSVs should not be answered from those files (they are not indexed).
5. `python3 chat.py --web` once, then a session without `--web`.
6. `python3 chat.py --serve --web --bind 127.0.0.1 --no-rules` — browser at http://127.0.0.1:8765/ accepts the printed token and replies.

## Version

`VERSION` is the release number (`python3 chat.py --version`). `CHANGELOG.md` is a table: timestamp, type, notes, version, and whether that change bumped `VERSION`. The current `VERSION` must appear in at least one row with real notes and `Bumped` true. On pull requests that change other files, CI fails unless `VERSION` increases and the changelog has a row for the new number.

## Privacy

- Inference and the repo index stay on this machine.
- `statements/`, `statements-amended/`, and other gitignored paths are not indexed. That includes `.gagoo/`, `roots.json`, and `rules/ledger.gak`.
- This repo does not vendor copies of other checkouts. Benefit-page text from `refresh-report.md` and `statements-amended/benefit-captures/` is never put in a prompt, a tool result, memory, or a notification.
- `--web`, `--mcp`, and **File > Clone repository…**: query/tool arguments or the git URL can leave the machine.
- `ledger-weekly` (`--capture-benefits`) is the only ledger job that uses the network. It opens issuer benefit pages. `ledger-inbox` stays offline.
- `--serve` is token-auth and refuses `0.0.0.0`. Do not commit `.gagoo/`, `rules/life.gak`, or `rules/ledger.gak`.
- Do not commit `.index/`, `.chats/`, `roots.json`, `mcp.json`, or model weights.
- The `pii` CI job fails if tracked files look like they contain emails, phone numbers, SSNs, home-directory paths, or secrets.

## Layout

| Path | Role |
| --- | --- |
| `chat.py` | Entry point: terminal UI (default), `--gui` IDE, `--plain` REPL, or `--serve` phone API |
| `serve.py` | Token-auth HTTP API and session hub used by `--serve` |
| `automations.py` / `run-automation.py` | In-app Automations feature (catalog, run, enable) |
| `automations_api.py` | Token-auth `/api/automations` routes |
| `accounts.py` | Linked bank/card metadata (`.gagoo/accounts.json`) |
| `money_report.py` / `weekly-money-report.py` | Weekly money report + CLI wrapper for that automation |
| `finance_api.py` | Token-auth money HTTP routes |
| `automations.md` | How the Automations feature works |
| `web/index.html` | Mobile Home Screen UI |
| `tui.py` | Full-screen Textual UI |
| `gagoo.py` | Desktop IDE (stdlib tkinter); `python3 gagoo.py` |
| `workspace.py` | Tracked file tree, read/write, clone, open existing checkout |
| `chats.py` | Local chat threads under `.chats/` |
| `wake_proxy.py` | Pi sidecar: Wake-on-LAN then reverse-proxy to the Mac |
| `VERSION` | Release number (single `X.Y.Z` line) |
| `CHANGELOG.md` | Table of changes (timestamp, type, notes, version, bumped) |
| `repo_checks.py` | CI: `version` and `pii` checks |
| `rules/*.gak` | Standing markdown; `alwaysApply: true` is required at session start |
| `rules/life.gak.example` | Copy to gitignored `rules/life.gak` for household flags |
| `rules/ledger.gak.example` | Copy to gitignored `rules/ledger.gak` for card and ledger rules |
| `ledger.py` | Read-only ledger tools (totals, counts, card names) |
| `ledger_jobs.py` | Weekly refresh, inbox filing, checklists, phone and macOS notices |
| `contrib/launchd/com.gagoo.ledger-weekly.plist.example` | Monday 7:30 a.m. refresh with benefit screenshots |
| `contrib/launchd/com.gagoo.ledger-inbox.plist.example` | WatchPaths inbox refresh, no screenshots |
| `session.py` | Shared slash commands and chat turn |
| `index-repo.py` | Build `.index/` |
| `roots.example.json` | Sample allowlist |
| `mcp.example.json` | Sample MCP config (empty servers) |
| `tests/` | pytest, including a fixture mini-repo |
