"""Long-term facts about the user. Not a chat transcript and not a .gak file."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from paths import MEMORY_PATH
from store import JsonStore, StoreError

REMEMBER_TOOL = {
    "type": "function",
    "function": {
        "name": "remember",
        "description": (
            "Save a standing fact about the user (preferences, people, household "
            "rules). Use for things that should survive a new chat thread."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "fact": {
                    "type": "string",
                    "description": "The fact to remember, in one or two sentences",
                }
            },
            "required": ["fact"],
        },
    },
}

RECALL_TOOL = {
    "type": "function",
    "function": {
        "name": "recall",
        "description": (
            "Search saved standing facts. Empty query returns all facts. "
            "Use before guessing preferences."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Substring to match, or empty for all",
                }
            },
        },
    },
}

FORGET_TOOL = {
    "type": "function",
    "function": {
        "name": "forget",
        "description": "Delete a standing fact by id from recall, or by matching text.",
        "parameters": {
            "type": "object",
            "properties": {
                "id": {"type": "string", "description": "Fact id from recall"},
                "query": {
                    "type": "string",
                    "description": "Delete facts whose text contains this",
                },
            },
        },
    },
}

MEMORY_TOOLS = [REMEMBER_TOOL, RECALL_TOOL, FORGET_TOOL]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class MemoryStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path if path is not None else MEMORY_PATH, {"facts": []})

    def remember(self, fact: str) -> str:
        text = (fact or "").strip()
        if not text:
            return "remember: fact is empty."
        ident = uuid.uuid4().hex[:12]

        def add(data: Dict[str, Any]) -> None:
            facts = data.setdefault("facts", [])
            facts.append({"id": ident, "text": text, "created": _now()})

        try:
            self.store.update(add)
        except StoreError as exc:
            return "remember error: {0}".format(exc)
        return "remembered {0}: {1}".format(ident, text)

    def recall(self, query: str = "") -> str:
        try:
            facts = list(self.store.read().get("facts") or [])
        except StoreError as exc:
            return "recall error: {0}".format(exc)
        needle = (query or "").strip().lower()
        hits: List[Dict[str, Any]] = []
        for item in facts:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "")
            if needle and needle not in text.lower() and needle not in str(item.get("id") or ""):
                continue
            hits.append(item)
        if not hits:
            return "No saved facts" + (" matching {0!r}.".format(query) if needle else ".")
        lines = []
        for item in hits:
            lines.append("- {0}: {1}".format(item.get("id"), item.get("text")))
        return "Saved facts:\n" + "\n".join(lines)

    def forget(self, ident: str = "", query: str = "") -> str:
        ident = (ident or "").strip()
        query = (query or "").strip().lower()
        if not ident and not query:
            return "forget: pass id or query."
        removed = {"n": 0}

        def drop(data: Dict[str, Any]) -> None:
            facts = list(data.get("facts") or [])
            keep = []
            for item in facts:
                if not isinstance(item, dict):
                    continue
                text = str(item.get("text") or "").lower()
                iid = str(item.get("id") or "")
                if ident and iid == ident:
                    removed["n"] += 1
                    continue
                if query and query in text:
                    removed["n"] += 1
                    continue
                keep.append(item)
            data["facts"] = keep

        try:
            self.store.update(drop)
        except StoreError as exc:
            return "forget error: {0}".format(exc)
        return "forgot {0} fact(s).".format(removed["n"])
