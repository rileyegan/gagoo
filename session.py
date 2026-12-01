"""One chat conversation: slash commands, tools, and an Ollama turn."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from crew import Crew
from urllib.parse import urlparse

from agent_loop import run_agent_loop
from domains import ToolFlags
from ollama_client import OllamaClient, OllamaError
from tools import ToolDispatcher, enabled_tools, tool_names
from web_search import WEB_WARNING

SYSTEM_PROMPT = (
    "You are gagoo, a local assistant. The language model runs on this machine. "
    "Use search_repo before guessing about files in configured git roots. "
    "Do not invent paths. Never claim to have read gitignored files such as "
    "bank statements. Use web_search, fetch_url, or MCP tools only if they "
    "are available. fetch_url is for public http(s) pages only, not "
    "localhost. Do not send private file contents to web search. "
    "When remember/recall exist, save standing facts there and recall them "
    "instead of guessing. When query_spend exists, use it for money questions "
    "and never invent amounts. When pantry tools exist, mark items out when "
    "the user says they are out, and import_order for grocery lists or mail "
    "snippets — do not claim you logged into a grocery store. "
    "Never print http or https URLs in your reply. Terminals treat them as "
    "clickable links and they 404. Cite a source by name only "
    "(for example: National Weather Service)."
)

_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\(https?://[^)\s]+\)", re.IGNORECASE)
_BARE_URL = re.compile(r"<?https?://[^\s<>]+>?", re.IGNORECASE)


def without_clickable_urls(text: str) -> str:
    """Replace http(s) URLs so the terminal cannot cmd-click them."""

    def _from_markdown(match: re.Match) -> str:
        label = match.group(1).strip()
        if label and not label.lower().startswith("http"):
            return label
        return _hostname(match.group(0))

    def _from_bare(match: re.Match) -> str:
        return _hostname(match.group(0))

    cleaned = _MARKDOWN_LINK.sub(_from_markdown, text)
    return _BARE_URL.sub(_from_bare, cleaned)


def _hostname(raw: str) -> str:
    url = raw.strip("<>")
    host = urlparse(url).hostname
    return host if host else "source"

HELP_TEXT = (
    "Commands:\n"
    "  /help       this list\n"
    "  /web on     enable web search (query text leaves this machine)\n"
    "  /web off    disable web search\n"
    "  /quit       exit"
)


class CommandResult:
    """Outcome of a typed line before it is sent to the model."""

    __slots__ = ("kind", "text")

    def __init__(self, kind: str, text: str = "") -> None:
        self.kind = kind  # empty | exit | status | prompt
        self.text = text


def session_tools(
    web: bool = False,
    mcp_ollama_tools: Optional[List[Dict[str, Any]]] = None,
    repo: bool = True,
    flags: Optional[ToolFlags] = None,
) -> List[Dict[str, Any]]:
    if flags is None:
        flags = ToolFlags(repo=repo, web=web, mcp_ollama_tools=mcp_ollama_tools)
    return enabled_tools(flags=flags)


def chat_once(
    client: OllamaClient,
    messages: List[Dict[str, Any]],
    tools: List[Dict[str, Any]],
    dispatcher: ToolDispatcher,
) -> str:
    def chat_fn(msgs, tool_list):
        return client.chat(msgs, tools=tool_list)

    return run_agent_loop(chat_fn, messages, tools or None, dispatcher.dispatch)


class ChatSession:
    def __init__(
        self,
        client: OllamaClient,
        dispatcher: ToolDispatcher,
        web_enabled: bool = False,
        repo_enabled: bool = True,
        mcp_tools: Optional[List[Dict[str, Any]]] = None,
        system_prompt: Optional[str] = None,
        startup_prompt: Optional[str] = None,
        flags: Optional[ToolFlags] = None,
        crew: Optional[Crew] = None,
    ) -> None:
        self.client = client
        self.dispatcher = dispatcher
        self.web_enabled = web_enabled
        self.repo_enabled = repo_enabled
        self.mcp_tools = list(mcp_tools or [])
        self.startup_prompt = startup_prompt
        if flags is None:
            flags = ToolFlags(
                repo=repo_enabled,
                web=web_enabled,
                mcp_ollama_tools=self.mcp_tools,
            )
        self.flags = flags
        self.flags.repo = repo_enabled
        self.flags.web = web_enabled
        self.flags.mcp_ollama_tools = self.mcp_tools
        prompt = SYSTEM_PROMPT if system_prompt is None else system_prompt
        self.messages: List[Dict[str, Any]] = [
            {"role": "system", "content": prompt}
        ]
        self.tools = session_tools(flags=self.flags)
        self.crew = crew
        self.last_seat = ""
        self.last_tool_names: Optional[List[str]] = None

    def rebuild_tools(self) -> None:
        self.flags.web = self.web_enabled
        self.flags.repo = self.repo_enabled
        self.flags.mcp_ollama_tools = self.mcp_tools
        self.tools[:] = session_tools(flags=self.flags)

    def status_line(self) -> str:
        web = "on" if self.web_enabled else "off"
        if self.crew is None:
            names = tool_names(self.tools)
            return "web {0} · tools: {1}".format(
                web, ", ".join(names) if names else "(none)"
            )
        seat = self.last_seat or "-"
        if self.last_tool_names is None:
            return "team {0} · seat {1} · web {2}".format(self.crew.team.id, seat, web)
        shown = ", ".join(self.last_tool_names) if self.last_tool_names else "(none)"
        return "team {0} · seat {1} · web {2} · tools: {3}".format(
            self.crew.team.id, seat, web, shown
        )

    def handle_command(self, line: str) -> CommandResult:
        text = line.strip()
        if not text:
            return CommandResult("empty")
        if text in ("/quit", "/exit"):
            return CommandResult("exit")
        if text in ("/help", "/?"):
            return CommandResult("status", HELP_TEXT)
        if text.startswith("/web"):
            return self._handle_web(text)
        if text.startswith("/"):
            return CommandResult(
                "status",
                "Unknown command. Type /help for the list.",
            )
        return CommandResult("prompt", text)

    def _handle_web(self, text: str) -> CommandResult:
        parts = text.split()
        if len(parts) != 2 or parts[1] not in ("on", "off"):
            return CommandResult("status", "Usage: /web on  or  /web off")
        self.web_enabled = parts[1] == "on"
        self.rebuild_tools()
        if self.web_enabled:
            return CommandResult("status", WEB_WARNING + "\nWeb search: on")
        return CommandResult("status", "Web search: off")

    def ask(self, user_text: str) -> str:
        if self.crew is not None:
            return self._ask_crew(user_text)
        self.messages.append({"role": "user", "content": user_text})
        try:
            reply = chat_once(self.client, self.messages, self.tools, self.dispatcher)
        except OllamaError:
            self.messages.pop()
            raise
        reply = without_clickable_urls(reply)
        self.messages.append({"role": "assistant", "content": reply})
        return reply

    def _ask_crew(self, user_text: str) -> str:
        history = [
            {"role": item["role"], "content": str(item.get("content") or "")}
            for item in self.messages
            if item.get("role") in ("user", "assistant")
        ]

        def chat_fn(messages, tools):
            return self.client.chat(messages, tools=tools)

        turn = self.crew.complete(
            user_text,
            history,
            chat_fn,
            self.dispatcher.dispatch,
            self.flags,
        )
        reply = without_clickable_urls(turn.reply)
        self.messages.append({"role": "user", "content": user_text})
        self.messages.append({"role": "assistant", "content": reply})
        self.last_seat = turn.agent
        self.last_tool_names = list(turn.tools)
        return reply
