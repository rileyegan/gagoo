"""Run the gagoo terminal UI inside the desktop process, with no terminal on screen."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from paths import OLLAMA_HOST
from session import ChatSession
from tui import GagooApp
from version import __version__


class TuiBridgeError(RuntimeError):
    """The hidden terminal did not start or has already stopped."""


class TuiBridge:
    """Headless GagooApp on a background thread, with a thread-safe chat API."""

    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
        chats_dir: Optional[Path] = None,
        session_factory: Optional[Callable[[], ChatSession]] = None,
    ) -> None:
        self._ready = threading.Event()
        self._dirty = threading.Event()
        self._closing = threading.Event()
        self._stop_lock = threading.Lock()
        self._stop_started = False
        self._on_change: Optional[Callable[[], None]] = None
        self._error: Optional[BaseException] = None
        self._started = False
        self._model = model
        self._last = _blank(model)
        self._app = GagooApp(
            session,
            model,
            notices=list(notices or []),
            chats_dir=chats_dir,
            session_factory=session_factory,
            on_desktop_change=self._emit,
            ready_event=self._ready,
        )
        self._thread = threading.Thread(
            target=self._run,
            name="gagoo-tui",
            daemon=True,
        )
        self._pump = threading.Thread(
            target=self._pump_changes,
            name="gagoo-tui-changes",
            daemon=True,
        )

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._pump.start()
        self._thread.start()
        if not self._ready.wait(20):
            raise TuiBridgeError("The hidden terminal did not start.")
        if self._error is not None:
            raise TuiBridgeError(str(self._error)) from self._error
        if not self._thread.is_alive():
            raise TuiBridgeError("The hidden terminal stopped during startup.")

    def set_on_change(self, callback: Optional[Callable[[], None]]) -> None:
        """Called off the terminal thread after a chat change. Must not block on this bridge."""
        if self._closing.is_set():
            return
        self._on_change = callback
        if callback is not None:
            self._dirty.set()

    def stop(self) -> None:
        with self._stop_lock:
            first = not self._stop_started
            self._stop_started = True
            self._on_change = None
            self._closing.set()
            self._dirty.set()
        if first and self._thread.is_alive():
            try:
                self._app.call_from_thread(self._app.action_quit)
            except Exception:
                try:
                    self._app.call_from_thread(self._app.exit)
                except Exception:
                    pass
        if self._thread.ident is not None:
            self._thread.join(timeout=5)
        if self._pump.ident is not None:
            self._pump.join(timeout=1)

    def chat_snapshot(self) -> Dict[str, object]:
        if self._closing.is_set() or not self._thread.is_alive():
            return dict(self._last)
        try:
            snap = self._app.call_from_thread(self._app.build_desktop_snapshot)
        except Exception:
            return dict(self._last)
        if isinstance(snap, dict):
            self._last = snap
            return snap
        return dict(self._last)

    def submit(self, text: str) -> Dict[str, object]:
        return self._call(self._app.submit_line, text)

    def new_chat(self) -> Dict[str, object]:
        return self._call(self._app.desktop_new_chat)

    def select_chat(self, chat_id: str) -> Dict[str, object]:
        return self._call(self._app.desktop_select, chat_id)

    def close_chat(self, chat_id: str) -> Dict[str, object]:
        return self._call(self._app.desktop_close, chat_id)

    def rename_chat(self, chat_id: str, title: str) -> Dict[str, object]:
        return self._call(self._app.desktop_rename, chat_id, title)

    def set_sort(self, mode: str) -> Dict[str, object]:
        return self._call(self._app.desktop_set_sort, mode)

    def wait_until_idle(self, chat_id: str, timeout: float = 30.0) -> Dict[str, object]:
        import time

        snap = self.chat_snapshot()
        if not chat_id:
            return snap
        deadline = time.monotonic() + timeout
        while chat_id in (snap.get("busy_ids") or []):
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
            snap = self.chat_snapshot()
        return snap

    def _call(self, method: Callable, *args: object) -> Dict[str, object]:
        if self._closing.is_set() or not self._thread.is_alive():
            return dict(self._last)
        try:
            snap = self._app.call_from_thread(method, *args)
        except Exception:
            return dict(self._last)
        if isinstance(snap, dict):
            self._last = snap
            return snap
        return self.chat_snapshot()

    def _emit(self) -> None:
        if self._on_change is None or self._closing.is_set():
            return
        self._dirty.set()

    def _pump_changes(self) -> None:
        while not self._closing.is_set():
            if not self._dirty.wait(0.2):
                continue
            while self._dirty.is_set() and not self._closing.is_set():
                self._dirty.clear()
                callback = self._on_change
                if callback is None:
                    continue
                try:
                    callback()
                except Exception:
                    continue

    def _run(self) -> None:
        try:
            self._app.run(headless=True, mouse=False, size=(100, 40))
        except BaseException as exc:
            self._error = exc
        finally:
            self._ready.set()
            self._closing.set()
            self._dirty.set()


def _blank(model: str) -> Dict[str, object]:
    return {
        "version": __version__,
        "model": model,
        "status": "",
        "ollama": OLLAMA_HOST,
        "busy": False,
        "busy_ids": [],
        "inflight_id": "",
        "sort": "opened",
        "chats": [],
        "open_ids": [],
        "lines": [],
        "active_id": "",
        "quit": False,
    }
