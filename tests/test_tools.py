from __future__ import annotations

from tools import SEARCH_REPO_TOOL, ToolDispatcher, enabled_tools, tool_names


def test_default_tools_have_repo_not_web_or_mcp():
    names = tool_names(enabled_tools(repo=True, web=False, mcp_ollama_tools=None))
    assert "search_repo" in names
    assert "read_repo_file" in names
    assert "read_docx" not in names
    assert "run_shell" not in names
    assert "create_file" not in names
    assert "web_search" not in names
    assert "fetch_url" not in names
    assert "query_spend" not in names
    assert "remember" not in names
    assert not any(n.startswith("mcp_") for n in names)


def test_web_flag_adds_web_search():
    names = tool_names(enabled_tools(repo=True, web=True))
    assert "web_search" in names
    assert "fetch_url" in names


def test_no_repo_no_web_is_empty():
    assert tool_names(enabled_tools(repo=False, web=False)) == []


def test_web_dispatch_uses_stub_not_network():
    seen = []

    def fake_web(query: str) -> str:
        seen.append(query)
        return "stub-result"

    dispatcher = ToolDispatcher(
        embed_fn=lambda text: [1.0],
        web_fn=fake_web,
    )
    out = dispatcher.dispatch("web_search", {"query": "weather"})
    assert out == "stub-result"
    assert seen == ["weather"]


def test_fetch_dispatch_uses_stub_not_network():
    seen = []

    def fake_fetch(url: str) -> str:
        seen.append(url)
        return "fetched-body"

    dispatcher = ToolDispatcher(
        embed_fn=lambda text: [1.0],
        fetch_fn=fake_fetch,
    )
    out = dispatcher.dispatch(
        "fetch_url",
        {"url": "https://api.weather.gov/points/41.921,-87.702"},
    )
    assert out == "fetched-body"
    assert seen == ["https://api.weather.gov/points/41.921,-87.702"]
