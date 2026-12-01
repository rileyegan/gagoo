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

## Teams (`--team`)

A team is a roster of seats. Each seat may use skills from `skills/<name>/SKILL.md`. The file follows the public [Agent Skills](https://agentskills.io/specification) layout: `name` and `description` are the index, and the body is loaded only for the seat that takes the ask. `allowed-tools` is that seat's tool list.

```bash
python3 chat.py                  # team general
python3 chat.py --team household
python3 chat.py --serve          # team household
python3 chat.py --no-team        # one prompt, every alwaysApply .gak body
```

`general` answers from tracked files and has a documents seat for docx, pdf, pptx, and xlsx. `local-edits` can create a text file, apply a unified diff, read git status and diff, check Python syntax, and run one local command. `find-root-cause` and `verify-before-done` follow two MIT practices from [obra/superpowers](https://github.com/obra/superpowers) (systematic debugging, and checking before claiming done), rewritten for `search_repo` and `read_repo_file`. The upstream skill text is not copied. See `skills/NOTICE.md`. The same team runs the standing Chicago forecast when `rules/test-chicago-weather.gak` turns web search on.

`household` routes money to `query-spend`, the pantry and grocery lists to the pantry seat, and standing facts to `remember-fact`. Those procedures come from `rules/life.gak.example`. Calendar, mail, health, sports, and travel stay on `--no-team` until they have skills.

Seats hand off with one line: `ROUTE`, `DO`, `TRACE`, `EP`, `FACT`. The reply is returned before an episode is written under `.gagoo/episodes/`. Every third new episode, a historian pass replaces `.gagoo/facts.txt` and does not edit `skills/`. A `life.gak` body is not pasted into a team prompt. `--no-team` keeps that body, and it keeps MCP tools in the prompt. A team still receives MCP tool schemas on the chosen seat when `--mcp` is on.

The docx, pdf, pptx, and xlsx jobs are reimplemented here with python-docx (MIT), pypdf (BSD-3-Clause), python-pptx (MIT), and openpyxl (MIT). The anthropics/skills text and scripts are not included. Hosted automation skill lists are not included either: the license is unclear, and the skills call a remote server. Document and edit tools turn on with the general team. `--no-team` does not turn them on.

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
# Each open chat is a tab. ctrl+n opens another, ctrl+w closes the tab
# (the transcript stays in .chats/), ctrl+o reopens a closed chat.
# A reply still running keeps its tab. Falls back to a gagoo> prompt if not a TTY.
python3 chat.py

# Print the VERSION file (gagoo 0.4.3)
python3 chat.py --version

# Same UI, but enable web search and public URL fetch (query text leaves the machine)
python3 chat.py --web

# Desktop app: its own window, file tree on the left, terminal on the right.
# Qt draws it. The chat behind that window is the same Textual agent as
# chat.py, started headless in this process. Tk on this Mac cannot draw
# the window, and this does not open a browser. If the local model server
# is down, the window starts it in the background and leaves it running.
python3 gagoo.py

# Installable app for this Mac (ad-hoc signed; no Developer ID):
# packaging/make_dmg.sh writes dist/Gagoo.app and dist/Gagoo.dmg.
# Drag Gagoo onto Applications. Control-click the icon and choose Open the first time.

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

In the TUI, the IDE, or the REPL: `/help` lists commands, `/quit` exits, `/web on` and `/web off` toggle web search for that chat. `ctrl+c` also quits the terminal UI. In the terminal UI, `/new` (`ctrl+n`) opens another agent window, `/close` (`ctrl+w`) closes the current window and keeps that chat on disk, and `/history` (`ctrl+o`) reopens a closed one. Open windows are restored the next time you start the TUI or the desktop. A chat that is still replying stays in its window while you start another. A standing webSearch task still runs at startup, in its own tab when another chat is already open. The desktop uses that same agent, hidden, so you only see the Qt window. In the IDE, **File > Clone repository…** runs `git clone` into a folder you pick (the URL leaves this machine) and adds that checkout to `roots.json`. **File > Open existing checkout…** only needs a local `.git` folder. Neither copies the project into this repo. The tree shows **git-tracked files only**. Chats from the terminal UI and the IDE are stored in `.chats/` (gitignored). Closing a terminal tab leaves that file in place. The IDE is not Cursor Agent: it does not apply patches or edit the tree for you.

### iPhone (personal Home Screen app)

1. `python3 chat.py --serve --web --bind tailscale` on the Mac (Ollama already running).
2. Copy the bearer token it prints. It also lives in `.gagoo/serve-token` (gitignored).
3. On the iPhone (same Tailscale), open `http://<mac-tailscale-ip>:8765/`, paste the token, then Share → Add to Home Screen.
4. Optional household rules: `cp rules/life.gak.example rules/life.gak` (not committed).
5. Always-on: `contrib/launchd/README.md`. Sleeping Mac: `contrib/pi-sidecar/README.md` (Wake-on-LAN proxy — do not run the 7B model on the Pi).

`--serve` turns on memory, spend aggregates (`query_spend` via datastuff), pantry/recipes, and the other local stores (calendar, mail snippets, home checklists, health, sports wrapper, travel prefs). It does not bind `0.0.0.0`. Gmail stays a stdio MCP you attach in `mcp.json`; gagoo does not inherit Cursor's Workspace servers. Kroger/Mariano's public APIs cannot read real past orders — import grocery line items from chat or from mail confirmations via `import_order`.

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

1. `python3 chat.py` — terminal UI opens; model replies, no web/MCP. `ctrl+n` starts another chat while the first tab keeps its transcript. (`--plain` for the line prompt, `python3 gagoo.py` for the IDE.)
2. `python3 gagoo.py` — a desktop window opens (not a browser). Sky sidebar, cream terminal, peach box at the bottom. Type there and press Return. New Chat adds a thread at the bottom of the list. The Order by box sorts that list by opened, name, or updated. Right-click a row to rename it or copy its chat id. × closes that chat. Click a tracked file to edit it. The model is Ollama at `127.0.0.1:11434`.
3. Copy `roots.example.json` to `roots.json` pointing at datastuff; `python3 index-repo.py`; ask about `run-pipeline.py`.
4. A question about bank CSVs should not be answered from those files (they are not indexed).
5. `python3 chat.py --web` once, then a session without `--web`.
6. `python3 chat.py --serve --web --bind 127.0.0.1 --no-rules` — browser at http://127.0.0.1:8765/ accepts the printed token and replies.

## Version

`VERSION` is the release number (`python3 chat.py --version`). `CHANGELOG.md` is a table: timestamp, type, notes, version, and whether that change bumped `VERSION`. The current `VERSION` must appear in at least one row with real notes and `Bumped` true. On pull requests that change other files, CI fails unless `VERSION` increases and the changelog has a row for the new number.

## Privacy

- Inference and the repo index stay on this machine.
- `statements/` and other gitignored paths are not indexed.
- This repo does not vendor copies of other checkouts.
- `--web`, `--mcp`, and **File > Clone repository…**: query/tool arguments or the git URL can leave the machine.
- `--serve` is token-auth and refuses `0.0.0.0`. Do not commit `.gagoo/` or `rules/life.gak`.
- Do not commit `.index/`, `.chats/`, `roots.json`, `mcp.json`, or model weights.
- The `pii` CI job fails if tracked files look like they contain emails, phone numbers, SSNs, home-directory paths, or secrets.

## Layout

| Path | Role |
| --- | --- |
| `chat.py` | Entry point: terminal UI (default), `--gui` IDE, `--plain` REPL, or `--serve` phone API |
| `serve.py` | Token-auth HTTP API and session hub used by `--serve` |
| `web/index.html` | Mobile Home Screen UI |
| `tui.py` | Full-screen Textual UI with one tab per open chat. The desktop runs this headless. |
| `tui_bridge.py` | Starts that UI on a background thread and hands chat state to the Qt window |
| `gagoo.py` | Starts the desktop app; `python3 gagoo.py` |
| `desktop_qt.py` | That window (Qt). File tree left, terminal right, Bluey party palette |
| `desktop.py` | File tree and editor for the window. Chat comes from the hidden terminal. |
| `workspace.py` | Tracked file tree, read/write, clone, open existing checkout |
| `chats.py` | Local chat threads under `.chats/` |
| `wake_proxy.py` | Pi sidecar: Wake-on-LAN then reverse-proxy to the Mac |
| `VERSION` | Release number (single `X.Y.Z` line) |
| `CHANGELOG.md` | Table of changes (timestamp, type, notes, version, bumped) |
| `repo_checks.py` | CI: `version` and `pii` checks |
| `rules/*.gak` | Standing markdown; `alwaysApply: true` is required at session start |
| `skills/*/SKILL.md` | Skill catalog. Description is the index. The body loads for one seat. |
| `skills/NOTICE.md` | Upstream practices the catalog follows |
| `teams/*.json` | Seats and the skills each seat may use |
| `rules/life.gak.example` | Copy to gitignored `rules/life.gak` for household flags |
| `session.py` | Shared slash commands and chat turn |
| `index-repo.py` | Build `.index/` |
| `roots.example.json` | Sample allowlist |
| `mcp.example.json` | Sample MCP config (empty servers) |
| `tests/` | pytest, including a fixture mini-repo |
