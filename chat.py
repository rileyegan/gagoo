#!/usr/bin/env python3
"""Local Ollama chat. Default is a terminal UI; --plain is a REPL; --gui is a window; --serve is the phone API."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from indexer import load_index, stub_embed
from mcp_client import (
    McpBundle,
    connect_mcp_servers,
    load_mcp_config,
    mcp_tools_to_ollama,
)
from ollama_client import OllamaClient, OllamaError, ensure_ollama
from paths import (
    DEFAULT_MODEL,
    DEFAULT_SERVE_BIND,
    DEFAULT_SERVE_PORT,
    MCP_PATH,
    OLLAMA_HOST,
    SERVE_TOKEN_PATH,
    STATE_DIR,
)
from version import __version__
from domains import DomainHub, ToolFlags
from roots import RootsError, load_roots
from rules import (
    STARTUP_WEB_PROMPT,
    StandingRulesError,
    compose_system_prompt,
    load_standing_rules,
)
from catalog import SkillError
from crew import open_crew
from teams import TeamError, apply_team_flags
from serve import (
    ServeApp,
    ServeError,
    SessionHub,
    load_or_create_token,
    load_ui_html,
    resolve_bind,
    run_server,
)
from session import SYSTEM_PROMPT, ChatSession, session_tools
from tools import ToolDispatcher, tool_names
from web_search import WEB_WARNING

# Re-export for tests that import session_tools from chat.
__all__ = ["parse_args", "session_tools", "main"]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Chat with a local Ollama model. Web and MCP are off unless flagged."
    )
    parser.add_argument(
        "--version",
        action="version",
        version="gagoo {0}".format(__version__),
    )
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model tag")
    parser.add_argument("--host", default=OLLAMA_HOST, help="Ollama base URL")
    parser.add_argument(
        "--web",
        action="store_true",
        help="Enable web search (query text leaves this machine)",
    )
    parser.add_argument(
        "--mcp",
        action="store_true",
        help="Enable stdio MCP servers from mcp.json (not Cursor's in-app MCPs)",
    )
    parser.add_argument(
        "--no-repo",
        action="store_true",
        help="Disable search_repo / read_repo_file even if an index exists",
    )
    parser.add_argument(
        "--mcp-config",
        default=str(MCP_PATH),
        help="Path to mcp.json",
    )
    parser.add_argument(
        "--plain",
        action="store_true",
        help="Use the gagoo> line prompt instead of the full-screen terminal UI",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Open the desktop app (its own window: file tree and terminal)",
    )
    parser.add_argument(
        "--no-rules",
        action="store_true",
        help="Skip reading rules/*.gak files (including alwaysApply)",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="HTTP phone UI and /api/chat (token required; not a public bind)",
    )
    parser.add_argument(
        "--bind",
        default=DEFAULT_SERVE_BIND,
        help="Serve bind address: 127.0.0.1 (default) or tailscale",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=DEFAULT_SERVE_PORT,
        help="Serve TCP port (default 8765)",
    )
    parser.add_argument(
        "--token-file",
        default=str(SERVE_TOKEN_PATH),
        help="Gitignored file holding the serve bearer token",
    )
    parser.add_argument(
        "--finance",
        action="store_true",
        help="Enable query_spend (reads local datastuff statement exports)",
    )
    parser.add_argument(
        "--kitchen",
        action="store_true",
        help="Enable pantry, import_order, and recipe tools",
    )
    parser.add_argument(
        "--assistant",
        action="store_true",
        help="Enable memory plus kitchen, calendar, mail, household, health, sports, and travel stores",
    )
    parser.add_argument(
        "--no-memory",
        action="store_true",
        help="Disable remember/recall/forget",
    )
    parser.add_argument("--calendar", action="store_true", help="Enable local calendar tools")
    parser.add_argument("--email", action="store_true", help="Enable local mail-snippet tools")
    parser.add_argument("--home", action="store_true", help="Enable household checklists")
    parser.add_argument("--health", action="store_true", help="Enable habit/health notes")
    parser.add_argument("--sports", action="store_true", help="Enable gameday wrapper")
    parser.add_argument("--travel", action="store_true", help="Enable travel prefs")
    parser.add_argument(
        "--team",
        default=None,
        help="Seat team to boot: general (files, edits, documents) or household",
    )
    parser.add_argument(
        "--no-team",
        action="store_true",
        help="One prompt with every alwaysApply .gak body (no seat routing)",
    )
    return parser.parse_args(argv)


def _embed_fn_for_index(client: OllamaClient):
    try:
        index = load_index()
    except Exception:
        return client.embed
    if (index.get("embed_model") or "") == "stub":
        return stub_embed
    return client.embed


def flags_from_args(args, standing=None) -> ToolFlags:
    flags = ToolFlags(repo=not args.no_repo, web=args.web)
    if not args.no_memory:
        flags.memory = True
    if args.finance:
        flags.finance = True
    if args.kitchen:
        flags.kitchen = True
    if args.calendar:
        flags.calendar = True
    if args.email:
        flags.email = True
    if args.home:
        flags.home = True
    if args.health:
        flags.health = True
    if args.sports:
        flags.sports = True
    if args.travel:
        flags.travel = True
    if args.assistant or args.serve:
        flags.enable_assistant()
    if args.serve:
        flags.finance = True
    if standing is not None:
        standing.apply_to_flags(flags)
    if args.no_memory:
        flags.memory = False
    flags.repo = not args.no_repo
    flags.web = bool(args.web) or flags.web
    return flags


def build_dispatcher(
    client: OllamaClient,
    mcp_bundle: Optional[McpBundle],
    hub: Optional[DomainHub] = None,
) -> ToolDispatcher:
    mcp_call = mcp_bundle.call if mcp_bundle is not None else None
    return ToolDispatcher(
        embed_fn=_embed_fn_for_index(client),
        mcp_call=mcp_call,
        hub=hub if hub is not None else DomainHub(),
    )


def resolve_team_name(args) -> Optional[str]:
    """Which team boots. ``--no-team`` keeps the single prompt."""
    if args.no_team:
        return None
    if args.team:
        return args.team
    if args.serve or args.assistant:
        return "household"
    return "general"


def repl(session: ChatSession) -> int:
    print("gagoo {0} — local Ollama ({1})".format(__version__, session.client.model))
    if session.crew is not None:
        print(session.status_line())
    else:
        print("Tools: {0}".format(", ".join(tool_names(session.tools)) or "(none)"))
    print("Type /help for commands. /quit to exit.")
    while True:
        try:
            line = input("gagoo> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        result = session.handle_command(line)
        if result.kind == "empty":
            continue
        if result.kind == "exit":
            return 0
        if result.kind == "status":
            print(result.text)
            continue
        try:
            reply = session.ask(result.text)
        except OllamaError as exc:
            print(exc, file=sys.stderr)
            continue
        print(reply)
    return 0


def _use_tui(args) -> bool:
    if args.plain or args.serve:
        return False
    return sys.stdin.isatty() and sys.stdout.isatty()


def main(argv=None) -> int:
    args = parse_args(argv)
    notices: List[str] = []
    mcp_bundle: Optional[McpBundle] = None
    mcp_ollama: List = []
    if args.mcp:
        config_path = Path(args.mcp_config)
        if not config_path.is_file():
            print(
                "No {0}. Copy mcp.example.json to mcp.json first.".format(config_path),
                file=sys.stderr,
            )
            return 1
        config = load_mcp_config(config_path)
        mcp_bundle = connect_mcp_servers(config)
        mcp_ollama = mcp_tools_to_ollama(mcp_bundle.tools)
        if not mcp_ollama:
            notices.append(
                "MCP is on, but mcp.json lists no servers. "
                "Cursor's Google Workspace MCP is a different process and is not used here."
            )
    client = OllamaClient(host=args.host, model=args.model, autostart=bool(args.gui))
    dispatcher = build_dispatcher(client, mcp_bundle)
    prompt = SYSTEM_PROMPT
    web_enabled = args.web
    startup_prompt = None
    standing = None
    if not args.no_rules:
        try:
            roots = load_roots()
        except RootsError:
            roots = []
        try:
            standing = load_standing_rules(roots)
        except StandingRulesError as exc:
            print(exc, file=sys.stderr)
            return 1
        prompt = compose_system_prompt(SYSTEM_PROMPT, standing)
        if standing.web_search:
            web_enabled = True
            notices.append(
                "Web search enabled by rules/*.gak (webSearch: true). "
                "No --web flag needed."
            )
        if standing.run_at_start:
            startup_prompt = STARTUP_WEB_PROMPT
    flags = flags_from_args(args, standing)
    flags.web = web_enabled
    flags.mcp_ollama_tools = mcp_ollama
    crew = None
    team_name = resolve_team_name(args)
    if team_name:
        try:
            crew = open_crew(team_name, STATE_DIR)
        except (SkillError, TeamError) as exc:
            print(exc, file=sys.stderr)
            return 1
        apply_team_flags(crew.team, flags)
        if standing is None or not standing.run_at_start or crew.startup_assignment() is None:
            startup_prompt = None
        notices.append("team {0}: {1}".format(crew.team.id, crew.team.ask))
        prompt = SYSTEM_PROMPT
    elif standing is not None:
        notices.append(standing.summary())
    if web_enabled and WEB_WARNING not in notices:
        notices.append(WEB_WARNING)
    if args.gui:
        ensure_ollama(args.host)
    session = ChatSession(
        client=client,
        dispatcher=dispatcher,
        web_enabled=web_enabled,
        repo_enabled=not args.no_repo,
        mcp_tools=mcp_ollama,
        system_prompt=prompt,
        startup_prompt=startup_prompt,
        flags=flags.copy(),
        crew=crew,
    )

    def make_session() -> ChatSession:
        return ChatSession(
            client=client,
            dispatcher=dispatcher,
            web_enabled=web_enabled,
            repo_enabled=not args.no_repo,
            mcp_tools=mcp_ollama,
            system_prompt=prompt,
            flags=flags.copy(),
            crew=crew,
        )

    try:
        if args.serve:
            try:
                host = resolve_bind(args.bind)
                html = load_ui_html()
            except ServeError as exc:
                print(exc, file=sys.stderr)
                return 1
            token = load_or_create_token(Path(args.token_file))
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            hub = SessionHub(make_session, prompt)
            app = ServeApp(token, hub.ask, html)
            for notice in notices:
                print(notice)
            print("gagoo {0} serve http://{1}:{2}/".format(__version__, host, args.port))
            print("Bearer token (do not commit): {0}".format(token))
            print(
                "On iPhone (same Tailscale): open that URL, paste the token, "
                "then Share → Add to Home Screen."
            )
            try:
                run_server(host, args.port, app)
            except KeyboardInterrupt:
                print()
                return 0
            return 0
        if args.gui:
            from gagoo import run_gui

            return run_gui(
                session,
                args.model,
                notices=notices,
                session_factory=make_session,
            )
        if _use_tui(args):
            from tui import run_tui

            return run_tui(
                session,
                args.model,
                notices=notices,
                session_factory=make_session,
            )
        for notice in notices:
            print(notice)
        if session.startup_prompt:
            print("Running standing .gak webSearch tasks…")
            try:
                print(session.ask(session.startup_prompt))
            except OllamaError as exc:
                print(exc, file=sys.stderr)
        return repl(session)
    finally:
        if mcp_bundle is not None:
            mcp_bundle.close()


if __name__ == "__main__":
    raise SystemExit(main())
