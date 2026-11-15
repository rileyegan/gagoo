from __future__ import annotations

from pathlib import Path

from mcp_client import connect_mcp_servers, load_mcp_config, mcp_tools_to_ollama
from paths import MCP_EXAMPLE_PATH
from tools import enabled_tools, tool_names


def test_example_config_loads_without_sockets():
    data = load_mcp_config(MCP_EXAMPLE_PATH)
    assert data.get("mcpServers") == {}


def test_empty_servers_do_not_spawn():
    bundle = connect_mcp_servers({"mcpServers": {}})
    try:
        assert bundle.sessions == []
        assert bundle.tools == []
    finally:
        bundle.close()


def test_default_session_has_no_mcp_tools():
    names = tool_names(enabled_tools(repo=True, web=False, mcp_ollama_tools=None))
    assert not any(n.startswith("mcp_") for n in names)


def test_fake_stdio_echo_roundtrip():
    server = Path(__file__).resolve().parent / "fake_mcp_server.py"
    bundle = connect_mcp_servers(
        {
            "mcpServers": {
                "fake": {
                    "command": "python3",
                    "args": [str(server)],
                }
            }
        }
    )
    try:
        names = [t["name"] for t in bundle.tools]
        assert "mcp_fake_echo" in names
        ollama_tools = mcp_tools_to_ollama(bundle.tools)
        assert any(
            (t.get("function") or {}).get("name") == "mcp_fake_echo" for t in ollama_tools
        )
        result = bundle.call("mcp_fake_echo", {"text": "hello"})
        assert result == "echo:hello"
    finally:
        bundle.close()


def test_fake_stdio_env_roundtrip():
    server = Path(__file__).resolve().parent / "fake_mcp_server.py"
    bundle = connect_mcp_servers(
        {
            "mcpServers": {
                "fake": {
                    "command": "python3",
                    "args": [str(server)],
                    "env": {"GAGOO_MCP_PROBE": "roundtrip-ok"},
                }
            }
        }
    )
    try:
        names = [t["name"] for t in bundle.tools]
        assert "mcp_fake_probe_env" in names
        result = bundle.call("mcp_fake_probe_env", {})
        assert result == "roundtrip-ok"
    finally:
        bundle.close()
