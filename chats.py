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
WINDOWS_NAME = "windows.json"
CHAT_SORTS = ("opened", "name", "updated")


class ChatError(ValueError):
    """Chat store read or write failed."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _birth_stamp(path: Path) -> str:
    """When the chat file was created. Unchanged by later saves."""
    try:
        stamp = getattr(path.stat(), "st_birthtime", 0) or 0
    except OSError:
        return ""
    if stamp <= 0:
        return ""
    return datetime.fromtimestamp(stamp, timezone.utc).isoformat()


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
        "created_at": str(data.get("created_at") or ""),
        "updated_at": str(data.get("updated_at") or ""),
        "model": str(data.get("model") or ""),
        "web_enabled": bool(data.get("web_enabled")),
        "title_locked": bool(data.get("title_locked")),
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
    now = _now()
    record = {
        "id": str(uuid.uuid4()),
        "title": title_from_messages(messages or []),
        "created_at": now,
        "updated_at": now,
        "model": model,
        "web_enabled": web_enabled,
        "title_locked": False,
        "messages": list(messages or []),
    }
    save(record, dest)
    return record


def save(record: Dict[str, Any], directory: Optional[Path] = None) -> Path:
    dest = Path(directory) if directory is not None else CHATS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    chat_id = _validate_id(str(record.get("id") or ""))
    messages = list(record.get("messages") or [])
    path = _record_path(dest, chat_id)
    previous: Dict[str, Any] = {}
    if path.is_file():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            loaded = {}
        if isinstance(loaded, dict):
            previous = loaded
    created = str(record.get("created_at") or previous.get("created_at") or "")
    if not created:
        created = _birth_stamp(path)
    if "title_locked" in record:
        locked = bool(record.get("title_locked"))
    else:
        locked = bool(previous.get("title_locked"))
    title = str(record.get("title") or "")
    if locked and previous.get("title") and not record.get("title_locked"):
        title = str(previous.get("title") or title)
    payload = {
        "id": chat_id,
        "title": title or title_from_messages(messages),
        "created_at": created or _now(),
        "updated_at": _now(),
        "model": str(record.get("model") or ""),
        "web_enabled": bool(record.get("web_enabled")),
        "title_locked": locked,
        "messages": messages,
    }
    if not payload["title"]:
        payload["title"] = DEFAULT_TITLE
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
        if path.name == WINDOWS_NAME:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            row = _from_json(data, path.stem)
            if not row["created_at"]:
                row["created_at"] = _birth_stamp(path) or row["updated_at"]
            rows.append(row)
        except (OSError, json.JSONDecodeError, ChatError):
            continue
    rows.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
    return rows


def delete(chat_id: str, directory: Optional[Path] = None) -> None:
    dest = Path(directory) if directory is not None else CHATS_DIR
    path = _record_path(dest, _validate_id(chat_id))
    if path.is_file():
        path.unlink()


def _windows_path(directory: Path) -> Path:
    return directory / WINDOWS_NAME


def load_windows(directory: Optional[Path] = None) -> Dict[str, Any]:
    """Open agent windows from the last TUI run. Missing files mean none."""
    dest = Path(directory) if directory is not None else CHATS_DIR
    empty: Dict[str, Any] = {"open_ids": [], "active_id": "", "sort": "opened"}
    path = _windows_path(dest)
    if not path.is_file():
        return empty
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    open_ids: List[str] = []
    for item in data.get("open_ids") or []:
        text = str(item).strip()
        if text and text not in open_ids and text != WINDOWS_NAME:
            open_ids.append(text)
    active = str(data.get("active_id") or "").strip()
    if active not in open_ids:
        active = open_ids[0] if open_ids else ""
    sort = str(data.get("sort") or "opened")
    if sort not in CHAT_SORTS:
        sort = "opened"
    return {"open_ids": open_ids, "active_id": active, "sort": sort}


def save_windows(
    open_ids: List[str],
    active_id: str = "",
    directory: Optional[Path] = None,
    sort: Optional[str] = None,
) -> None:
    dest = Path(directory) if directory is not None else CHATS_DIR
    dest.mkdir(parents=True, exist_ok=True)
    ids: List[str] = []
    for item in open_ids:
        text = str(item).strip()
        if text and text not in ids:
            ids.append(text)
    active = active_id if active_id in ids else (ids[0] if ids else "")
    chosen = str(sort or "")
    if chosen not in CHAT_SORTS:
        chosen = str(load_windows(dest).get("sort") or "opened")
    if chosen not in CHAT_SORTS:
        chosen = "opened"
    payload = {"open_ids": ids, "active_id": active, "sort": chosen}
    _windows_path(dest).write_text(
        json.dumps(payload, indent=2) + "\n", encoding="utf-8"
    )
