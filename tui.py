"""Full-screen terminal UI for gagoo (Claude Code-style transcript + prompt)."""

from __future__ import annotations

from typing import List, Optional

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Vertical, VerticalScroll
from textual.widgets import Input, Static
from textual.worker import Worker, WorkerState
from textual import work

from session import ChatSession
from version import __version__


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

    #transcript {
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
        Binding("ctrl+c", "quit", "Quit", show=True, priority=True),
        Binding("ctrl+d", "quit", "Quit", show=False, priority=True),
    ]

    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self._busy = False
        self._thinking: Optional[Static] = None

    def compose(self) -> ComposeResult:
        yield Static(self._header_text(), id="header")
        yield VerticalScroll(id="transcript")
        with Vertical(id="composer"):
            yield Input(
                placeholder="Message gagoo…  (/help for commands)",
                id="prompt",
            )
            yield Static(self._status_text(), id="status")

    def on_mount(self) -> None:
        self.query_one("#prompt", Input).focus()
        if self.session.web_enabled:
            self._mount_system(
                "Local model on this machine. Repo search stays here. "
                "Web search is on."
            )
        else:
            self._mount_system(
                "Local model on this machine. Repo search stays here. "
                "Web search stays off unless a .gak file sets webSearch: true "
                "or you type /web on."
            )
        for notice in self.notices:
            self._mount_system(notice)
        self._refresh_status()
        if self.session.startup_prompt:
            self.call_after_refresh(self._run_startup)

    def _run_startup(self) -> None:
        if self._busy or not self.session.startup_prompt:
            return
        self._launch_ask(
            self.session.startup_prompt,
            show_user=False,
            preface="Running standing .gak webSearch tasks…",
        )

    def _launch_ask(
        self,
        text: str,
        show_user: bool = True,
        preface: Optional[str] = None,
    ) -> None:
        if self._busy:
            return
        if preface:
            self._mount_system(preface)
        if show_user:
            self._mount_user(text)
        self._set_busy(True)
        self._thinking = Static(
            "Gagoo is thinking…",
            classes="message-system",
            markup=False,
        )
        self._transcript().mount(self._thinking)
        self._transcript().scroll_end(animate=False)
        self.fetch_reply(text)

    def _header_text(self) -> str:
        return "gagoo {0}   {1}   local".format(__version__, self.model_name)

    def _status_text(self) -> str:
        return "{0}   enter send   ctrl+c quit".format(self.session.status_line())

    def _refresh_status(self) -> None:
        self.query_one("#status", Static).update(self._status_text())

    def _transcript(self) -> VerticalScroll:
        return self.query_one("#transcript", VerticalScroll)

    def _mount_user(self, text: str) -> None:
        trans = self._transcript()
        trans.mount(Static("You", classes="message-label", markup=False))
        trans.mount(Static(text, classes="message-user", markup=False))
        trans.scroll_end(animate=False)

    def _mount_assistant(self, text: str) -> None:
        trans = self._transcript()
        trans.mount(Static("Gagoo", classes="message-label", markup=False))
        trans.mount(Static(text, classes="message-assistant", markup=False))
        trans.scroll_end(animate=False)

    def _mount_system(self, text: str) -> None:
        self._transcript().mount(Static(text, classes="message-system", markup=False))
        self._transcript().scroll_end(animate=False)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        if self._busy:
            return
        line = event.value.strip()
        event.input.value = ""
        result = self.session.handle_command(line)
        if result.kind == "empty":
            return
        if result.kind == "exit":
            self.exit(0)
            return
        if result.kind == "status":
            self._mount_system(result.text)
            self._refresh_status()
            return
        self._mount_user(result.text)
        self._launch_ask(result.text, show_user=False)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        prompt = self.query_one("#prompt", Input)
        prompt.disabled = busy
        if not busy:
            prompt.focus()

    @work(thread=True, exclusive=True, name="fetch_reply", exit_on_error=False)
    def fetch_reply(self, text: str) -> str:
        return self.session.ask(text)

    def on_worker_state_changed(self, event: Worker.StateChanged) -> None:
        if event.worker.name != "fetch_reply":
            return
        if event.state not in (WorkerState.SUCCESS, WorkerState.ERROR):
            return
        if self._thinking is not None:
            self._thinking.remove()
            self._thinking = None
        if event.state == WorkerState.SUCCESS:
            self._mount_assistant(event.worker.result or "")
        else:
            err = event.worker.error
            self._mount_system(str(err) if err else "Chat failed.")
        self._set_busy(False)
        self._refresh_status()


def run_tui(
    session: ChatSession,
    model: str,
    notices: Optional[List[str]] = None,
) -> int:
    app = GagooApp(session=session, model=model, notices=notices)
    result = app.run()
    return 0 if result is None else int(result)
