#!/usr/bin/env python3
"""Local Ollama chat. Default is a terminal UI; --plain is a gagoo> REPL."""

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
from ollama_client import OllamaClient, OllamaError
from paths import DEFAULT_MODEL, MCP_PATH, OLLAMA_HOST
from session import ChatSession, session_tools
from tools import ToolDispatcher, tool_names
from web_search import WEB_WARNING

# Re-export for tests that import session_tools from chat.
__all__ = ["parse_args", "session_tools", "main"]


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Chat with a local Ollama model. Web and MCP are off unless flagged."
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
    return parser.parse_args(argv)


def _embed_fn_for_index(client: OllamaClient):
    try:
        index = load_index()
    except Exception:
        return client.embed
    if (index.get("embed_model") or "") == "stub":
        return stub_embed
    return client.embed


def build_dispatcher(client: OllamaClient, mcp_bundle: Optional[McpBundle]) -> ToolDispatcher:
    mcp_call = mcp_bundle.call if mcp_bundle is not None else None
    return ToolDispatcher(embed_fn=_embed_fn_for_index(client), mcp_call=mcp_call)


def repl(session: ChatSession) -> int:
    print("gagoo — local Ollama ({0})".format(session.client.model))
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
    if args.plain:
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
    if args.web:
        notices.append(WEB_WARNING)
    client = OllamaClient(host=args.host, model=args.model)
    dispatcher = build_dispatcher(client, mcp_bundle)
    session = ChatSession(
        client=client,
        dispatcher=dispatcher,
        web_enabled=args.web,
        repo_enabled=not args.no_repo,
        mcp_tools=mcp_ollama,
    )
    try:
        if _use_tui(args):
            from tui import run_tui

            return run_tui(session, args.model, notices=notices)
        for notice in notices:
            print(notice)
        return repl(session)
    finally:
        if mcp_bundle is not None:
            mcp_bundle.close()


if __name__ == "__main__":
    raise SystemExit(main())
