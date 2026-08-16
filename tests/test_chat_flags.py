from __future__ import annotations

import pytest

from chat import parse_args, session_tools
from tools import tool_names
from version import __version__


def test_cli_web_off_by_default():
    args = parse_args([])
    assert args.web is False
    assert args.mcp is False
    names = tool_names(session_tools(web=args.web, repo=not args.no_repo))
    assert "web_search" not in names
    assert "fetch_url" not in names
    assert not any(n.startswith("mcp_") for n in names)


def test_cli_web_flag_enables_tool():
    args = parse_args(["--web"])
    assert args.web is True
    names = tool_names(session_tools(web=True))
    assert "web_search" in names
    assert "fetch_url" in names


def test_cli_plain_flag():
    assert parse_args([]).plain is False
    assert parse_args(["--plain"]).plain is True


def test_cli_gui_flag():
    assert parse_args([]).gui is False
    assert parse_args(["--gui"]).gui is True


def test_cli_no_rules_flag():
    assert parse_args([]).no_rules is False
    assert parse_args(["--no-rules"]).no_rules is True


def test_cli_version(capsys):
    with pytest.raises(SystemExit) as exc:
        parse_args(["--version"])
    assert exc.value.code == 0
    assert "gagoo {0}".format(__version__) in capsys.readouterr().out
