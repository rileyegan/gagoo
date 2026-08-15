"""One chat conversation: slash commands, tools, and an Ollama turn."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from agent_loop import run_agent_loop
from ollama_client import OllamaClient, OllamaError
from tools import ToolDispatcher, enabled_tools, tool_names
from web_search import WEB_WARNING

SYSTEM_PROMPT = (
    "You are gagoo, a local assistant. The language model runs on this machine. "
    "Use search_repo before guessing about files in configured git roots. "
    "Do not invent paths. Never claim to have read gitignored files such as "
    "bank statements. Use web_search or MCP tools only if they are available. "
    "Do not send private file contents to web search."
)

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
) -> List[Dict[str, Any]]:
    return enabled_tools(repo=repo, web=web, mcp_ollama_tools=mcp_ollama_tools)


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
    ) -> None:
        self.client = client
        self.dispatcher = dispatcher
        self.web_enabled = web_enabled
        self.repo_enabled = repo_enabled
        self.mcp_tools = list(mcp_tools or [])
        self.tools = session_tools(
            web=web_enabled,
            mcp_ollama_tools=self.mcp_tools,
            repo=repo_enabled,
        )
        self.messages: List[Dict[str, Any]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def rebuild_tools(self) -> None:
        self.tools[:] = session_tools(
            web=self.web_enabled,
            mcp_ollama_tools=self.mcp_tools,
            repo=self.repo_enabled,
        )

    def status_line(self) -> str:
        names = tool_names(self.tools)
        return "web {0} · tools: {1}".format(
            "on" if self.web_enabled else "off",
            ", ".join(names) if names else "(none)",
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
        self.messages.append({"role": "user", "content": user_text})
        try:
            reply = chat_once(self.client, self.messages, self.tools, self.dispatcher)
        except OllamaError:
            self.messages.pop()
            raise
        self.messages.append({"role": "assistant", "content": reply})
        return reply
