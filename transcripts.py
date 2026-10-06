"""Persist ChatSession message lists so the phone can resume a thread."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from paths import SESSION_FILE_MAX_BYTES, SESSION_ID_MAX, SESSIONS_DIR

_SESSION_ID = re.compile(r"^[A-Za-z0-9_-]+$")


class TranscriptError(RuntimeError):
    """A session id or transcript file is not usable."""


def check_session_id(session_id: str) -> str:
    text = (session_id or "").strip()
    if not text or len(text) > SESSION_ID_MAX or not _SESSION_ID.match(text):
        raise TranscriptError(
            "session id must be 1-{0} letters, digits, _ or -.".format(SESSION_ID_MAX)
        )
    return text


def session_path(session_id: str, directory: Optional[Path] = None) -> Path:
    ident = check_session_id(session_id)
    root = directory if directory is not None else SESSIONS_DIR
    return Path(root) / (ident + ".json")


def save_messages(
    session_id: str,
    messages: List[Dict[str, Any]],
    directory: Optional[Path] = None,
) -> Path:
    path = session_path(session_id, directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps({"session_id": check_session_id(session_id), "messages": messages})
    encoded = payload.encode("utf-8")
    if len(encoded) > SESSION_FILE_MAX_BYTES:
        raise TranscriptError("session transcript exceeds the size cap")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_bytes(encoded)
    tmp.replace(path)
    return path


def load_messages(
    session_id: str,
    system_prompt: str,
    directory: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    path = session_path(session_id, directory)
    if not path.is_file():
        return [{"role": "system", "content": system_prompt}]
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TranscriptError("could not read session {0}: {1}".format(session_id, exc)) from exc
    msgs = data.get("messages") if isinstance(data, dict) else None
    if not isinstance(msgs, list) or not msgs:
        return [{"role": "system", "content": system_prompt}]
    out: List[Dict[str, Any]] = []
    for item in msgs:
        if isinstance(item, dict) and item.get("role"):
            out.append(item)
    if not out:
        return [{"role": "system", "content": system_prompt}]
    if out[0].get("role") == "system":
        out[0] = {"role": "system", "content": system_prompt}
    else:
        out.insert(0, {"role": "system", "content": system_prompt})
    return out
