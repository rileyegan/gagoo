"""Desktop app state: the file tree, the editor, and chats from the hidden terminal.

The window itself is Qt (desktop_qt.py). Chat tabs, replies, and startup
tasks run in the same Textual app as `chat.py`, with no terminal on screen.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from paths import CHATS_DIR, REPO_ROOT, ROOTS_PATH
from session import ChatSession
from tui_bridge import TuiBridge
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


class DesktopHub:
    """File tree and editor for the desktop window. Chat state comes from TuiBridge."""

    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
        chats_dir: Optional[Path] = None,
        roots_path: Optional[Path] = None,
        repo_root: Optional[Path] = None,
        session_factory: Optional[Callable[[], ChatSession]] = None,
        bridge: Optional[TuiBridge] = None,
    ) -> None:
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self.chats_dir = Path(chats_dir) if chats_dir is not None else CHATS_DIR
        self.roots_path = Path(roots_path) if roots_path is not None else ROOTS_PATH
        self.repo_root = Path(repo_root) if repo_root is not None else REPO_ROOT
        self._tree_cache: Optional[List[dict]] = None
        self.chat_id = ""
        self.sort = "opened"
        self.open_ids: List[str] = []
        self.notes: List[str] = []
        self.file: Optional[Dict[str, Any]] = None
        self.busy = False
        self._inflight_id = ""
        self._stop = threading.Event()
        self._bridge = bridge if bridge is not None else TuiBridge(
            session,
            model,
            notices=self.notices,
            chats_dir=self.chats_dir,
            session_factory=session_factory,
        )
        self._bridge.start()
        self._adopt(self._bridge.chat_snapshot())

    def set_on_change(self, callback: Optional[Callable[[], None]]) -> None:
        self._bridge.set_on_change(callback)

    def request_stop(self) -> None:
        self._bridge.stop()
        self._stop.set()

    def wait_stop(self) -> None:
        self._stop.wait()

    def state(self) -> Dict[str, Any]:
        return self._adopt(self._bridge.chat_snapshot())

    def send(self, text: str) -> Dict[str, Any]:
        """Run one turn. Paint arm() first so the line shows before the reply."""
        armed = self.arm(text)
        if self._inflight_id:
            return self.complete()
        return armed

    def arm(self, text: str) -> Dict[str, Any]:
        snap = self._bridge.submit(text)
        if snap.get("busy"):
            self._inflight_id = str(snap.get("active_id") or "")
        else:
            self._inflight_id = ""
        state = self._adopt(snap)
        if snap.get("quit"):
            self.request_stop()
        return state

    def complete(self) -> Dict[str, Any]:
        snap = self._bridge.wait_until_idle(self._inflight_id)
        self._inflight_id = ""
        return self._adopt(snap)

    def new_chat(self) -> Dict[str, Any]:
        return self._adopt(self._bridge.new_chat())

    def select_chat(self, chat_id: str) -> Dict[str, Any]:
        return self._adopt(self._bridge.select_chat(chat_id))

    def close_chat(self, chat_id: str) -> Dict[str, Any]:
        return self._adopt(self._bridge.close_chat(chat_id))

    def rename_chat(self, chat_id: str, title: str) -> Dict[str, Any]:
        return self._adopt(self._bridge.rename_chat(chat_id, title))

    def set_sort(self, mode: str) -> Dict[str, Any]:
        return self._adopt(self._bridge.set_sort(mode))

    def open_file(self, repo_id: str, rel_path: str) -> Dict[str, Any]:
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
            return self.state()
        self.file = {
            "repo": repo_id,
            "path": rel_path,
            "text": text,
            "locked": False,
        }
        return self.state()

    def save_file(self, repo_id: str, rel_path: str, text: str) -> Dict[str, Any]:
        try:
            write_workspace_file(self._workspace(), repo_id, rel_path, text)
        except Exception as exc:
            self.notes.append(str(exc))
            return self.state()
        self.file = {
            "repo": repo_id,
            "path": rel_path,
            "text": text,
            "locked": False,
        }
        self.notes.append("Saved {0}/{1}".format(repo_id, rel_path))
        return self.state()

    def close_file(self) -> Dict[str, Any]:
        self.file = None
        return self.state()

    def open_folder(self, path: str) -> Dict[str, Any]:
        try:
            entry = add_existing_root(
                Path(path), roots_path=self.roots_path, repo_root=self.repo_root
            )
        except WorkspaceError as exc:
            self.notes.append(str(exc))
            return self.state()
        self.notes.append("Added {0}. Tracked files only.".format(entry["id"]))
        self._tree_cache = None
        return self.state()

    def clone(self, url: str, dest: str) -> Dict[str, Any]:
        try:
            entry = clone_repo(
                url,
                Path(dest),
                roots_path=self.roots_path,
                repo_root=self.repo_root,
            )
        except WorkspaceError as exc:
            self.notes.append(str(exc))
            return self.state()
        self.notes.append("Added {0} from clone.".format(entry["id"]))
        self._tree_cache = None
        return self.state()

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

    def _adopt(self, snap: Dict[str, Any]) -> Dict[str, Any]:
        lines = [{"kind": "system", "text": note} for note in self.notes]
        lines.extend(list(snap.get("lines") or []))
        self.chat_id = str(snap.get("active_id") or "")
        self.open_ids = [str(item) for item in (snap.get("open_ids") or [])]
        self.sort = str(snap.get("sort") or "opened")
        self.busy = bool(snap.get("busy"))
        merged = dict(snap)
        merged["lines"] = lines
        merged["tree"] = self._tree()
        merged["file"] = self.file
        return merged
