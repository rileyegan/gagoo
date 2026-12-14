from __future__ import annotations

from session import ChatSession, HELP_TEXT, session_tools
from tools import tool_names
from web_search import WEB_WARNING


class _DummyClient:
    model = "dummy"


class _DummyDispatcher:
    pass


def _session(**kwargs) -> ChatSession:
    return ChatSession(
        client=_DummyClient(),  # type: ignore[arg-type]
        dispatcher=_DummyDispatcher(),  # type: ignore[arg-type]
        **kwargs
    )


def test_empty_and_quit_commands():
    session = _session()
    assert session.handle_command("").kind == "empty"
    assert session.handle_command("   ").kind == "empty"
    assert session.handle_command("/quit").kind == "exit"
    assert session.handle_command("/exit").kind == "exit"


def test_help_command():
    result = _session().handle_command("/help")
    assert result.kind == "status"
    assert "/web on" in result.text
    assert HELP_TEXT in result.text or "/quit" in result.text


def test_unknown_slash_command():
    result = _session().handle_command("/nope")
    assert result.kind == "status"
    assert "Unknown" in result.text


def test_web_toggle_rebuilds_tools():
    session = _session(web_enabled=False, repo_enabled=True)
    assert "web_search" not in tool_names(session.tools)
    on = session.handle_command("/web on")
    assert on.kind == "status"
    assert "Web search: on" in on.text
    assert WEB_WARNING.split(":")[0] in on.text
    assert "web_search" in tool_names(session.tools)
    off = session.handle_command("/web off")
    assert off.text == "Web search: off"
    assert "web_search" not in tool_names(session.tools)


def test_web_usage_message():
    result = _session().handle_command("/web")
    assert result.kind == "status"
    assert "Usage" in result.text


def test_plain_prompt_passes_through():
    result = _session().handle_command("What is in datastuff?")
    assert result.kind == "prompt"
    assert result.text == "What is in datastuff?"


def test_without_clickable_urls_strips_http_links():
    from session import without_clickable_urls

    text = (
        "Source: [NWS](https://api.weather.gov/gridpoints/LOT/73,75/forecast)\n"
        "Also <https://forecast.weather.gov/MapClick.php?lat=41.921&lon=-87.702>"
    )
    cleaned = without_clickable_urls(text)
    assert "http" not in cleaned.lower()
    assert "NWS" in cleaned
    # The markdown link keeps its label; the bare link keeps only its host name.
    assert cleaned == "Source: NWS\nAlso forecast.weather.gov"


def test_status_line_mentions_web_and_tools():
    session = _session(web_enabled=True, repo_enabled=False)
    line = session.status_line()
    assert "web on" in line
    names = tool_names(session_tools(web=True, repo=False))
    assert "web_search" in names
    assert "fetch_url" in names
    assert "search_repo" not in names
