"""Desktop app state: chats, the file tree, and the editor.

The window itself is Qt (desktop_qt.py). Tk on this Mac does not paint
widget colors, and a browser tab is not the desktop app.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import chats
from paths import CHATS_DIR, OLLAMA_HOST, REPO_ROOT, ROOTS_PATH
from session import ChatSession
from version import __version__
from workspace import (
    WorkspaceError,
    add_existing_root,
    clone_repo,
    list_tracked_paths,
    load_allowlist,
    nested_tree,
    read_workspace_file,
    workspace_roots,
    write_workspace_file,
)

INTRO = (
    "Type in the peach box and press Return. "
    "The model is Ollama at {0}. "
    "This page is not the phone server."
).format(OLLAMA_HOST)


class DesktopHub:
    """Chat, file tree, and editor state for the desktop page."""

    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
        chats_dir: Optional[Path] = None,
        roots_path: Optional[Path] = None,
        repo_root: Optional[Path] = None,
        session_factory: Optional[Callable[[], ChatSession]] = None,
    ) -> None:
        self._template = session
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self.chats_dir = Path(chats_dir) if chats_dir is not None else CHATS_DIR
        self.roots_path = Path(roots_path) if roots_path is not None else ROOTS_PATH
        self.repo_root = Path(repo_root) if repo_root is not None else REPO_ROOT
        self._session_factory = session_factory
        self._lock = threading.Lock()
        self.busy = False
        self.pending_user = ""
        self._inflight_id = ""
        self._inflight_session: Optional[ChatSession] = None
        self._inflight_prompt = ""
        self._tree_cache: Optional[List[dict]] = None
        self.chat_id = ""
        self.sort = "opened"
        self.open_ids: List[str] = []
        self.notes: List[str] = []
        self.file: Optional[Dict[str, Any]] = None
        self._stop = threading.Event()
        self._load_or_create()

    def request_stop(self) -> None:
        self._stop.set()

    def wait_stop(self) -> None:
        self._stop.wait()

    def state(self) -> Dict[str, Any]:
        with self._lock:
            return self._state_locked()

    def send(self, text: str) -> Dict[str, Any]:
        """Run one turn. The caller should paint arm() first so the line shows immediately."""
        if not self._inflight_prompt and not self.busy:
            armed = self.arm(text)
            if not self.busy:
                return armed
        return self.complete()

    def arm(self, text: str) -> Dict[str, Any]:
        with self._lock:
            if self.busy:
                return self._state_locked()
            result = self.session.handle_command(text)
            if result.kind == "empty":
                return self._state_locked()
            if result.kind == "exit":
                self._persist_locked()
                self.request_stop()
                return self._state_locked()
            if result.kind == "status":
                self.notes.append(result.text)
                self._persist_locked()
                return self._state_locked()
            self.busy = True
            self.pending_user = result.text
            self._inflight_id = self.chat_id
            self._inflight_session = self.session
            self._inflight_prompt = result.text
            return self._state_locked()

    def complete(self) -> Dict[str, Any]:
        session = self._inflight_session
        prompt = self._inflight_prompt
        chat_id = self._inflight_id
        err: Optional[BaseException] = None
        try:
            if session is not None and prompt:
                session.ask(prompt)
        except Exception as exc:
            err = exc
        with self._lock:
            self.busy = False
            self.pending_user = ""
            if err is not None and self.chat_id == chat_id:
                self.notes.append(str(err) if str(err) else "Chat failed.")
            if session is not None and chat_id:
                self._save_chat(chat_id, session)
            self._inflight_id = ""
            self._inflight_session = None
            self._inflight_prompt = ""
            return self._state_locked()

    def new_chat(self) -> Dict[str, Any]:
        with self._lock:
            self._persist_active_if_safe()
            self._open_fresh_locked()
            return self._state_locked()

    def select_chat(self, chat_id: str) -> Dict[str, Any]:
        with self._lock:
            if chat_id == self.chat_id or chat_id not in self.open_ids:
                return self._state_locked()
            self._persist_active_if_safe()
            try:
                record = chats.load(chat_id, self.chats_dir)
            except chats.ChatError:
                return self._state_locked()
            self._apply_record(record)
            self._save_windows_locked()
            return self._state_locked()

    def close_chat(self, chat_id: str) -> Dict[str, Any]:
        """Drop a chat from the open list. A transcript with a user line stays on disk."""
        with self._lock:
            if chat_id not in self.open_ids:
                return self._state_locked()
            index = self.open_ids.index(chat_id)
            inflight = bool(self.busy and chat_id == self._inflight_id)
            if chat_id == self.chat_id:
                self._persist_active_if_safe()
            if not inflight and not self._has_user_message(chat_id):
                try:
                    chats.delete(chat_id, self.chats_dir)
                except chats.ChatError:
                    pass
            self.open_ids.pop(index)
            if chat_id == self.chat_id:
                if self.open_ids:
                    nxt = self.open_ids[min(index, len(self.open_ids) - 1)]
                    try:
                        self._apply_record(chats.load(nxt, self.chats_dir))
                    except chats.ChatError:
                        self._open_fresh_locked()
                else:
                    self._open_fresh_locked()
            self._save_windows_locked()
            return self._state_locked()

    def rename_chat(self, chat_id: str, title: str) -> Dict[str, Any]:
        with self._lock:
            cleaned = " ".join(str(title or "").split())
            if not cleaned or chat_id not in self.open_ids:
                return self._state_locked()
            if len(cleaned) > 80:
                cleaned = cleaned[:80].rstrip()
            try:
                record = chats.load(chat_id, self.chats_dir)
            except chats.ChatError:
                return self._state_locked()
            record["title"] = cleaned
            record["title_locked"] = True
            chats.save(record, self.chats_dir)
            return self._state_locked()

    def set_sort(self, mode: str) -> Dict[str, Any]:
        with self._lock:
            if mode not in chats.CHAT_SORTS:
                return self._state_locked()
            self.sort = mode
            self._save_windows_locked()
            return self._state_locked()

    def open_file(self, repo_id: str, rel_path: str) -> Dict[str, Any]:
        with self._lock:
            roots = self._workspace()
            try:
                text = read_workspace_file(roots, repo_id, rel_path)
            except Exception as exc:
                self.file = {
                    "repo": repo_id,
                    "path": rel_path,
                    "text": str(exc),
                    "locked": True,
                }
                return self._state_locked()
            self.file = {
                "repo": repo_id,
                "path": rel_path,
                "text": text,
                "locked": False,
            }
            return self._state_locked()

    def save_file(self, repo_id: str, rel_path: str, text: str) -> Dict[str, Any]:
        with self._lock:
            try:
                write_workspace_file(self._workspace(), repo_id, rel_path, text)
            except Exception as exc:
                self.notes.append(str(exc))
                return self._state_locked()
            self.file = {
                "repo": repo_id,
                "path": rel_path,
                "text": text,
                "locked": False,
            }
            self.notes.append("Saved {0}/{1}".format(repo_id, rel_path))
            return self._state_locked()

    def close_file(self) -> Dict[str, Any]:
        with self._lock:
            self.file = None
            return self._state_locked()

    def open_folder(self, path: str) -> Dict[str, Any]:
        with self._lock:
            try:
                entry = add_existing_root(
                    Path(path), roots_path=self.roots_path, repo_root=self.repo_root
                )
            except WorkspaceError as exc:
                self.notes.append(str(exc))
                return self._state_locked()
            self.notes.append("Added {0}. Tracked files only.".format(entry["id"]))
            self._tree_cache = None
            return self._state_locked()

    def clone(self, url: str, dest: str) -> Dict[str, Any]:
        with self._lock:
            try:
                entry = clone_repo(
                    url,
                    Path(dest),
                    roots_path=self.roots_path,
                    repo_root=self.repo_root,
                )
            except WorkspaceError as exc:
                self.notes.append(str(exc))
                return self._state_locked()
            self.notes.append("Added {0} from clone.".format(entry["id"]))
            self._tree_cache = None
            return self._state_locked()

    def _workspace(self) -> List[dict]:
        return workspace_roots(
            load_allowlist(self.roots_path), repo_root=self.repo_root
        )

    def _tree(self) -> List[dict]:
        if self._tree_cache is not None:
            return self._tree_cache
        out: List[dict] = []
        for root in self._workspace():
            try:
                paths = list_tracked_paths(Path(root["path"]))
            except Exception:
                paths = []
            node = nested_tree(paths)
            out.append(
                {
                    "id": root["id"],
                    "dirs": node.get("dirs") or {},
                    "files": node.get("files") or [],
                }
            )
        self._tree_cache = out
        return out

    def _lines(self) -> List[dict]:
        lines: List[dict] = []
        for note in self.notes:
            lines.append({"kind": "system", "text": note})
        for message in self.session.messages:
            role = message.get("role")
            content = str(message.get("content") or "")
            if role == "user":
                lines.append({"kind": "you", "text": content})
            elif role == "assistant" and not message.get("tool_calls"):
                lines.append({"kind": "gagoo", "text": content})
        if (
            self.pending_user
            and self._inflight_id == self.chat_id
            and not any(
                line["kind"] == "you" and line["text"] == self.pending_user
                for line in lines
            )
        ):
            lines.append({"kind": "you", "text": self.pending_user})
        if self.busy and self._inflight_id == self.chat_id:
            lines.append({"kind": "system", "text": "Waiting on the model…"})
        return lines

    def _state_locked(self) -> Dict[str, Any]:
        listed = []
        try:
            listed = chats.list_chats(self.chats_dir)
        except Exception:
            listed = []
        by_id = {row.get("id") or "": row for row in listed}
        rows = []
        for chat_id in self.open_ids:
            row = by_id.get(chat_id)
            if not row:
                continue
            rows.append(
                {
                    "id": chat_id,
                    "title": row.get("title") or chats.DEFAULT_TITLE,
                    "active": chat_id == self.chat_id,
                    "model": row.get("model") or self.model_name,
                    "created_at": row.get("created_at") or "",
                    "updated_at": row.get("updated_at") or "",
                }
            )
        rows = self._display_rows(rows)
        status = ""
        if hasattr(self.session, "status_line"):
            status = self.session.status_line()
        return {
            "version": __version__,
            "model": self.model_name,
            "status": status,
            "ollama": OLLAMA_HOST,
            "busy": self.busy,
            "sort": self.sort,
            "chats": rows,
            "tree": self._tree(),
            "lines": self._lines(),
            "file": self.file,
        }

    def _system_text(self) -> str:
        for message in self._template.messages:
            if message.get("role") == "system":
                return str(message.get("content") or "")
        return ""

    def _system_only(self) -> List[dict]:
        text = self._system_text()
        if not text:
            return []
        return [{"role": "system", "content": text}]

    def _make_session(
        self,
        messages: Optional[List[dict]] = None,
        web_enabled: Optional[bool] = None,
    ) -> ChatSession:
        if self._session_factory is not None:
            session = self._session_factory()
        else:
            flags = getattr(self._template, "flags", None)
            session = ChatSession(
                client=self._template.client,
                dispatcher=self._template.dispatcher,
                web_enabled=self._template.web_enabled,
                repo_enabled=self._template.repo_enabled,
                mcp_tools=getattr(self._template, "mcp_tools", None),
                system_prompt=self._system_text() or None,
                flags=flags.copy() if flags is not None else None,
            )
        if web_enabled is not None and hasattr(session, "web_enabled"):
            session.web_enabled = web_enabled
            if hasattr(session, "rebuild_tools"):
                session.rebuild_tools()
        if messages is not None:
            session.messages = list(messages)
        return session

    def _show_intro(self) -> None:
        self.notes = [INTRO]
        if self.session.web_enabled:
            self.notes.append(
                "Local model on this machine. Repo search stays here. Web search is on."
            )
        else:
            self.notes.append(
                "Local model on this machine. Repo search stays here. "
                "Web search stays off unless a .gak file sets webSearch: true "
                "or you type /web on."
            )
        self.notes.extend(self.notices)

    def _load_or_create(self) -> None:
        known = {row["id"]: row for row in chats.list_chats(self.chats_dir)}
        state = chats.load_windows(self.chats_dir)
        self.sort = state.get("sort") or "opened"
        if self.sort not in chats.CHAT_SORTS:
            self.sort = "opened"
        opened = [chat_id for chat_id in state["open_ids"] if chat_id in known]
        if not opened:
            opened = [
                row["id"]
                for row in sorted(
                    known.values(),
                    key=lambda row: (
                        row.get("created_at") or row.get("updated_at") or "",
                        row.get("id") or "",
                    ),
                )
            ]
        if not opened:
            self._open_fresh_locked(messages=list(self.session.messages))
            return
        self.open_ids = opened
        active = state["active_id"] if state["active_id"] in opened else opened[-1]
        self._apply_record(known[active])
        self._save_windows_locked()

    def _open_fresh_locked(self, messages: Optional[List[dict]] = None) -> None:
        if messages is None:
            messages = self._system_only()
        self.session = self._make_session(messages=list(messages))
        record = chats.create(
            self.chats_dir,
            model=self.model_name,
            web_enabled=bool(self.session.web_enabled),
            messages=list(self.session.messages),
        )
        self.chat_id = record["id"]
        if record["id"] not in self.open_ids:
            self.open_ids.append(record["id"])
        self._show_intro()
        self._persist_locked()
        self._save_windows_locked()

    def _persist_active_if_safe(self) -> None:
        if not self.chat_id:
            return
        if self.busy and self.chat_id == self._inflight_id:
            return
        self._persist_locked()

    def _has_user_message(self, chat_id: str) -> bool:
        if chat_id == self.chat_id:
            messages = self.session.messages
        else:
            try:
                messages = chats.load(chat_id, self.chats_dir).get("messages") or []
            except chats.ChatError:
                return False
        return any(message.get("role") == "user" for message in messages)

    def _display_rows(self, rows: List[dict]) -> List[dict]:
        if self.sort == "name":
            return sorted(rows, key=lambda row: (str(row.get("title") or "").casefold(), row.get("id") or ""))
        if self.sort == "updated":
            return sorted(
                rows,
                key=lambda row: (row.get("updated_at") or "", row.get("id") or ""),
                reverse=True,
            )
        return rows

    def _save_windows_locked(self) -> None:
        chats.save_windows(
            list(self.open_ids),
            self.chat_id,
            self.chats_dir,
            sort=self.sort,
        )

    def _apply_record(self, record: dict) -> None:
        self.chat_id = record["id"]
        self.session = self._make_session(
            messages=list(record.get("messages") or self._system_only()),
            web_enabled=bool(record.get("web_enabled")),
        )
        has_user = any(m.get("role") == "user" for m in self.session.messages)
        if has_user:
            self.notes = []
        else:
            self._show_intro()

    def _save_chat(self, chat_id: str, session: ChatSession) -> None:
        title = chats.title_from_messages(session.messages)
        locked = False
        created = ""
        try:
            existing = chats.load(chat_id, self.chats_dir)
        except chats.ChatError:
            existing = None
        if existing and existing.get("title_locked"):
            title = str(existing.get("title") or title)
            locked = True
            created = str(existing.get("created_at") or "")
        elif existing:
            created = str(existing.get("created_at") or "")
        chats.save(
            {
                "id": chat_id,
                "title": title,
                "title_locked": locked,
                "created_at": created,
                "model": self.model_name,
                "web_enabled": bool(session.web_enabled),
                "messages": list(session.messages),
            },
            self.chats_dir,
        )

    def _persist_locked(self) -> None:
        if not self.chat_id:
            return
        self._save_chat(self.chat_id, self.session)


