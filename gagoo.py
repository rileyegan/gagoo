"""Desktop window for gagoo: black chrome, dark grey transcript, white text."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, List, Optional

_REEXEC_ENV = "GAGOO_TK_REEXEC"
_TK_MISSING = (
    "This Python has no tkinter. From this repo: .venv/bin/python3 gagoo.py "
    "On Homebrew: brew install python-tk. Or: /usr/bin/python3 gagoo.py"
)


class GuiError(RuntimeError):
    """tkinter is missing or the window could not be opened."""


def current_python_has_tk() -> bool:
    try:
        import tkinter  # noqa: F401
    except ImportError:
        return False
    return True


def tk_python_candidates() -> List[str]:
    """Interpreters that often ship tkinter when Homebrew Python does not."""
    found: List[str] = []
    venv = Path(__file__).resolve().parent / ".venv" / "bin" / "python3"
    if venv.is_file():
        found.append(str(venv))
    mac = Path("/usr/bin/python3")
    if mac.is_file():
        found.append(str(mac))
    return found


def python_has_tk(executable: str) -> bool:
    try:
        result = subprocess.run(
            [executable, "-c", "import tkinter"],
            capture_output=True,
            timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def ensure_tk_python() -> None:
    """Re-run this process with a Python that has tkinter, if needed."""
    if current_python_has_tk():
        return
    if os.environ.get(_REEXEC_ENV):
        return
    current = os.path.realpath(sys.executable)
    script = str(Path(sys.argv[0]).resolve()) if sys.argv else str(Path(__file__).resolve())
    for exe in tk_python_candidates():
        if os.path.realpath(exe) == current:
            continue
        if not python_has_tk(exe):
            continue
        os.environ[_REEXEC_ENV] = "1"
        os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
        os.execv(exe, [exe, script] + sys.argv[1:])


if __name__ == "__main__":
    ensure_tk_python()

from session import ChatSession
from version import __version__

# Same palette as tui.py so the window matches the terminal UI.
SCREEN = "#1a1b26"
HEADER_BG = "#16161e"
HEADER_FG = "#c0caf5"
USER_BG = "#24283b"
ASSISTANT_BG = "#1f2335"
SYSTEM_FG = "#565f89"
PROMPT_BORDER = "#7aa2f7"
PROMPT_BORDER_FOCUS = "#7dcfff"
PLACEHOLDER = "Message gagoo…  (/help for commands)"


def _load_tk():
    try:
        import tkinter as tk
        from tkinter import font as tkfont
    except ImportError as exc:
        raise GuiError(_TK_MISSING) from exc
    return tk, tkfont


class GagooWindow:
    def __init__(
        self,
        session: ChatSession,
        model: str,
        notices: Optional[List[str]] = None,
    ) -> None:
        self.tk, self.tkfont = _load_tk()
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self._busy = False
        self._alive = True
        self._placeholder_on = False
        self._thinking_start: Optional[str] = None
        self._pending: Optional[tuple] = None
        self._pending_lock = threading.Lock()
        os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
        self.root = self.tk.Tk()
        self.root.title("gagoo")
        self.root.configure(bg=SCREEN)
        self.root.minsize(640, 480)
        self.root.geometry("860x640")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build()
        self._show_intro()
        self.root.after(0, self._run_startup)

    def run(self) -> None:
        self.prompt.focus_set()
        self.root.mainloop()

    def close(self) -> None:
        self._alive = False
        try:
            self.root.destroy()
        except self.tk.TclError:
            pass

    def transcript_text(self) -> str:
        return self.transcript.get("1.0", "end-1c")

    def header_text(self) -> str:
        return self.header.get("1.0", "end-1c")

    def status_text(self) -> str:
        return self.status.get("1.0", "end-1c")

    def _build(self) -> None:
        tk = self.tk
        base = self.tkfont.nametofont("TkDefaultFont")
        family = base.cget("family")
        body = self.tkfont.Font(family=family, size=14)
        label = self.tkfont.Font(family=family, size=12, weight="bold")
        small = self.tkfont.Font(family=family, size=12)

        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self.header = self._readout(
            self.root,
            height=1,
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=label,
            padx=14,
            pady=10,
        )
        self.header.grid(row=0, column=0, sticky="ew")
        self.header.insert("1.0", "gagoo {0}   {1}   local".format(__version__, self.model_name))

        pane = tk.Frame(self.root, bg=SCREEN)
        pane.grid(row=1, column=0, sticky="nsew")
        pane.grid_rowconfigure(0, weight=1)
        pane.grid_columnconfigure(0, weight=1)
        self.transcript = tk.Text(
            pane,
            bg=SCREEN,
            fg=HEADER_FG,
            insertbackground=HEADER_FG,
            selectbackground="#3b4261",
            selectforeground=HEADER_FG,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            padx=14,
            pady=12,
            font=body,
            cursor="arrow",
            undo=False,
        )
        scroll = tk.Scrollbar(pane, command=self.transcript.yview)
        self.transcript.configure(yscrollcommand=scroll.set)
        self.transcript.grid(row=0, column=0, sticky="nsew")
        scroll.grid(row=0, column=1, sticky="ns")
        self.transcript.tag_configure(
            "label", foreground=SYSTEM_FG, font=label, spacing1=10
        )
        self.transcript.tag_configure(
            "user",
            foreground=HEADER_FG,
            background=USER_BG,
            font=body,
            lmargin1=8,
            lmargin2=8,
            rmargin=48,
            spacing3=8,
        )
        self.transcript.tag_configure(
            "assistant",
            foreground=HEADER_FG,
            background=ASSISTANT_BG,
            font=body,
            lmargin1=8,
            lmargin2=8,
            rmargin=8,
            spacing3=10,
        )
        self.transcript.tag_configure(
            "system", foreground=SYSTEM_FG, font=small, spacing1=6, spacing3=6
        )
        self.transcript.bind("<Key>", self._readonly_key)

        composer = tk.Frame(self.root, bg=HEADER_BG)
        composer.grid(row=2, column=0, sticky="ew")
        composer.grid_columnconfigure(0, weight=1)
        self.box = tk.Frame(
            composer,
            bg=USER_BG,
            highlightbackground=PROMPT_BORDER,
            highlightcolor=PROMPT_BORDER_FOCUS,
            highlightthickness=2,
            bd=0,
        )
        self.box.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 4))
        self.prompt = tk.Text(
            self.box,
            height=3,
            bg=USER_BG,
            fg=HEADER_FG,
            insertbackground=HEADER_FG,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            padx=10,
            pady=8,
            font=body,
            undo=False,
        )
        self.prompt.pack(fill="x")
        self.prompt.bind("<Return>", self._on_return)
        self.prompt.bind("<Key>", self._on_key)
        self.prompt.bind("<FocusIn>", self._on_focus_in)
        self.prompt.bind("<FocusOut>", self._on_focus_out)
        self.prompt.bind("<Command-q>", lambda _e: self.close())
        self.prompt.bind("<Control-q>", lambda _e: self.close())

        self.status = self._readout(
            composer,
            height=1,
            bg=HEADER_BG,
            fg=SYSTEM_FG,
            font=small,
            padx=12,
            pady=6,
        )
        self.status.grid(row=1, column=0, sticky="ew")
        self.status.insert("1.0", self._status_text())
        self._show_placeholder_if_empty()

    def _readout(self, parent, **kwargs):
        widget = self.tk.Text(
            parent,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="none",
            cursor="arrow",
            undo=False,
            **kwargs
        )
        widget.bind("<Key>", self._readonly_key)
        return widget

    def _readonly_key(self, event: Any) -> Optional[str]:
        key = event.keysym.lower()
        if key in ("c", "a") and event.state & (0x4 | 0x8):
            return None
        if key in ("left", "right", "up", "down", "home", "end", "prior", "next"):
            return None
        return "break"

    def _status_text(self) -> str:
        return "{0}   enter send   /quit exits".format(self.session.status_line())

    def _refresh_status(self) -> None:
        self.status.delete("1.0", "end")
        self.status.insert("1.0", self._status_text())

    def _show_intro(self) -> None:
        if self.session.web_enabled:
            self._append_system(
                "Local model on this machine. Repo search stays here. Web search is on."
            )
        else:
            self._append_system(
                "Local model on this machine. Repo search stays here. "
                "Web search stays off unless a .gak file sets webSearch: true "
                "or you type /web on."
            )
        for notice in self.notices:
            self._append_system(notice)

    def _run_startup(self) -> None:
        if not self._alive or self._busy or not self.session.startup_prompt:
            return
        self._launch_ask(
            self.session.startup_prompt,
            show_user=False,
            preface="Running standing .gak webSearch tasks…",
        )

    def _on_return(self, event: Any) -> str:
        if event.state & 0x1:
            return ""
        self.submit()
        return "break"

    def _on_key(self, event: Any) -> None:
        if not self._placeholder_on:
            return
        if event.keysym in (
            "Shift_L",
            "Shift_R",
            "Control_L",
            "Control_R",
            "Alt_L",
            "Alt_R",
            "Meta_L",
            "Meta_R",
            "Caps_Lock",
            "Tab",
            "Escape",
        ):
            return
        self._hide_placeholder()

    def _on_focus_in(self, _event: Any = None) -> None:
        self.box.configure(highlightbackground=PROMPT_BORDER_FOCUS)

    def _on_focus_out(self, _event: Any = None) -> None:
        self._show_placeholder_if_empty()
        self.box.configure(highlightbackground=PROMPT_BORDER)

    def _prompt_text(self) -> str:
        if self._placeholder_on:
            return ""
        return self.prompt.get("1.0", "end-1c").strip()

    def _show_placeholder_if_empty(self) -> None:
        if self._prompt_text():
            return
        self._placeholder_on = True
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", PLACEHOLDER)
        self.prompt.configure(fg=SYSTEM_FG)

    def _hide_placeholder(self) -> None:
        if not self._placeholder_on:
            return
        self.prompt.delete("1.0", "end")
        self.prompt.configure(fg=HEADER_FG)
        self._placeholder_on = False

    def _clear_prompt(self) -> None:
        self._placeholder_on = False
        self.prompt.delete("1.0", "end")
        self.prompt.configure(fg=HEADER_FG)

    def submit(self, line: Optional[str] = None) -> None:
        if self._busy:
            return
        text = self._prompt_text() if line is None else line.strip()
        if line is None:
            self._clear_prompt()
        result = self.session.handle_command(text)
        if result.kind == "empty":
            return
        if result.kind == "exit":
            self.close()
            return
        if result.kind == "status":
            self._append_system(result.text)
            self._refresh_status()
            return
        self._launch_ask(result.text, show_user=True)

    def _launch_ask(
        self,
        text: str,
        show_user: bool = True,
        preface: Optional[str] = None,
    ) -> None:
        if self._busy:
            return
        if preface:
            self._append_system(preface)
        if show_user:
            self._append_user(text)
        self._set_busy(True)
        self._show_thinking()
        with self._pending_lock:
            self._pending = None
        thread = threading.Thread(target=self._ask_worker, args=(text,), daemon=True)
        thread.start()
        self.root.after(20, self._poll_reply)

    def _ask_worker(self, text: str) -> None:
        reply = None
        err = None
        try:
            reply = self.session.ask(text)
        except Exception as exc:
            err = exc
        with self._pending_lock:
            self._pending = (reply, err)

    def _poll_reply(self) -> None:
        if not self._alive:
            return
        with self._pending_lock:
            pending = self._pending
            if pending is not None:
                self._pending = None
        if pending is not None:
            reply, err = pending
            self._on_reply(reply, err)
            return
        if self._busy:
            self.root.after(20, self._poll_reply)

    def _on_reply(self, reply: Optional[str], err: Optional[BaseException]) -> None:
        self._clear_thinking()
        if err is not None:
            self._append_system(str(err) if str(err) else "Chat failed.")
        else:
            self._append_assistant(reply or "")
        self._set_busy(False)
        self._refresh_status()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if not busy and self._alive:
            self.prompt.focus_set()

    def _append_user(self, text: str) -> None:
        self.transcript.insert("end", "You\n", "label")
        self.transcript.insert("end", text + "\n", "user")
        self.transcript.see("end")

    def _append_assistant(self, text: str) -> None:
        self.transcript.insert("end", "Gagoo\n", "label")
        self.transcript.insert("end", text + "\n", "assistant")
        self.transcript.see("end")

    def _append_system(self, text: str) -> None:
        self.transcript.insert("end", text + "\n", "system")
        self.transcript.see("end")

    def _show_thinking(self) -> None:
        self._thinking_start = self.transcript.index("end-1c")
        self.transcript.insert("end", "Gagoo is thinking…\n", "system")
        self.transcript.see("end")

    def _clear_thinking(self) -> None:
        if self._thinking_start is None:
            return
        self.transcript.delete(self._thinking_start, "end-1c")
        self._thinking_start = None


def run_gui(
    session: ChatSession,
    model: str,
    notices: Optional[List[str]] = None,
) -> int:
    ensure_tk_python()
    try:
        window = GagooWindow(session=session, model=model, notices=notices)
    except GuiError as exc:
        print(exc, file=sys.stderr)
        return 1
    window.run()
    return 0


if __name__ == "__main__":
    ensure_tk_python()
    from chat import main

    extra = [arg for arg in sys.argv[1:] if arg != "--gui"]
    raise SystemExit(main(["--gui"] + extra))
