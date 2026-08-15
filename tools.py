"""Ollama tool schemas and local dispatch."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from indexer import (
    IndexError_,
    format_search_hits,
    load_index,
    read_repo_file,
    search_index,
)
from roots import RootsError, load_roots
from web_search import WEB_WARNING, web_search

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
            "Do not send private file contents."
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


def enabled_tools(
    repo: bool = True,
    web: bool = False,
    mcp_ollama_tools: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    tools: List[Dict[str, Any]] = []
    if repo:
        tools.extend([SEARCH_REPO_TOOL, READ_REPO_FILE_TOOL])
    if web:
        tools.append(WEB_SEARCH_TOOL)
    if mcp_ollama_tools:
        tools.extend(mcp_ollama_tools)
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
        mcp_call: Optional[Callable[[str, Dict[str, Any]], str]] = None,
        roots_loader: Callable[[], List[Dict[str, str]]] = load_roots,
        index_loader: Callable[[], Dict[str, Any]] = load_index,
    ) -> None:
        self.embed_fn = embed_fn
        self.web_fn = web_fn or web_search
        self.mcp_call = mcp_call
        self.roots_loader = roots_loader
        self.index_loader = index_loader

    def dispatch(self, name: str, arguments: Dict[str, Any]) -> str:
        try:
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
            if name.startswith("mcp_") and self.mcp_call:
                return self.mcp_call(name, arguments)
            return "Unknown tool: {0}".format(name)
        except (IndexError_, RootsError, Exception) as exc:
            return "Tool error ({0}): {1}".format(name, exc)
