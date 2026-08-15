from __future__ import annotations

from typing import Any, Dict, List

from agent_loop import run_agent_loop


def test_loop_returns_plain_content():
    def chat_fn(messages, tools):
        return {"role": "assistant", "content": "plain-hi"}

    reply = run_agent_loop(chat_fn, [{"role": "user", "content": "hi"}], None, lambda n, a: "")
    assert reply == "plain-hi"


def test_loop_executes_tool_and_feeds_back():
    calls = {"n": 0}

    def chat_fn(messages, tools):
        calls["n"] += 1
        if calls["n"] == 1:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "function": {
                            "name": "search_repo",
                            "arguments": {"query": "pipeline"},
                        },
                    }
                ],
            }
        # Second round should see the tool result.
        assert any(m.get("role") == "tool" for m in messages)
        tool_msg = [m for m in messages if m.get("role") == "tool"][0]
        assert "hit-text" in tool_msg["content"]
        return {"role": "assistant", "content": "used-the-tool"}

    def dispatch(name: str, arguments: Dict[str, Any]) -> str:
        assert name == "search_repo"
        assert arguments["query"] == "pipeline"
        return "hit-text"

    reply = run_agent_loop(
        chat_fn,
        [{"role": "user", "content": "find pipeline"}],
        [{"type": "function", "function": {"name": "search_repo"}}],
        dispatch,
    )
    assert reply == "used-the-tool"
    assert calls["n"] == 2


def test_loop_stops_at_cap():
    def chat_fn(messages, tools):
        return {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "function": {
                        "name": "search_repo",
                        "arguments": {"query": "x"},
                    }
                }
            ],
        }

    n = {"count": 0}

    def dispatch(name, arguments):
        n["count"] += 1
        return "ok"

    reply = run_agent_loop(
        chat_fn,
        [{"role": "user", "content": "loop"}],
        None,
        dispatch,
        max_rounds=3,
    )
    assert "tool-round cap" in reply
    assert n["count"] == 3
