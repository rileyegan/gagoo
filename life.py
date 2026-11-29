"""Calendar, mail snippets, home checklists, health, sports, travel stores."""

from __future__ import annotations

import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from paths import (
    CALENDAR_PATH,
    EMAIL_PATH,
    HEALTH_PATH,
    HOME_PATH,
    TRAVEL_PATH,
)
from spend import datastuff_root_from_roots
from store import JsonStore, StoreError

RunFn = Callable[[List[str], Path], str]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


CALENDAR_ADD_TOOL = {
    "type": "function",
    "function": {
        "name": "calendar_add",
        "description": "Add a local reminder or event (not Google Calendar unless MCP is on).",
        "parameters": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "YYYY-MM-DD"},
                "title": {"type": "string"},
                "notes": {"type": "string"},
            },
            "required": ["title"],
        },
    },
}

WHATS_TODAY_TOOL = {
    "type": "function",
    "function": {
        "name": "whats_today",
        "description": "List local reminders/events for a date (default today).",
        "parameters": {
            "type": "object",
            "properties": {
                "date": {"type": "string", "description": "YYYY-MM-DD"},
            },
        },
    },
}

EMAIL_SAVE_TOOL = {
    "type": "function",
    "function": {
        "name": "email_save_snippet",
        "description": (
            "Save a mail snippet locally (subject + body). Use after an MCP mail "
            "tool returns a grocery confirmation or other thread. Do not store passwords."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "subject": {"type": "string"},
                "body": {"type": "string"},
                "source": {"type": "string", "description": "Label such as Instacart or Marianos"},
            },
            "required": ["body"],
        },
    },
}

EMAIL_LIST_TOOL = {
    "type": "function",
    "function": {
        "name": "email_list",
        "description": "List saved mail snippets (local cache, not a live inbox).",
        "parameters": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
            },
        },
    },
}

CHECKLIST_ADD_TOOL = {
    "type": "function",
    "function": {
        "name": "checklist_add",
        "description": "Add an item to a named household checklist (home, HOA, baby-prep, …).",
        "parameters": {
            "type": "object",
            "properties": {
                "list": {"type": "string", "description": "Checklist name"},
                "text": {"type": "string"},
            },
            "required": ["list", "text"],
        },
    },
}

CHECKLIST_TICK_TOOL = {
    "type": "function",
    "function": {
        "name": "checklist_tick",
        "description": "Mark a checklist item done (by id from checklist_list, or matching text).",
        "parameters": {
            "type": "object",
            "properties": {
                "list": {"type": "string"},
                "id": {"type": "string"},
                "text": {"type": "string"},
            },
            "required": ["list"],
        },
    },
}

CHECKLIST_LIST_TOOL = {
    "type": "function",
    "function": {
        "name": "checklist_list",
        "description": "Show one household checklist, or names of all lists if list is omitted.",
        "parameters": {
            "type": "object",
            "properties": {"list": {"type": "string"}},
        },
    },
}

HABIT_LOG_TOOL = {
    "type": "function",
    "function": {
        "name": "habit_log",
        "description": "Log a habit or health check-in for a date (default today).",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {"type": "string"},
                "note": {"type": "string"},
                "date": {"type": "string"},
            },
            "required": ["name"],
        },
    },
}

HEALTH_NOTE_TOOL = {
    "type": "function",
    "function": {
        "name": "health_note",
        "description": "Save a short health or appointment note. Not a medical record system.",
        "parameters": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
        },
    },
}

HEALTH_LIST_TOOL = {
    "type": "function",
    "function": {
        "name": "health_list",
        "description": "List recent habit logs and health notes.",
        "parameters": {"type": "object", "properties": {}},
    },
}

SPORTS_GAMEDAY_TOOL = {
    "type": "function",
    "function": {
        "name": "sports_gameday",
        "description": (
            "Run the local datastuff gameday kickoff check (league times vs local calendars). "
            "May request public league feeds. Read-only; does not write calendars."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

TRAVEL_PREF_TOOL = {
    "type": "function",
    "function": {
        "name": "travel_pref",
        "description": "Set or list travel preferences (airports, usual cities, packing notes).",
        "parameters": {
            "type": "object",
            "properties": {
                "key": {"type": "string"},
                "value": {"type": "string"},
            },
        },
    },
}

CALENDAR_TOOLS = [CALENDAR_ADD_TOOL, WHATS_TODAY_TOOL]
EMAIL_TOOLS = [EMAIL_SAVE_TOOL, EMAIL_LIST_TOOL]
HOME_TOOLS = [CHECKLIST_ADD_TOOL, CHECKLIST_TICK_TOOL, CHECKLIST_LIST_TOOL]
HEALTH_TOOLS = [HABIT_LOG_TOOL, HEALTH_NOTE_TOOL, HEALTH_LIST_TOOL]
SPORTS_TOOLS = [SPORTS_GAMEDAY_TOOL]
TRAVEL_TOOLS = [TRAVEL_PREF_TOOL]


class CalendarStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path or CALENDAR_PATH, {"events": []})

    def add(self, title: str, date: str = "", notes: str = "") -> str:
        title_s = (title or "").strip()
        if not title_s:
            return "calendar_add: title is empty."
        day = (date or "").strip() or _today()
        ident = uuid.uuid4().hex[:10]

        def mut(data: Dict[str, Any]) -> None:
            data.setdefault("events", []).append(
                {
                    "id": ident,
                    "date": day,
                    "title": title_s,
                    "notes": (notes or "").strip(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "calendar_add error: {0}".format(exc)
        return "added {0} on {1} ({2}).".format(title_s, day, ident)

    def whats_today(self, date: str = "") -> str:
        day = (date or "").strip() or _today()
        try:
            events = list(self.store.read().get("events") or [])
        except StoreError as exc:
            return "whats_today error: {0}".format(exc)
        hits = [
            item
            for item in events
            if isinstance(item, dict) and str(item.get("date") or "") == day
        ]
        if not hits:
            return "No local events on {0}.".format(day)
        lines = ["Local events on {0}:".format(day)]
        for item in hits:
            extra = item.get("notes")
            suffix = " — {0}".format(extra) if extra else ""
            lines.append("- {0}{1}".format(item.get("title"), suffix))
        return "\n".join(lines)


class EmailStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path or EMAIL_PATH, {"snippets": []})

    def save(self, body: str, subject: str = "", source: str = "") -> str:
        text = (body or "").strip()
        if not text:
            return "email_save_snippet: body is empty."
        ident = uuid.uuid4().hex[:10]

        def mut(data: Dict[str, Any]) -> None:
            data.setdefault("snippets", []).append(
                {
                    "id": ident,
                    "subject": (subject or "").strip() or "(no subject)",
                    "source": (source or "").strip() or "mail",
                    "body": text,
                    "saved": _now(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "email_save_snippet error: {0}".format(exc)
        return "saved mail snippet {0}.".format(ident)

    def list_snips(self, query: str = "") -> str:
        try:
            snippets = list(self.store.read().get("snippets") or [])
        except StoreError as exc:
            return "email_list error: {0}".format(exc)
        needle = (query or "").strip().lower()
        lines = []
        for item in snippets:
            if not isinstance(item, dict):
                continue
            blob = " ".join(
                str(item.get(k) or "") for k in ("subject", "source", "body")
            ).lower()
            if needle and needle not in blob:
                continue
            lines.append(
                "- {0} [{1}] {2}".format(
                    item.get("id"), item.get("source"), item.get("subject")
                )
            )
        if not lines:
            return "No saved mail snippets."
        return "Saved mail snippets:\n" + "\n".join(lines)


class HomeStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path or HOME_PATH, {"lists": {}})

    def add(self, list_name: str, text: str) -> str:
        key = (list_name or "").strip()
        body = (text or "").strip()
        if not key or not body:
            return "checklist_add: list and text are required."
        ident = uuid.uuid4().hex[:8]

        def mut(data: Dict[str, Any]) -> None:
            lists = data.setdefault("lists", {})
            items = lists.setdefault(key, [])
            items.append({"id": ident, "text": body, "done": False})

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "checklist_add error: {0}".format(exc)
        return "added to {0} as {1}.".format(key, ident)

    def tick(self, list_name: str, ident: str = "", text: str = "") -> str:
        key = (list_name or "").strip()
        ident = (ident or "").strip()
        needle = (text or "").strip().lower()
        if not key:
            return "checklist_tick: list is required."
        marked = {"n": 0}

        def mut(data: Dict[str, Any]) -> None:
            items = list((data.get("lists") or {}).get(key) or [])
            for item in items:
                if not isinstance(item, dict):
                    continue
                if ident and str(item.get("id") or "") == ident:
                    item["done"] = True
                    marked["n"] += 1
                elif needle and needle in str(item.get("text") or "").lower():
                    item["done"] = True
                    marked["n"] += 1

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "checklist_tick error: {0}".format(exc)
        if marked["n"] == 0:
            return "checklist_tick: no matching item on {0}.".format(key)
        return "ticked {0} item(s) on {1}.".format(marked["n"], key)

    def list_items(self, list_name: str = "") -> str:
        try:
            lists = self.store.read().get("lists") or {}
        except StoreError as exc:
            return "checklist_list error: {0}".format(exc)
        if not list_name.strip():
            names = sorted(str(k) for k in lists.keys())
            if not names:
                return "No household checklists yet."
            return "Checklists: " + ", ".join(names)
        items = lists.get(list_name.strip()) or []
        if not items:
            return "Checklist {0} is empty.".format(list_name.strip())
        lines = ["{0}:".format(list_name.strip())]
        for item in items:
            if not isinstance(item, dict):
                continue
            mark = "x" if item.get("done") else " "
            lines.append("- [{0}] {1} ({2})".format(mark, item.get("text"), item.get("id")))
        return "\n".join(lines)

    def open_texts(self, list_name: str) -> List[str]:
        key = (list_name or "").strip()
        try:
            items = list((self.store.read().get("lists") or {}).get(key) or [])
        except StoreError:
            return []
        found: List[str] = []
        for item in items:
            if isinstance(item, dict) and not item.get("done"):
                found.append(str(item.get("text") or ""))
        return found

    def add_if_absent(self, list_name: str, text: str) -> str:
        body = (text or "").strip()
        if body and body in self.open_texts(list_name):
            return "already on {0}.".format((list_name or "").strip())
        return self.add(list_name, body)


class HealthStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path or HEALTH_PATH, {"habits": [], "notes": []})

    def habit(self, name: str, note: str = "", date: str = "") -> str:
        name_s = (name or "").strip()
        if not name_s:
            return "habit_log: name is empty."
        day = (date or "").strip() or _today()

        def mut(data: Dict[str, Any]) -> None:
            data.setdefault("habits", []).append(
                {
                    "id": uuid.uuid4().hex[:8],
                    "date": day,
                    "name": name_s,
                    "note": (note or "").strip(),
                }
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "habit_log error: {0}".format(exc)
        return "logged {0} on {1}.".format(name_s, day)

    def note(self, text: str) -> str:
        body = (text or "").strip()
        if not body:
            return "health_note: text is empty."
        ident = uuid.uuid4().hex[:8]

        def mut(data: Dict[str, Any]) -> None:
            data.setdefault("notes", []).append(
                {"id": ident, "text": body, "saved": _now()}
            )

        try:
            self.store.update(mut)
        except StoreError as exc:
            return "health_note error: {0}".format(exc)
        return "saved health note {0}.".format(ident)

    def list_all(self) -> str:
        try:
            data = self.store.read()
        except StoreError as exc:
            return "health_list error: {0}".format(exc)
        lines = []
        for item in data.get("habits") or []:
            if isinstance(item, dict):
                extra = item.get("note")
                suffix = " — {0}".format(extra) if extra else ""
                lines.append(
                    "habit {0}: {1} ({2}){3}".format(
                        item.get("date"), item.get("name"), item.get("id"), suffix
                    )
                )
        for item in data.get("notes") or []:
            if isinstance(item, dict):
                lines.append("note {0}: {1}".format(item.get("id"), item.get("text")))
        if not lines:
            return "No health logs yet."
        return "Health log:\n" + "\n".join(lines[-20:])


class TravelStore:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(path or TRAVEL_PATH, {"prefs": {}})

    def pref(self, key: str = "", value: str = "") -> str:
        try:
            data = self.store.read()
        except StoreError as exc:
            return "travel_pref error: {0}".format(exc)
        prefs = data.get("prefs") if isinstance(data.get("prefs"), dict) else {}
        key_s = (key or "").strip()
        if not key_s:
            if not prefs:
                return "No travel prefs yet."
            lines = ["Travel prefs:"]
            for k in sorted(prefs):
                lines.append("- {0}: {1}".format(k, prefs[k]))
            return "\n".join(lines)
        if value == "" and key_s in prefs:
            return "{0}: {1}".format(key_s, prefs[key_s])
        if value == "":
            return "travel_pref: pass value to set {0}.".format(key_s)
        prefs[key_s] = value.strip()
        data["prefs"] = prefs
        try:
            self.store.write(data)
        except StoreError as exc:
            return "travel_pref error: {0}".format(exc)
        return "set {0}.".format(key_s)


def run_gameday(run_fn: Optional[RunFn] = None) -> str:
    try:
        from roots import load_roots

        roots = load_roots()
    except Exception as exc:
        return "sports_gameday error: {0}".format(exc)
    root = datastuff_root_from_roots(roots)
    if root is None:
        return "sports_gameday: datastuff root not configured."
    script = root / "scripts" / "gameday-time-check.py"
    if not script.is_file():
        return "sports_gameday: gameday-time-check.py is missing."
    cmd = ["python3", str(script)]
    if run_fn is not None:
        return run_fn(cmd, root)
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=90,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return "sports_gameday error: {0}".format(exc)
    text = (proc.stdout or "") + (proc.stderr or "")
    text = text.strip() or "(no output)"
    if len(text) > 4000:
        text = text[:4000] + "\n…"
    return "gameday check (exit {0}):\n{1}".format(proc.returncode, text)
