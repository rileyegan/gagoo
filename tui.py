"""Full-screen terminal UI for gagoo (Claude Code-style transcript + prompt).

Each open chat is an agent window (a tab). A reply keeps running in its
window while another chat is open. Closing a window leaves the transcript
in .chats/ so it can be reopened.

The desktop window runs this same app with no terminal on screen.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.css.query import NoMatches
from textual.screen import ModalScreen
from textual.widgets import Input, OptionList, Static, TabbedContent
from textual.widgets._tabbed_content import TabPane
from textual.widgets.option_list import Option
from textual.worker import Worker, WorkerState

import chats
from ollama_client import DESKTOP_MODEL_UNAVAILABLE
from paths import CHATS_DIR, OLLAMA_HOST
from session import HELP_TEXT, ChatSession
from version import __version__

WINDOW_HELP = (
    "Agent windows:\n"
    "  /new        new chat (ctrl+n)\n"
    "  /close      close this window; history stays (ctrl+w)\n"
    "  /history    reopen a closed chat (ctrl+o)"
)
BUSY_NOTE = (
    "This chat is still replying. ctrl+n opens another chat "
    "and leaves this one running."
)


def _desktop_model_line(text: str) -> str:
    """Keep the terminal command out of the desktop transcript."""
    if (
        "ollama serve" in text
        or text.startswith("Cannot reach Ollama")
        or text.startswith("Ollama is not running")
    ):
        return DESKTOP_MODEL_UNAVAILABLE
    return text
NO_HISTORY = (
    "No closed chats. ctrl+w closes this window and keeps its transcript."
)
TAB_LABEL_MAX = 28


def _pane_id(chat_id: str) -> str:
    return "w-{0}".format(chat_id)


def _has_user(session: ChatSession) -> bool:
    return any(message.get("role") == "user" for message in session.messages)


def _display_rows(rows: List[dict], sort: str) -> List[dict]:
    """Chat list order for the desktop window. Open order stays on disk."""
    if sort == "name":
        return sorted(
            rows,
            key=lambda row: (
                str(row.get("title") or "").casefold(),
                row.get("id") or "",
            ),
        )
    if sort == "updated":
        return sorted(
            rows,
            key=lambda row: (row.get("updated_at") or "", row.get("id") or ""),
            reverse=True,
        )
    return list(rows)


def _intro(web_enabled: bool) -> str:
    if web_enabled:
        return (
            "Local model on this machine. Repo search stays here. "
            "Web search is on."
        )
    return (
        "Local model on this machine. Repo search stays here. "
        "Web search stays off unless a .gak file sets webSearch: true "
        "or you type /web on."
    )


def _system_text(session: ChatSession) -> str:
    for message in session.messages:
        if message.get("role") == "system":
            return str(message.get("content") or "")
    return ""


class AgentWindow(TabPane):
    """One chat: its own session and transcript."""

    def __init__(self, chat_id: str, title: str, session: ChatSession) -> None:
        super().__init__(title, id=_pane_id(chat_id))
        self.chat_id = chat_id
        self.session = session
        self.busy = False
        self.thinking: Optional[Static] = None
        self.draft_title = ""

    def compose(self) -> ComposeResult:
        yield VerticalScroll(classes="transcript")


class HistoryScreen(ModalScreen[Optional[str]]):
    """Pick a closed chat and reopen it as a window."""

    CSS = """
    HistoryScreen {
        align: center middle;
    }

    #history-dialog {
        width: 64;
        height: auto;
        background: #16161e;
        border: round #7aa2f7;
        padding: 1 1;
    }

    #history-title {
        color: #c0caf5;
        text-style: bold;
        margin: 0 0 1 0;
    }

    #history-list {
        height: 12;
        background: #1a1b26;
        color: #c0caf5;
    }

    #history-hint {
        color: #565f89;
        margin: 1 0 0 0;
    }
    """
    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, rows: List[dict]) -> None:
        super().__init__()
        self.rows = rows

    def compose(self) -> ComposeResult:
        with Vertical(id="history-dialog"):
            yield Static("Closed chats", id="history-title")
            yield OptionList(
                *[
                    Option(str(row.get("title") or chats.DEFAULT_TITLE), id=row["id"])
                    for row in self.rows
                ],
                id="history-list",
            )
            yield Static("enter reopen    esc cancel", id="history-hint")

    def on_mount(self) -> None:
        options = self.query_one("#history-list", OptionList)
        if options.option_count:
            options.highlighted = 0
        options.focus()

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        event.stop()
        self.dismiss(event.option_id)

    def action_cancel(self) -> None:
        self.dismiss(None)


class GagooApp(App[int]):
    TITLE = "gagoo"
    CSS = """
    Screen {
        background: #1a1b26;
    }

    #header {
        dock: top;
        height: 3;
        background: #16161e;
        color: #c0caf5;
        content-align: left middle;
        padding: 0 2;
        text-style: bold;
        border-bottom: tall #3b4261;
    }

    #agents {
        height: 1fr;
    }

    #agents ContentSwitcher {
        height: 1fr;
    }

    AgentWindow {
        height: 1fr;
    }

    .transcript {
        height: 1fr;
        padding: 1 1;
        scrollbar-color: #3b4261;
    }

    .message-user {
        background: #24283b;
        border: round #7aa2f7;
        padding: 0 1;
        margin: 0 6 1 1;
        color: #c0caf5;
    }

    .message-assistant {
        background: #1f2335;
        border: round #9ece6a;
        padding: 0 1;
        margin: 0 1 1 1;
        color: #c0caf5;
    }

    .message-system {
        color: #565f89;
        margin: 0 1 1 1;
        padding: 0 1;
    }

    .message-label {
        color: #565f89;
        margin: 0 1 0 1;
        text-style: bold;
    }

    ContentTabs {
        background: #16161e;
        height: 3;
    }

    Tab {
        color: #565f89;
        padding: 0 2;
    }

    Tab.-active {
        color: #c0caf5;
        text-style: bold;
    }

    #composer {
        dock: bottom;
        height: auto;
        background: #16161e;
        padding: 0 1 0 1;
        border-top: tall #3b4261;
    }

    #prompt {
        border: round #7aa2f7;
        background: #24283b;
        color: #c0caf5;
        margin: 1 0 0 0;
    }

    #prompt:focus {
        border: round #7dcfff;
    }

    #status {
        height: 1;
        color: #565f89;
        padding: 0 1;
        margin: 0 0 1 0;
    }
    """
    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit", show=False, priority=True),
        Binding("ctrl+d", "quit", "Quit", show=False, priority=True),
        Binding("ctrl+n", "new_chat", "New", show=False, priority=True),
        Binding("ctrl+w", "close_chat", "Close", show=False, priority=True),
        Binding("ctrl+o", "reopen_chat", "History", show=False, priority=True),
        Binding("ctrl+right", "next_window", "Next", show=False, priority=True),
        Binding("ctrl+left", "prev_window", "Previous", show=False, priority=True),
    ]

    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
        chats_dir: Optional[Path] = None,
        session_factory: Optional[Callable[[], ChatSession]] = None,
        on_desktop_change: Optional[Callable[[], None]] = None,
        ready_event: Optional[threading.Event] = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self.chats_dir = Path(chats_dir) if chats_dir is not None else CHATS_DIR
        self._session_factory = session_factory
        self.on_desktop_change = on_desktop_change
        self._ready_event = ready_event
        self._sort = "opened"
        self._panes: dict = {}
        self._loading = False
        self._notices_pending = True
        self._window_lock: Optional[asyncio.Lock] = None
        self._startup_pane: Optional[AgentWindow] = None

    def compose(self) -> ComposeResult:
        yield Static(self._header_text(), id="header")
        yield TabbedContent(id="agents")
        with Vertical(id="composer"):
            yield Input(
                placeholder="Message gagoo…  (/help for commands)",
                id="prompt",
            )
            yield Static(self._status_text(), id="status")

    async def on_mount(self) -> None:
        try:
            self._window_lock = asyncio.Lock()
            loaded = chats.load_windows(self.chats_dir)
            sort = str(loaded.get("sort") or "opened")
            self._sort = sort if sort in chats.CHAT_SORTS else "opened"
            self.query_one("#prompt", Input).focus()
            async with self._window_lock:
                await self._restore_unlocked()
            self._refresh_status()
            self._refresh_header()
            self._sync_prompt(focus=True)
            if self._startup_pane is not None:
                self.call_after_refresh(self._run_startup)
        finally:
            if self._ready_event is not None:
                self._ready_event.set()

    def _agents(self) -> TabbedContent:
        return self.query_one("#agents", TabbedContent)

    def _active(self) -> Optional[AgentWindow]:
        if not self.is_mounted:
            return None
        try:
            pane = self._agents().active_pane
        except NoMatches:
            return None
        if isinstance(pane, AgentWindow):
            return pane
        return None

    def _make_session(self) -> ChatSession:
        if self._session_factory is not None:
            session = self._session_factory()
        else:
            template = self.session
            session = ChatSession(
                client=template.client,
                dispatcher=template.dispatcher,
                web_enabled=template.web_enabled,
                repo_enabled=template.repo_enabled,
                mcp_tools=list(template.mcp_tools),
                system_prompt=_system_text(template),
                flags=template.flags.copy(),
                crew=getattr(template, "crew", None),
            )
        session.startup_prompt = None
        return session

    async def _restore_unlocked(self) -> None:
        self._loading = True
        try:
            state = chats.load_windows(self.chats_dir)
            restored = []
            for chat_id in state["open_ids"]:
                try:
                    restored.append(chats.load(chat_id, self.chats_dir))
                except chats.ChatError:
                    continue
            if not restored:
                await self._open_new_unlocked(use_given=True)
            else:
                for record in restored:
                    await self._open_record_unlocked(record, activate=False)
                active_id = state["active_id"]
                if active_id not in self._panes:
                    active_id = next(iter(self._panes))
                self._agents().active = self._panes[active_id].id or ""
            await self._ensure_startup_window()
        finally:
            self._loading = False
        self._save_windows()

    async def _ensure_startup_window(self) -> None:
        """Keep a standing startup task out of a chat that already has history."""
        prompt = self.session.startup_prompt
        if not prompt:
            self._startup_pane = None
            return
        host: Optional[AgentWindow] = None
        for pane in self._panes.values():
            if not _has_user(pane.session) and not pane.busy:
                host = pane
                break
        if host is None:
            previous = self._active()
            await self._open_new_unlocked(use_given=False)
            host = self._active()
            if host is None:
                return
            if (
                previous is not None
                and previous is not host
                and previous.chat_id in self._panes
                and _has_user(previous.session)
            ):
                self._agents().active = previous.id or ""
        host.session.startup_prompt = prompt
        self._startup_pane = host

    def _run_startup(self) -> None:
        pane = self._startup_pane or self._active()
        if pane is None or pane.busy or not pane.session.startup_prompt:
            return
        if _has_user(pane.session):
            return
        self._launch_ask(
            pane,
            pane.session.startup_prompt,
            show_user=False,
            preface="Running standing .gak webSearch tasks…",
        )

    async def _open_new_unlocked(self, use_given: bool) -> None:
        if use_given:
            session = self.session
        else:
            session = self._make_session()
        record = chats.create(
            self.chats_dir,
            model=self.model_name,
            web_enabled=session.web_enabled,
            messages=list(session.messages),
        )
        pane = AgentWindow(record["id"], chats.DEFAULT_TITLE, session)
        await self._mount_window(pane, intro=True)

    async def _open_record_unlocked(self, record: dict, activate: bool) -> None:
        chat_id = record["id"]
        if chat_id in self._panes:
            if activate:
                self._agents().active = self._panes[chat_id].id or ""
            return
        session = self._make_session()
        session.web_enabled = bool(record.get("web_enabled"))
        session.rebuild_tools()
        messages = list(record.get("messages") or [])
        if messages:
            session.messages = messages
        title = str(record.get("title") or chats.DEFAULT_TITLE)
        pane = AgentWindow(chat_id, self._short_label(title, False), session)
        await self._mount_window(pane, intro=not _has_user(session), activate=activate)

    async def _mount_window(
        self,
        pane: AgentWindow,
        intro: bool,
        activate: bool = True,
    ) -> None:
        agents = self._agents()
        await agents.add_pane(pane)
        self._panes[pane.chat_id] = pane
        self._fill(pane, intro=intro)
        self._retitle(pane)
        if activate:
            agents.active = pane.id or ""

    def _fill(self, pane: AgentWindow, intro: bool) -> None:
        if intro:
            self._mount_system(pane, _intro(pane.session.web_enabled))
            if self._notices_pending:
                for notice in self.notices:
                    self._mount_system(pane, notice)
                self._notices_pending = False
            return
        for message in pane.session.messages:
            role = message.get("role")
            content = str(message.get("content") or "")
            if role == "user":
                self._mount_user(pane, content)
            elif role == "assistant" and not message.get("tool_calls"):
                self._mount_assistant(pane, content)

    async def action_new_chat(self) -> None:
        if self._window_lock is None:
            self._window_lock = asyncio.Lock()
        async with self._window_lock:
            await self._open_new_unlocked(use_given=False)
            self._save_windows()
            self._sync_prompt(focus=True)
            self._refresh_status()
            self._refresh_header()
            self._notify_desktop()

    async def action_close_chat(self) -> None:
        pane = self._active()
        if pane is None:
            return
        if pane.busy:
            self._mount_system(pane, BUSY_NOTE)
            self._notify_desktop()
            return
        if self._window_lock is None:
            self._window_lock = asyncio.Lock()
        async with self._window_lock:
            await self._close_unlocked(pane)

    async def _close_unlocked(self, pane: AgentWindow) -> None:
        if _has_user(pane.session):
            self._persist(pane)
        else:
            try:
                chats.delete(pane.chat_id, self.chats_dir)
            except chats.ChatError:
                pass
        self._panes.pop(pane.chat_id, None)
        if self._startup_pane is pane:
            self._startup_pane = None
        await self._agents().remove_pane(pane.id or "")
        if not self._panes:
            await self._open_new_unlocked(use_given=False)
        self._save_windows()
        self._sync_prompt(focus=True)
        self._refresh_status()
        self._refresh_header()
        self._notify_desktop()

    def action_reopen_chat(self) -> None:
        rows = self._closed_rows()
        if not rows:
            pane = self._active()
            if pane is not None:
                self._mount_system(pane, NO_HISTORY)
                self._notify_desktop()
            return
        self.push_screen(HistoryScreen(rows), self._on_history_picked)

    def _on_history_picked(self, chat_id: Optional[str]) -> None:
        if not chat_id:
            return
        self.run_worker(
            self._reopen(chat_id),
            name="reopen-{0}".format(chat_id),
            exclusive=False,
            exit_on_error=False,
        )

    async def _reopen(self, chat_id: str) -> None:
        if self._window_lock is None:
            self._window_lock = asyncio.Lock()
        async with self._window_lock:
            if chat_id in self._panes:
                self._agents().active = self._panes[chat_id].id or ""
            else:
                record = chats.load(chat_id, self.chats_dir)
                await self._open_record_unlocked(record, activate=True)
            self._save_windows()
            self._sync_prompt(focus=True)
            self._refresh_status()
            self._refresh_header()
            self._notify_desktop()

    def action_next_window(self) -> None:
        self._cycle(1)

    def action_prev_window(self) -> None:
        self._cycle(-1)

    def _cycle(self, step: int) -> None:
        ids = list(self._panes.keys())
        pane = self._active()
        if pane is None or len(ids) < 2:
            return
        index = ids.index(pane.chat_id)
        nxt = ids[(index + step) % len(ids)]
        self._agents().active = self._panes[nxt].id or ""

    def action_quit(self) -> None:
        for pane in list(self._panes.values()):
            self._persist(pane)
        self._save_windows()
        self.exit(0)

    def _closed_rows(self) -> List[dict]:
        open_ids = set(self._panes)
        rows = []
        for row in chats.list_chats(self.chats_dir):
            if row["id"] in open_ids:
                continue
            if not any(
                message.get("role") == "user" for message in row.get("messages") or []
            ):
                continue
            rows.append(
                {
                    "id": row["id"],
                    "title": row.get("title") or chats.DEFAULT_TITLE,
                }
            )
        return rows

    def _save_windows(self) -> None:
        if self._loading:
            return
        active = self._active()
        chats.save_windows(
            list(self._panes.keys()),
            active.chat_id if active is not None else "",
            self.chats_dir,
            sort=self._sort,
        )

    def _persist(self, pane: AgentWindow) -> None:
        title = self._pane_title(pane)
        chats.save(
            {
                "id": pane.chat_id,
                "title": title,
                "model": self.model_name,
                "web_enabled": pane.session.web_enabled,
                "messages": list(pane.session.messages),
            },
            self.chats_dir,
        )
        self._retitle(pane)
        self._notify_desktop()

    def _pane_title(self, pane: AgentWindow) -> str:
        title = chats.title_from_messages(pane.session.messages)
        if title == chats.DEFAULT_TITLE and pane.draft_title:
            title = chats.title_from_messages(
                [{"role": "user", "content": pane.draft_title}]
            )
        return title

    def _short_label(self, title: str, busy: bool) -> str:
        label = title.strip() or chats.DEFAULT_TITLE
        if len(label) > TAB_LABEL_MAX:
            label = label[: TAB_LABEL_MAX - 1].rstrip() + "…"
        if busy:
            return "… {0}".format(label)
        return label

    def _retitle(self, pane: AgentWindow) -> None:
        if not self.is_mounted or not pane.id:
            return
        try:
            self._agents().get_tab(pane.id).label = self._short_label(
                self._pane_title(pane), pane.busy
            )
        except NoMatches:
            return
        self._refresh_header()

    def _header_text(self, title: str = "") -> str:
        extra = "   {0}".format(title) if title else ""
        return "gagoo {0}   {1}   local{2}".format(__version__, self.model_name, extra)

    def _refresh_header(self) -> None:
        title = ""
        pane = self._active()
        if pane is not None:
            title = self._pane_title(pane)
        try:
            self.query_one("#header", Static).update(self._header_text(title))
        except NoMatches:
            return

    def _status_text(self) -> str:
        session = self.session
        pane = self._active()
        if pane is not None:
            session = pane.session
        return (
            "ctrl+n new  ·  ctrl+w close  ·  ctrl+o history  ·  {0}"
        ).format(session.status_line())

    def _refresh_status(self) -> None:
        try:
            self.query_one("#status", Static).update(self._status_text())
        except NoMatches:
            return

    def _transcript(self, pane: AgentWindow) -> VerticalScroll:
        return pane.query_one(VerticalScroll)

    def _mount_user(self, pane: AgentWindow, text: str) -> None:
        trans = self._transcript(pane)
        trans.mount(Static("You", classes="message-label", markup=False))
        trans.mount(Static(text, classes="message-user", markup=False))
        trans.scroll_end(animate=False)

    def _mount_assistant(self, pane: AgentWindow, text: str) -> None:
        trans = self._transcript(pane)
        trans.mount(Static("Gagoo", classes="message-label", markup=False))
        trans.mount(Static(text, classes="message-assistant", markup=False))
        trans.scroll_end(animate=False)

    def _mount_system(self, pane: AgentWindow, text: str) -> None:
        trans = self._transcript(pane)
        trans.mount(Static(text, classes="message-system", markup=False))
        trans.scroll_end(animate=False)

    def on_tabbed_content_tab_activated(
        self, event: TabbedContent.TabActivated
    ) -> None:
        if event.tabbed_content.id != "agents" or self._loading:
            return
        self._save_windows()
        self._sync_prompt(focus=True)
        self._refresh_status()
        self._refresh_header()
        self._notify_desktop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        pane = self._active()
        if pane is None or pane.busy:
            return
        line = event.value.strip()
        event.input.value = ""
        self.run_worker(
            self.apply_input_line(line),
            name="input-line",
            group="input-line",
            exclusive=False,
            exit_on_error=False,
        )

    async def apply_input_line(self, line: str) -> str:
        """Handle one prompt line. Used by the terminal and the desktop bridge."""
        pane = self._active()
        if pane is None or pane.busy:
            return "empty"
        text = line.strip()
        if text == "/new":
            await self.action_new_chat()
            return "status"
        if text == "/close":
            await self.action_close_chat()
            return "status"
        if text in ("/history", "/open"):
            self.action_reopen_chat()
            return "status"
        result = pane.session.handle_command(text)
        if result.kind == "empty":
            return "empty"
        if result.kind == "exit":
            return "exit"
        if result.kind == "status":
            shown = result.text
            if text in ("/help", "/?"):
                shown = shown + "\n" + WINDOW_HELP
            self._mount_system(pane, shown)
            self._refresh_status()
            self._persist(pane)
            return "status"
        self._launch_ask(pane, result.text, show_user=True)
        return "prompt"

    async def desktop_new_chat(self) -> Dict[str, object]:
        await self.action_new_chat()
        return self.build_desktop_snapshot()

    async def desktop_select(self, chat_id: str) -> Dict[str, object]:
        pane = self._panes.get(chat_id)
        if pane is None or self._active() is pane:
            return self.build_desktop_snapshot()
        if self._window_lock is None:
            self._window_lock = asyncio.Lock()
        async with self._window_lock:
            self._agents().active = pane.id or ""
            self._save_windows()
            self._sync_prompt(focus=True)
            self._refresh_status()
            self._refresh_header()
        self._notify_desktop()
        return self.build_desktop_snapshot()

    async def desktop_close(self, chat_id: str) -> Dict[str, object]:
        pane = self._panes.get(chat_id)
        if pane is None:
            return self.build_desktop_snapshot()
        if pane.busy:
            self._mount_system(pane, BUSY_NOTE)
            self._notify_desktop()
            return self.build_desktop_snapshot()
        if self._window_lock is None:
            self._window_lock = asyncio.Lock()
        async with self._window_lock:
            await self._close_unlocked(pane)
        return self.build_desktop_snapshot()

    def desktop_rename(self, chat_id: str, title: str) -> Dict[str, object]:
        cleaned = " ".join(str(title or "").split())
        if not cleaned or chat_id not in self._panes:
            return self.build_desktop_snapshot()
        if len(cleaned) > 80:
            cleaned = cleaned[:80].rstrip()
        try:
            record = chats.load(chat_id, self.chats_dir)
        except chats.ChatError:
            return self.build_desktop_snapshot()
        record["title"] = cleaned
        record["title_locked"] = True
        chats.save(record, self.chats_dir)
        self._notify_desktop()
        return self.build_desktop_snapshot()

    def desktop_set_sort(self, mode: str) -> Dict[str, object]:
        if mode not in chats.CHAT_SORTS:
            return self.build_desktop_snapshot()
        self._sort = mode
        self._save_windows()
        self._notify_desktop()
        return self.build_desktop_snapshot()

    async def submit_line(self, line: str) -> Dict[str, object]:
        kind = await self.apply_input_line(line)
        snap = self.build_desktop_snapshot()
        if kind == "exit":
            snap = dict(snap)
            snap["quit"] = True
            self.call_later(self.action_quit)
        return snap

    def build_desktop_snapshot(self) -> Dict[str, object]:
        """Chat state for the Qt window. Transcript text comes from this app."""
        pane = self._active()
        active_id = pane.chat_id if pane is not None else ""
        lines = self._pane_lines(pane) if pane is not None else []
        listed: Dict[str, dict] = {}
        try:
            listed = {
                str(row.get("id") or ""): row for row in chats.list_chats(self.chats_dir)
            }
        except Exception:
            listed = {}
        rows = []
        open_ids: List[str] = []
        busy_ids: List[str] = []
        for chat_id, item in self._panes.items():
            open_ids.append(chat_id)
            if item.busy:
                busy_ids.append(chat_id)
            row = listed.get(chat_id) or {}
            title = str(row.get("title") or self._pane_title(item))
            rows.append(
                {
                    "id": chat_id,
                    "title": title,
                    "active": chat_id == active_id,
                    "model": row.get("model") or self.model_name,
                    "created_at": row.get("created_at") or "",
                    "updated_at": row.get("updated_at") or "",
                }
            )
        status = ""
        if pane is not None:
            status = pane.session.status_line()
        elif hasattr(self.session, "status_line"):
            status = self.session.status_line()
        sort = self._sort if self._sort in chats.CHAT_SORTS else "opened"
        if pane is not None and pane.busy:
            inflight = pane.chat_id
        elif busy_ids:
            inflight = busy_ids[0]
        else:
            inflight = ""
        return {
            "version": __version__,
            "model": self.model_name,
            "status": status,
            "ollama": OLLAMA_HOST,
            "busy": bool(pane is not None and pane.busy),
            "busy_ids": busy_ids,
            "inflight_id": inflight,
            "sort": sort,
            "chats": _display_rows(rows, sort),
            "open_ids": open_ids,
            "lines": lines,
            "active_id": active_id,
            "quit": False,
        }

    def _pane_lines(self, pane: AgentWindow) -> List[dict]:
        try:
            children = list(self._transcript(pane).children)
        except NoMatches:
            return []
        lines = []
        for child in children:
            classes = child.classes
            if "message-label" in classes:
                continue
            text = str(getattr(child, "content", "") or "")
            if "message-user" in classes:
                kind = "you"
            elif "message-assistant" in classes:
                kind = "gagoo"
            elif "message-system" in classes:
                kind = "system"
                if text == "Gagoo is thinking…":
                    text = "Waiting on the model…"
                elif self.on_desktop_change is not None:
                    text = _desktop_model_line(text)
            else:
                continue
            lines.append({"kind": kind, "text": text})
        return lines

    def _notify_desktop(self) -> None:
        callback = self.on_desktop_change
        if callback is None:
            return
        try:
            callback()
        except Exception:
            return

    def _sync_prompt(self, focus: bool = False) -> None:
        try:
            prompt = self.query_one("#prompt", Input)
        except NoMatches:
            return
        pane = self._active()
        busy = pane is not None and pane.busy
        was_disabled = bool(prompt.disabled)
        prompt.disabled = busy
        if not busy and (focus or was_disabled):
            prompt.focus()

    def _launch_ask(
        self,
        pane: AgentWindow,
        text: str,
        show_user: bool = True,
        preface: Optional[str] = None,
    ) -> None:
        if pane.busy:
            return
        if preface:
            self._mount_system(pane, preface)
        if show_user:
            self._mount_user(pane, text)
            pane.draft_title = text
        pane.busy = True
        self._retitle(pane)
        self._sync_prompt()
        thinking = Static(
            "Gagoo is thinking…",
            classes="message-system",
            markup=False,
        )
        pane.thinking = thinking
        self._transcript(pane).mount(thinking)
        self._transcript(pane).scroll_end(animate=False)
        self._notify_desktop()
        chat_id = pane.chat_id

        def work(cid: str = chat_id, body: str = text) -> str:
            return self._panes[cid].session.ask(body)

        self.run_worker(
            work,
            thread=True,
            exclusive=True,
            group="ask-{0}".format(chat_id),
            name="ask-{0}".format(chat_id),
            exit_on_error=False,
        )

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        name = event.worker.name
        if not name.startswith("ask-"):
            return
        if event.state not in (WorkerState.SUCCESS, WorkerState.ERROR):
            return
        chat_id = name[len("ask-") :]
        pane = self._panes.get(chat_id)
        if pane is None:
            return
        thinking = pane.thinking
        pane.thinking = None
        if thinking is not None:
            thinking.remove()
        if event.state == WorkerState.SUCCESS:
            self._mount_assistant(pane, event.worker.result or "")
        else:
            err = event.worker.error
            self._mount_system(pane, str(err) if err else "Chat failed.")
        pane.busy = False
        pane.draft_title = ""
        self._persist(pane)
        self._sync_prompt()
        self._refresh_status()
        self._notify_desktop()


def run_tui(
    session: ChatSession,
    model: str,
    notices: Optional[List[str]] = None,
    session_factory: Optional[Callable[[], ChatSession]] = None,
    chats_dir: Optional[Path] = None,
) -> int:
    app = GagooApp(
        session=session,
        model=model,
        notices=notices,
        chats_dir=chats_dir,
        session_factory=session_factory,
    )
    result = app.run()
    return 0 if result is None else int(result)
