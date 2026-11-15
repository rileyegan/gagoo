"""Minimal MCP stdio client (JSON-RPC + Content-Length framing).

Works on Python 3.9. Cursor's in-app MCP servers (Google Workspace, browser)
are a different host and are not used here. Point mcp.json at your own
stdio servers if you want tools from this agent.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any, Dict, IO, List, Optional

from version import __version__


class McpError(RuntimeError):
    """MCP config or stdio session failed."""


def load_mcp_config(path: Path) -> Dict[str, Any]:
    """Parse config only. Does not spawn processes or open sockets."""
    if not path.is_file():
        raise McpError("MCP config not found: {0}".format(path))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise McpError("MCP config is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise McpError("MCP config must be a JSON object.")
    servers = data.get("mcpServers", {})
    if servers is None:
        servers = {}
    if not isinstance(servers, dict):
        raise McpError("mcpServers must be an object.")
    return data


def _write_frame(stream: IO[bytes], payload: Dict[str, Any]) -> None:
    blob = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    header = "Content-Length: {0}\r\n\r\n".format(len(blob)).encode("ascii")
    stream.write(header + blob)
    stream.flush()


def _read_line(stream: IO[bytes]) -> bytes:
    line = b""
    while True:
        chunk = stream.read(1)
        if not chunk:
            raise McpError("MCP server closed stdout.")
        line += chunk
        if line.endswith(b"\n"):
            return line


def _read_frame(stream: IO[bytes]) -> Dict[str, Any]:
    headers: Dict[str, str] = {}
    while True:
        line = _read_line(stream)
        stripped = line.strip()
        if stripped == b"":
            break
        if b":" in stripped:
            key, value = stripped.split(b":", 1)
            headers[key.decode("ascii", errors="replace").strip().lower()] = (
                value.decode("ascii", errors="replace").strip()
            )
    length_s = headers.get("content-length")
    if not length_s:
        raise McpError("MCP frame missing Content-Length.")
    length = int(length_s)
    body = stream.read(length)
    if len(body) != length:
        raise McpError("MCP frame truncated.")
    try:
        data = json.loads(body.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise McpError("MCP server sent non-JSON.") from exc
    if not isinstance(data, dict):
        raise McpError("MCP frame is not an object.")
    return data


class McpStdioSession:
    """One stdio MCP server process."""

    def __init__(
        self,
        name: str,
        command: str,
        args: Optional[List[str]] = None,
        env: Optional[Dict[str, str]] = None,
    ) -> None:
        self.name = name
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self._proc: Optional[subprocess.Popen] = None
        self._id = 0
        self._lock = threading.Lock()

    def start(self) -> None:
        # Child inherits this process's environment, then server env overrides.
        child_env = os.environ.copy()
        child_env.update(self.env)
        self._proc = subprocess.Popen(
            [self.command] + self.args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=child_env,
        )
        if self._proc.stdin is None or self._proc.stdout is None:
            raise McpError(
                "Failed to open stdio pipes for MCP server '{0}'.".format(self.name)
            )
        result = self._rpc(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "gagoo", "version": __version__},
            },
        )
        if "error" in result:
            raise McpError("MCP initialize failed: {0}".format(result["error"]))
        _write_frame(
            self._proc.stdin,
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        )

    def close(self) -> None:
        if self._proc is None:
            return
        try:
            self._proc.terminate()
            self._proc.wait(timeout=3)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None

    def _rpc(self, method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if self._proc is None or self._proc.stdin is None or self._proc.stdout is None:
            raise McpError("MCP session is not started.")
        with self._lock:
            self._id += 1
            req_id = self._id
            payload: Dict[str, Any] = {
                "jsonrpc": "2.0",
                "id": req_id,
                "method": method,
            }
            if params is not None:
                payload["params"] = params
            _write_frame(self._proc.stdin, payload)
            while True:
                frame = _read_frame(self._proc.stdout)
                if frame.get("id") == req_id:
                    return frame

    def list_tools(self) -> List[Dict[str, Any]]:
        frame = self._rpc("tools/list", {})
        if "error" in frame:
            raise McpError("tools/list failed: {0}".format(frame["error"]))
        result = frame.get("result") or {}
        tools = result.get("tools") or []
        out = []
        for tool in tools:
            if not isinstance(tool, dict) or not tool.get("name"):
                continue
            prefixed = dict(tool)
            prefixed["gagoo_mcp_server"] = self.name
            prefixed["gagoo_mcp_name"] = tool["name"]
            prefixed["name"] = "mcp_{0}_{1}".format(self.name, tool["name"])
            out.append(prefixed)
        return out

    def call_tool(self, original_name: str, arguments: Dict[str, Any]) -> str:
        frame = self._rpc(
            "tools/call", {"name": original_name, "arguments": arguments}
        )
        if "error" in frame:
            return "MCP error: {0}".format(frame["error"])
        result = frame.get("result") or {}
        content = result.get("content") or []
        texts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                texts.append(str(item.get("text") or ""))
            elif isinstance(item, dict) and "text" in item:
                texts.append(str(item["text"]))
        if texts:
            return "\n".join(texts)
        return json.dumps(result)


class McpBundle:
    def __init__(
        self, sessions: List[McpStdioSession], tools: List[Dict[str, Any]]
    ) -> None:
        self.sessions = sessions
        self.tools = tools

    def close(self) -> None:
        for session in self.sessions:
            session.close()

    def call(self, ollama_name: str, arguments: Dict[str, Any]) -> str:
        for session in self.sessions:
            prefix = "mcp_{0}_".format(session.name)
            if ollama_name.startswith(prefix):
                original = ollama_name[len(prefix) :]
                return session.call_tool(original, arguments)
        return "Unknown MCP tool: {0}".format(ollama_name)


def connect_mcp_servers(config: Dict[str, Any]) -> McpBundle:
    """Spawn stdio servers from a parsed mcp.json. Empty mcpServers is a no-op."""
    servers = config.get("mcpServers") or {}
    sessions: List[McpStdioSession] = []
    tools: List[Dict[str, Any]] = []
    try:
        for name, spec in servers.items():
            if not isinstance(spec, dict):
                raise McpError("Server '{0}' must be an object.".format(name))
            command = spec.get("command")
            if not command:
                raise McpError("Server '{0}' needs a command.".format(name))
            args = spec.get("args") or []
            if not isinstance(args, list):
                raise McpError("Server '{0}' args must be a list.".format(name))
            env = spec.get("env") or {}
            if not isinstance(env, dict):
                raise McpError("Server '{0}' env must be an object.".format(name))
            env_strings: Dict[str, str] = {}
            for key, value in env.items():
                if not isinstance(key, str) or not isinstance(value, str):
                    raise McpError(
                        "Server '{0}' env keys and values must be strings.".format(name)
                    )
                env_strings[key] = value
            session = McpStdioSession(
                name, str(command), [str(a) for a in args], env_strings
            )
            session.start()
            sessions.append(session)
            tools.extend(session.list_tools())
    except Exception:
        for session in sessions:
            session.close()
        raise
    return McpBundle(sessions, tools)


def mcp_tools_to_ollama(mcp_tools: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ollama_tools = []
    for tool in mcp_tools:
        schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
        ollama_tools.append(
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description")
                    or "MCP tool {0}".format(tool["name"]),
                    "parameters": schema,
                },
            }
        )
    return ollama_tools
