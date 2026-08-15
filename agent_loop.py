"""Chat turn loop: Ollama plus local tools, with a hard round cap."""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional

from paths import MAX_TOOL_ROUNDS

DispatchFn = Callable[[str, Dict[str, Any]], str]


def parse_tool_arguments(raw: Any) -> Dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return {"_raw": raw}
        return data if isinstance(data, dict) else {"_raw": raw}
    return {}


def extract_tool_calls(message: Dict[str, Any]) -> List[Dict[str, Any]]:
    calls = message.get("tool_calls") or []
    if not isinstance(calls, list):
        return []
    out = []
    for call in calls:
        if not isinstance(call, dict):
            continue
        fn = call.get("function") or {}
        name = fn.get("name")
        if not name:
            continue
        out.append(
            {
                "id": call.get("id") or name,
                "name": name,
                "arguments": parse_tool_arguments(fn.get("arguments")),
            }
        )
    return out


def run_agent_loop(
    chat_fn: Callable[..., Dict[str, Any]],
    messages: List[Dict[str, Any]],
    tools: Optional[List[Dict[str, Any]]],
    dispatch: DispatchFn,
    max_rounds: int = MAX_TOOL_ROUNDS,
) -> str:
    """Call chat_fn until a normal reply or the tool-round cap.

    ``chat_fn(messages, tools)`` must return an Ollama-style message dict.
    """
    tool_list = tools or None
    for round_i in range(max_rounds):
        message = chat_fn(messages, tool_list)
        calls = extract_tool_calls(message)
        if not calls:
            content = message.get("content")
            return "" if content is None else str(content)
        messages.append(message)
        for call in calls:
            result = dispatch(call["name"], call["arguments"])
            messages.append(
                {
                    "role": "tool",
                    "tool_name": call["name"],
                    "content": result,
                }
            )
        _ = round_i
    return (
        "Stopped: reached the tool-round cap ({0}) without a final answer.".format(
            max_rounds
        )
    )
