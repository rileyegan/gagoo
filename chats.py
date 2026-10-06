"""Local chat thread store. JSON files under .chats/; never sent off-machine."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from paths import CHATS_DIR

TITLE_MAX = 48
DEFAULT_TITLE = "New chat"


class ChatError(ValueError):
    """Chat store read or write failed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def title_from_messages(messages: List[Dict[str, Any]], limit: int = TITLE_MAX) -> str:
    for message in messages:
        if message.get("role") != "user":
            continue
        text = str(message.get("content") or "").strip().replace("\n", " ")
        if not text:
            continue
        if len(text) > limit:
            return text[:limit].rstrip() + "…"
        return text
    return DEFAULT_TITLE


def _record_path(directory: Path, chat_id: str) -> Path:
    return directory / "{0}.json".format(chat_id)


def _validate_id(chat_id: str) -> str:
    text = (chat_id or "").strip()
    if not text or "/" in text or "\\" in text or text in (".", ".."):
        raise ChatError("Invalid chat id.")
    return text


def _from_json(data: Any, chat_id: str) -> Dict[str, Any]:
    if not isinstance(data, dict):
        raise ChatError("Chat file is not an object: {0}".format(chat_id))
    messages = data.get("messages")
    if not isinstance(messages, list):
        messages = []
    title = data.get("title") or title_from_messages(messages)
    return {
        "id": str(data.get("id") or chat_id),
        "title": str(title),
        "updated_at": str(data.get("updated_at") or ""),
        "model": str(data.get("model") or ""),
        "web_enabled": bool(data.get("web_enabled")),
        "messages": messages,
    }


def create(
    directory: Optional[Path] = None,
    model: str = "",
    web_enabled: bool = False,
    messages: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    dest = Path(directory) if directory is not None else CHATS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    record = {
        "id": str(uuid.uuid4()),
        "title": title_from_messages(messages or []),
        "updated_at": _now(),
        "model": model,
        "web_enabled": web_enabled,
        "messages": list(messages or []),
    }
    save(record, dest)
    return record


def save(record: Dict[str, Any], directory: Optional[Path] = None) -> Path:
    dest = Path(directory) if directory is not None else CHATS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    chat_id = _validate_id(str(record.get("id") or ""))
    messages = list(record.get("messages") or [])
    payload = {
        "id": chat_id,
        "title": str(record.get("title") or title_from_messages(messages)),
        "updated_at": _now(),
        "model": str(record.get("model") or ""),
        "web_enabled": bool(record.get("web_enabled")),
        "messages": messages,
    }
    if not payload["title"]:
        payload["title"] = DEFAULT_TITLE
    path = _record_path(dest, chat_id)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return path


def load(chat_id: str, directory: Optional[Path] = None) -> Dict[str, Any]:
    dest = Path(directory) if directory is not None else CHATS_DIR
    chat_id = _validate_id(chat_id)
    path = _record_path(dest, chat_id)
    if not path.is_file():
        raise ChatError("No chat {0}.".format(chat_id))
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ChatError("Chat {0} is not valid JSON.".format(chat_id)) from exc
    return _from_json(data, chat_id)


def list_chats(directory: Optional[Path] = None) -> List[Dict[str, Any]]:
    dest = Path(directory) if directory is not None else CHATS_DIR
    if not dest.is_dir():
        return []
    rows: List[Dict[str, Any]] = []
    for path in dest.glob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            rows.append(_from_json(data, path.stem))
        except (OSError, json.JSONDecodeError, ChatError):
            continue
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def delete(chat_id: str, directory: Optional[Path] = None) -> None:
    dest = Path(directory) if directory is not None else CHATS_DIR
    path = _record_path(dest, _validate_id(chat_id))
    if path.is_file():
        path.unlink()
