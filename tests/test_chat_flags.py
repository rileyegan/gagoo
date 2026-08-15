from __future__ import annotations

from chat import parse_args, session_tools
from tools import tool_names


def test_cli_web_off_by_default():
    args = parse_args([])
    assert args.web is False
    assert args.mcp is False
    names = tool_names(session_tools(web=args.web, repo=not args.no_repo))
    assert "web_search" not in names
    assert not any(n.startswith("mcp_") for n in names)


def test_cli_web_flag_enables_tool():
    args = parse_args(["--web"])
    assert args.web is True
    names = tool_names(session_tools(web=True))
    assert "web_search" in names


def test_cli_plain_flag():
    assert parse_args([]).plain is False
    assert parse_args(["--plain"]).plain is True
