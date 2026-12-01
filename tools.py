"""Ollama tool schemas and local dispatch."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from documents import DOCUMENT_NAMES, DOCUMENT_TOOLS, run_document_tool
from domains import DomainHub, ToolFlags, domain_tool_schemas
from edits import EDIT_NAMES, EDIT_TOOLS, run_edit_tool
from indexer import (
    IndexError_,
    format_search_hits,
    load_index,
    read_repo_file,
    search_index,
)
from roots import RootsError, load_roots
from web_search import fetch_url, web_search

SEARCH_REPO_TOOL = {
    "type": "function",
    "function": {
        "name": "search_repo",
        "description": (
            "Search allowlisted local git repos (tracked files only). "
            "Use this before guessing about files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "What to search for"},
            },
            "required": ["query"],
        },
    },
}

READ_REPO_FILE_TOOL = {
    "type": "function",
    "function": {
        "name": "read_repo_file",
        "description": (
            "Read one git-tracked file from an allowlisted repo. "
            "Rejected if the path is gitignored, untracked, or escapes the root."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "repo": {"type": "string", "description": "Root id from roots.json"},
                "path": {
                    "type": "string",
                    "description": "Path relative to that repo root",
                },
            },
            "required": ["repo", "path"],
        },
    },
}

WEB_SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "web_search",
        "description": (
            "Search the public web. Query text leaves this machine. "
            "Do not send private file contents. "
            "Snippets often omit numbers; use fetch_url on a result URL."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
            },
            "required": ["query"],
        },
    },
}

FETCH_URL_TOOL = {
    "type": "function",
    "function": {
        "name": "fetch_url",
        "description": (
            "Download one public http(s) page or JSON API. "
            "Use after web_search when snippets lack highs, lows, sunset, "
            "or other numbers. Localhost and private IPs are refused. "
            "The URL leaves this machine."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Full http or https URL",
                },
            },
            "required": ["url"],
        },
    },
}


def enabled_tools(
    repo: bool = True,
    web: bool = False,
    mcp_ollama_tools: Optional[List[Dict[str, Any]]] = None,
    flags: Optional[ToolFlags] = None,
) -> List[Dict[str, Any]]:
    if flags is None:
        flags = ToolFlags(repo=repo, web=web, mcp_ollama_tools=mcp_ollama_tools)
    tools: List[Dict[str, Any]] = []
    if flags.repo:
        tools.extend([SEARCH_REPO_TOOL, READ_REPO_FILE_TOOL])
    if flags.web:
        tools.extend([WEB_SEARCH_TOOL, FETCH_URL_TOOL])
    tools.extend(domain_tool_schemas(flags))
    if flags.documents:
        tools.extend(DOCUMENT_TOOLS)
    if flags.edits:
        tools.extend(EDIT_TOOLS)
    if flags.mcp_ollama_tools:
        tools.extend(flags.mcp_ollama_tools)
    return tools


def tool_names(tools: List[Dict[str, Any]]) -> List[str]:
    names = []
    for tool in tools:
        fn = tool.get("function") or {}
        name = fn.get("name")
        if name:
            names.append(name)
    return names


class ToolDispatcher:
    def __init__(
        self,
        embed_fn: Callable[[str], List[float]],
        web_fn: Optional[Callable[[str], str]] = None,
        fetch_fn: Optional[Callable[[str], str]] = None,
        mcp_call: Optional[Callable[[str, Dict[str, Any]], str]] = None,
        roots_loader: Callable[[], List[Dict[str, str]]] = load_roots,
        index_loader: Callable[[], Dict[str, Any]] = load_index,
        hub: Optional[DomainHub] = None,
    ) -> None:
        self.embed_fn = embed_fn
        self.web_fn = web_fn or web_search
        self.fetch_fn = fetch_fn or fetch_url
        self.mcp_call = mcp_call
        self.roots_loader = roots_loader
        self.index_loader = index_loader
        self.hub = hub

    def dispatch(self, name: str, arguments: Dict[str, Any]) -> str:
        try:
            if self.hub is not None:
                domain = self.hub.dispatch(name, arguments)
                if domain is not None:
                    return domain
            if name == "search_repo":
                query = str(arguments.get("query") or "")
                index = self.index_loader()
                hits = search_index(index, query, self.embed_fn)
                return format_search_hits(hits)
            if name == "read_repo_file":
                roots = self.roots_loader()
                return read_repo_file(
                    roots,
                    str(arguments.get("repo") or ""),
                    str(arguments.get("path") or ""),
                )
            if name == "web_search":
                return self.web_fn(str(arguments.get("query") or ""))
            if name == "fetch_url":
                return self.fetch_fn(str(arguments.get("url") or ""))
            if name in DOCUMENT_NAMES:
                return run_document_tool(name, arguments, self.roots_loader())
            if name in EDIT_NAMES:
                return run_edit_tool(name, arguments, self.roots_loader())
            if name.startswith("mcp_") and self.mcp_call:
                return self.mcp_call(name, arguments)
            return "Unknown tool: {0}".format(name)
        except (IndexError_, RootsError, Exception) as exc:
            return "Tool error ({0}): {1}".format(name, exc)
