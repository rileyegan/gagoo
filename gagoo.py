"""Desktop IDE for gagoo: file tree on the left, agent terminal on the right."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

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
    script = os.path.realpath(sys.argv[0] if sys.argv else __file__)
    for exe in tk_python_candidates():
        if os.path.realpath(exe) == current:
            continue
        if not python_has_tk(exe):
            continue
        os.environ[_REEXEC_ENV] = "1"
        os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
        os.execv(exe, [exe, script] + sys.argv[1:])


if __name__ == "__main__" and not getattr(sys, "frozen", False):
    ensure_tk_python()

import chats
from paths import CHATS_DIR, OLLAMA_HOST, REPO_ROOT, ROOTS_PATH
from session import HELP_TEXT, ChatSession
from version import __version__
from workspace import (
    WorkspaceError,
    add_existing_root,
    clone_name_from_url,
    clone_repo,
    file_open_kind,
    list_tracked_paths,
    load_allowlist,
    nested_tree,
    read_workspace_file,
    workspace_roots,
    write_workspace_file,
)

# Bluey party palette. Text stays navy on cream, sky, or peach.
# macOS Tk 8.5 draws text in black, so a dark background hides it.
# https://www.color-hex.com/color-palette/98219
NAVY = "#30598a"
SKY = "#72bfed"
CREAM = "#e4dcbd"
PEACH = "#f1b873"
ORANGE = "#e27a37"
SCREEN = CREAM
HEADER_BG = SKY
HEADER_FG = NAVY
USER_BG = PEACH
SYSTEM_FG = ORANGE
PROMPT_BORDER = ORANGE
PROMPT_BORDER_FOCUS = NAVY
PLACEHOLDER = "Message gagoo…  (/help for commands)"
EDITOR_HINT = "Click a file in the tree to edit it here."
TERMINAL_HINT = (
    "Type in the terminal and press Return. "
    "The model is Ollama at {0}. "
    "This window does not start the phone server "
    "(that is a separate python3 chat.py --serve)."
).format(OLLAMA_HOST)
CLONE_NOTICE = (
    "This contacts the git remote. The URL leaves this machine. "
    "The clone is not copied into the gagoo repo."
)


def _prefer_light_appearance() -> None:
    """Use light Aqua so Tk does not paint black text on a dark window."""
    if sys.platform != "darwin":
        return
    try:
        from AppKit import NSAppearance, NSApplication
    except ImportError:
        return
    NSApplication.sharedApplication().setAppearance_(
        NSAppearance.appearanceNamed_("NSAppearanceNameAqua")
    )


def _load_tk():
    try:
        import tkinter as tk
        from tkinter import filedialog, font as tkfont
        from tkinter import ttk
    except ImportError as exc:
        raise GuiError(_TK_MISSING) from exc
    return tk, tkfont, ttk, filedialog


class GagooWindow:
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
        self.tk, self.tkfont, self.ttk, self.filedialog = _load_tk()
        self._template = session
        self.session = session
        self.model_name = model
        self.notices = list(notices or [])
        self.chats_dir = Path(chats_dir) if chats_dir is not None else CHATS_DIR
        self.roots_path = Path(roots_path) if roots_path is not None else ROOTS_PATH
        self.repo_root = Path(repo_root) if repo_root is not None else REPO_ROOT
        self._session_factory = session_factory
        self._busy = False
        self._alive = True
        self._placeholder_on = False
        self._pending: Optional[tuple] = None
        self._pending_lock = threading.Lock()
        self._items: List[Tuple[str, str]] = []
        self._thinking = False
        self._chat_id = ""
        self._file: Optional[Tuple[str, str]] = None
        self._editor_orig = ""
        self._editor_locked = True
        self._dirty = False
        os.environ.setdefault("TK_SILENCE_DEPRECATION", "1")
        _prefer_light_appearance()
        self.root = self.tk.Tk()
        self.root.title("gagoo")
        self.root.configure(bg=SCREEN)
        self.root.minsize(900, 520)
        self.root.geometry("1100x700")
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._build_fonts()
        self._build()
        self._load_or_create_chat()
        self.root.after(0, self._run_startup)

    def run(self) -> None:
        self.prompt.focus_set()
        self.root.mainloop()

    def close(self) -> None:
        self._alive = False
        self._persist_chat()
        try:
            self.root.destroy()
        except self.tk.TclError:
            pass

    def transcript_text(self) -> str:
        parts: List[str] = []
        for kind, text in self._items:
            if kind == "question":
                parts.append("QUESTION")
                parts.append(text)
            elif kind == "answer":
                parts.append("ANSWER")
                parts.append(text)
            else:
                parts.append(text)
        return "\n".join(parts)

    def header_text(self) -> str:
        return self.header.get("1.0", "end-1c")

    def status_text(self) -> str:
        return self.status.get("1.0", "end-1c")

    def tree_item_texts(self) -> List[str]:
        return [self.tree.item(iid, "text") for iid in self._all_tree_iids()]

    def _build_fonts(self) -> None:
        base = self.tkfont.nametofont("TkDefaultFont")
        family = base.cget("family")
        self._body_font = self.tkfont.Font(family=family, size=14)
        self._label_font = self.tkfont.Font(family=family, size=12, weight="bold")
        self._small_font = self.tkfont.Font(family=family, size=12)
        mono = "Menlo"
        try:
            if mono not in self.tkfont.families():
                mono = "Courier"
        except self.tk.TclError:
            mono = "Courier"
        self._mono_font = self.tkfont.Font(family=mono, size=13)

    def _build(self) -> None:
        tk = self.tk
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)
        self._build_menu()
        self.header = self._readout(
            self.root,
            height=1,
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=self._label_font,
            padx=14,
            pady=10,
        )
        self.header.grid(row=0, column=0, sticky="ew")
        self._refresh_header()

        body = tk.Frame(self.root, bg=SCREEN)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, minsize=280, weight=0)
        body.grid_columnconfigure(1, weight=1)
        sidebar = tk.Frame(body, bg=HEADER_BG)
        main = tk.Frame(body, bg=SCREEN)
        sidebar.grid(row=0, column=0, sticky="nsew")
        main.grid(row=0, column=1, sticky="nsew")
        self._build_sidebar(sidebar)
        self._build_main(main)

        self.status = self._readout(
            self.root,
            height=1,
            bg=PEACH,
            fg=NAVY,
            font=self._small_font,
            padx=12,
            pady=6,
        )
        self.status.grid(row=2, column=0, sticky="ew")
        self._refresh_status()
        self.root.bind("<Command-s>", self._on_save_key)
        self.root.bind("<Control-s>", self._on_save_key)
        self.root.bind("<Command-n>", lambda _e: self.new_chat())
        self.root.bind("<Control-n>", lambda _e: self.new_chat())
        self.root.bind("<Shift-Command-c>", lambda _e: self.open_clone_dialog())
        self.root.bind("<Control-Shift-c>", lambda _e: self.open_clone_dialog())

    def _build_menu(self) -> None:
        menubar = self.tk.Menu(self.root)
        file_menu = self.tk.Menu(menubar, tearoff=0)
        file_menu.add_command(
            label="Clone repository…",
            command=self.open_clone_dialog,
            accelerator="Cmd-Shift-C",
        )
        file_menu.add_command(
            label="Open existing checkout…",
            command=self.open_existing_dialog,
        )
        file_menu.add_separator()
        file_menu.add_command(
            label="Save",
            command=self.save_editor,
            accelerator="Cmd-S",
        )
        file_menu.add_separator()
        file_menu.add_command(label="Quit", command=self.close, accelerator="Cmd-Q")
        menubar.add_cascade(label="File", menu=file_menu)
        chat_menu = self.tk.Menu(menubar, tearoff=0)
        chat_menu.add_command(
            label="New Chat",
            command=self.new_chat,
            accelerator="Cmd-N",
        )
        menubar.add_cascade(label="Chat", menu=chat_menu)
        help_menu = self.tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="Commands…", command=self._show_help)
        menubar.add_cascade(label="Help", menu=help_menu)
        self.root.config(menu=menubar)
        self.file_menu = file_menu

    def _section_label(self, parent, text: str):
        return self.tk.Label(
            parent,
            text=text,
            bg=HEADER_BG,
            fg=HEADER_FG,
            font=self._label_font,
            anchor="w",
        )

    def _build_sidebar(self, parent) -> None:
        tk = self.tk
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(4, weight=1)
        self.new_chat_btn = tk.Button(
            parent,
            text="New Chat",
            command=self.new_chat,
            highlightbackground=HEADER_BG,
        )
        self.new_chat_btn.grid(row=0, column=0, columnspan=2, sticky="ew", padx=8, pady=(8, 4))
        self._section_label(parent, "CHATS").grid(
            row=1, column=0, sticky="ew", padx=10, pady=(4, 2)
        )
        self.chat_list = tk.Listbox(
            parent,
            bg=CREAM,
            fg=NAVY,
            selectbackground=PEACH,
            selectforeground=NAVY,
            relief="flat",
            highlightthickness=0,
            height=6,
            font=self._small_font,
            exportselection=False,
            activestyle="none",
        )
        self.chat_list.grid(row=2, column=0, columnspan=2, sticky="ew", padx=8)
        self.chat_list.bind("<<ListboxSelect>>", self._on_chat_select)
        self._section_label(parent, "FILES").grid(
            row=3, column=0, sticky="ew", padx=10, pady=(10, 2)
        )
        self._style_tree()
        self.tree = self.ttk.Treeview(parent, show="tree", selectmode="browse")
        scroll = tk.Scrollbar(parent, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.grid(row=4, column=0, sticky="nsew", padx=(4, 0))
        scroll.grid(row=4, column=1, sticky="ns")
        self.tree.bind("<<TreeviewSelect>>", self._on_tree_select)
        buttons = tk.Frame(parent, bg=HEADER_BG)
        buttons.grid(row=5, column=0, columnspan=2, sticky="ew", padx=8, pady=8)
        tk.Button(
            buttons,
            text="Clone repo…",
            command=self.open_clone_dialog,
            highlightbackground=HEADER_BG,
        ).pack(fill="x", pady=(0, 4))
        tk.Button(
            buttons,
            text="Open existing…",
            command=self.open_existing_dialog,
            highlightbackground=HEADER_BG,
        ).pack(fill="x")
        self.refresh_tree()

    def _style_tree(self) -> None:
        try:
            style = self.ttk.Style()
            if "clam" in style.theme_names():
                style.theme_use("clam")
            style.configure(
                "Treeview",
                background=CREAM,
                fieldbackground=CREAM,
                foreground=NAVY,
                borderwidth=0,
                rowheight=22,
            )
            style.map(
                "Treeview",
                background=[("selected", PEACH)],
                foreground=[("selected", NAVY)],
            )
        except self.tk.TclError:
            pass

    def _build_main(self, parent) -> None:
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=2)
        parent.grid_rowconfigure(1, weight=3)
        self.editor_pane = self.tk.Frame(parent, bg=SCREEN)
        self.editor_pane.grid(row=0, column=0, sticky="nsew")
        self._build_editor(self.editor_pane)
        self.terminal_pane = self.tk.Frame(parent, bg=SCREEN)
        self.terminal_pane.grid(row=1, column=0, sticky="nsew")
        self._build_terminal(self.terminal_pane)

    def _set_editor_visible(self, visible: bool) -> None:
        if visible:
            self.editor_pane.grid(row=0, column=0, sticky="nsew")
        else:
            self.editor_pane.grid_remove()

    def _build_editor(self, parent) -> None:
        tk = self.tk
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        head = tk.Frame(parent, bg=SCREEN)
        head.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.editor_title = tk.Label(
            head,
            text="",
            bg=SCREEN,
            fg=HEADER_FG,
            font=self._label_font,
            anchor="w",
        )
        self.editor_title.pack(side="left", fill="x", expand=True, padx=12, pady=(8, 0))
        tk.Button(
            head,
            text="Close",
            command=self._close_editor,
            highlightbackground=SCREEN,
        ).pack(side="right", padx=8, pady=(6, 0))
        self.editor = tk.Text(
            parent,
            bg=CREAM,
            fg=NAVY,
            insertbackground=NAVY,
            selectbackground=SKY,
            selectforeground=NAVY,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="none",
            padx=14,
            pady=12,
            font=self._mono_font,
            undo=True,
        )
        scroll = tk.Scrollbar(parent, command=self.editor.yview)
        self.editor.configure(yscrollcommand=scroll.set)
        self.editor.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        self.editor.bind("<KeyRelease>", self._on_editor_key)
        self._show_editor_hint()

    def _build_terminal(self, parent) -> None:
        tk = self.tk
        parent.grid_rowconfigure(1, weight=1)
        parent.grid_columnconfigure(0, weight=1)
        self._section_label(parent, "TERMINAL").grid(
            row=0, column=0, sticky="ew", padx=12, pady=(8, 4)
        )
        self.terminal = tk.Text(
            parent,
            bg=CREAM,
            fg=NAVY,
            insertbackground=NAVY,
            selectbackground=SKY,
            selectforeground=NAVY,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            padx=14,
            pady=8,
            font=self._mono_font,
            undo=False,
            cursor="arrow",
        )
        self.terminal.tag_configure("prompt", foreground=ORANGE)
        self.terminal.tag_configure("you", foreground=NAVY)
        self.terminal.tag_configure("gagoo", foreground=NAVY)
        self.terminal.tag_configure("system", foreground=ORANGE)
        scroll = tk.Scrollbar(parent, command=self.terminal.yview)
        self.terminal.configure(yscrollcommand=scroll.set)
        self.terminal.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        self.terminal.bind("<Key>", self._readonly_key)

        ask = tk.Frame(parent, bg=SCREEN)
        ask.grid(row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=(4, 10))
        ask.grid_columnconfigure(1, weight=1)
        self.box = tk.Frame(ask, bg=ORANGE)
        self.box.grid(row=0, column=0, columnspan=2, sticky="ew")
        inner = tk.Frame(self.box, bg=PEACH)
        inner.pack(fill="both", expand=True, padx=4, pady=4)
        inner.grid_columnconfigure(1, weight=1)
        tk.Label(
            inner,
            text="gagoo>",
            bg=PEACH,
            fg=NAVY,
            font=self._mono_font,
        ).grid(row=0, column=0, sticky="nw", padx=(8, 0), pady=8)
        self.prompt = tk.Text(
            inner,
            height=4,
            bg=PEACH,
            fg=NAVY,
            insertbackground=NAVY,
            selectbackground=SKY,
            selectforeground=NAVY,
            relief="flat",
            borderwidth=0,
            highlightthickness=0,
            wrap="word",
            padx=8,
            pady=8,
            font=self._mono_font,
            undo=False,
        )
        self.prompt.grid(row=0, column=1, sticky="ew")
        self.prompt.tag_configure("input", foreground=NAVY)
        self.send_btn = tk.Button(
            inner,
            text="Send",
            command=self.submit,
            highlightbackground=PEACH,
        )
        self.send_btn.grid(row=0, column=2, sticky="ne", padx=8, pady=8)
        self.prompt.bind("<Return>", self._on_return)
        self.prompt.bind("<Key>", self._on_key)
        self.prompt.bind("<KeyRelease>", self._paint_prompt)
        self.prompt.bind("<FocusIn>", self._on_focus_in)
        self.prompt.bind("<FocusOut>", self._on_focus_out)
        self.prompt.bind("<Command-q>", lambda _e: self.close())
        self.prompt.bind("<Control-q>", lambda _e: self.close())
        self._show_placeholder_if_empty()

    def _workspace(self) -> List[dict]:
        return workspace_roots(
            load_allowlist(self.roots_path), repo_root=self.repo_root
        )

    def refresh_tree(self) -> None:
        for iid in self.tree.get_children():
            self.tree.delete(iid)
        self._tree_meta = {}
        for root in self._workspace():
            root_id = self.tree.insert("", "end", text=root["id"], open=True)
            self._tree_meta[root_id] = ("root", root["id"], "")
            try:
                paths = list_tracked_paths(Path(root["path"]))
            except Exception:
                continue
            self._fill_tree(root_id, root["id"], nested_tree(paths), "")

    def _fill_tree(self, parent: str, repo_id: str, node: dict, prefix: str) -> None:
        dirs = node.get("dirs") or {}
        for name in sorted(dirs):
            rel = "{0}/{1}".format(prefix, name) if prefix else name
            iid = self.tree.insert(parent, "end", text=name, open=False)
            self._tree_meta[iid] = ("dir", repo_id, rel)
            self._fill_tree(iid, repo_id, dirs[name], rel)
        for name in node.get("files") or []:
            rel = "{0}/{1}".format(prefix, name) if prefix else name
            iid = self.tree.insert(parent, "end", text=name, open=False)
            self._tree_meta[iid] = ("file", repo_id, rel)

    def _all_tree_iids(self) -> List[str]:
        found: List[str] = []

        def walk(parent: str) -> None:
            for iid in self.tree.get_children(parent):
                found.append(iid)
                walk(iid)

        walk("")
        return found

    def _on_tree_select(self, _event: Any = None) -> None:
        selection = self.tree.selection()
        if not selection:
            return
        meta = self._tree_meta.get(selection[0])
        if not meta or meta[0] != "file":
            return
        self.open_file(meta[1], meta[2])

    def open_file(self, repo_id: str, rel_path: str) -> None:
        if self._dirty:
            self.save_editor()
        roots = self._workspace()
        root = next((r for r in roots if r["id"] == repo_id), None)
        if root is None:
            self._append_system("Unknown repo: {0}".format(repo_id))
            return
        full = Path(root["path"]) / rel_path
        kind, notice = file_open_kind(full) if full.is_file() else ("missing", "Not a file.")
        self._file = (repo_id, rel_path)
        self.editor_title.configure(text=rel_path, fg=HEADER_FG)
        self._set_editor_visible(True)
        if kind != "text":
            self._set_editor_text(notice, locked=True)
            self._dirty = False
            self._refresh_header()
            self._refresh_status()
            return
        try:
            text = read_workspace_file(roots, repo_id, rel_path)
        except Exception as exc:
            self._set_editor_text(str(exc), locked=True)
            return
        self._set_editor_text(text, locked=False)
        self._editor_orig = text
        self._dirty = False
        self._refresh_header()
        self._refresh_status()

    def save_editor(self) -> None:
        if self._file is None or self._editor_locked:
            return
        repo_id, rel = self._file
        text = self.editor.get("1.0", "end-1c")
        try:
            write_workspace_file(self._workspace(), repo_id, rel, text)
        except Exception as exc:
            self._append_system(str(exc))
            return
        self._editor_orig = text
        self._dirty = False
        self._refresh_header()
        self._refresh_status()

    def _set_editor_text(self, text: str, locked: bool) -> None:
        self._editor_locked = locked
        self.editor.configure(state="normal", fg=SYSTEM_FG if locked else HEADER_FG)
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", text)
        if locked:
            self.editor.configure(state="disabled")

    def _close_editor(self) -> None:
        if self._dirty:
            self.save_editor()
        self._show_editor_hint()

    def _show_editor_hint(self) -> None:
        self._file = None
        self.editor_title.configure(text="", fg=SYSTEM_FG)
        self._set_editor_text(EDITOR_HINT, locked=True)
        self._dirty = False
        self._set_editor_visible(False)

    def _on_editor_key(self, _event: Any = None) -> None:
        if self._editor_locked or self._file is None:
            return
        current = self.editor.get("1.0", "end-1c")
        self._dirty = current != self._editor_orig
        self._refresh_header()
        self._refresh_status()

    def _on_save_key(self, _event: Any = None) -> str:
        self.save_editor()
        return "break"

    def open_clone_dialog(self) -> None:
        if not self._alive:
            return
        CloneDialog(self)

    def open_existing_dialog(self) -> None:
        chosen = self.filedialog.askdirectory(title="Open existing checkout")
        if not chosen:
            return
        self.open_existing_path(Path(chosen))

    def open_existing_path(self, path: Path) -> None:
        try:
            entry = add_existing_root(
                Path(path), roots_path=self.roots_path, repo_root=self.repo_root
            )
        except WorkspaceError as exc:
            self._append_system(str(exc))
            return
        self.refresh_tree()
        self._append_system(
            "Added {0} from an existing checkout. Tracked files only.".format(
                entry["id"]
            )
        )

    def clone_into(self, url: str, dest_parent: Path) -> None:
        try:
            entry = clone_repo(
                url,
                Path(dest_parent),
                roots_path=self.roots_path,
                repo_root=self.repo_root,
            )
        except WorkspaceError as exc:
            self._append_system(str(exc))
            return
        self.refresh_tree()
        self._append_system(
            "Added {0} from clone. Tracked files only.".format(entry["id"])
        )

    def _load_or_create_chat(self) -> None:
        rows = chats.list_chats(self.chats_dir)
        if rows:
            record = rows[0]
            self._apply_record(record, show_intro=False)
        else:
            record = chats.create(
                self.chats_dir,
                model=self.model_name,
                web_enabled=self.session.web_enabled,
                messages=list(self.session.messages),
            )
            self._chat_id = record["id"]
            self._show_intro()
        self._refresh_chat_list()

    def _apply_record(self, record: dict, show_intro: bool) -> None:
        self._chat_id = record["id"]
        self.session = self._make_session(
            messages=list(record.get("messages") or self._system_only()),
            web_enabled=bool(record.get("web_enabled")),
        )
        self._items = []
        if show_intro or not any(
            m.get("role") == "user" for m in self.session.messages
        ):
            self._show_intro()
        else:
            self._rebuild_cards_from_messages()
        self._refresh_status()

    def _system_only(self) -> List[dict]:
        for message in self._template.messages:
            if message.get("role") == "system":
                return [dict(message)]
        return [{"role": "system", "content": ""}]

    def _make_session(
        self,
        messages: Optional[List[dict]] = None,
        web_enabled: Optional[bool] = None,
    ) -> ChatSession:
        if self._session_factory is not None:
            session = self._session_factory()
        else:
            session = ChatSession(
                client=self._template.client,
                dispatcher=self._template.dispatcher,
                web_enabled=self._template.web_enabled,
                repo_enabled=self._template.repo_enabled,
                mcp_tools=self._template.mcp_tools,
                system_prompt=self._system_only()[0].get("content"),
                flags=self._template.flags.copy(),
                crew=getattr(self._template, "crew", None),
            )
        if web_enabled is not None:
            session.web_enabled = web_enabled
            session.rebuild_tools()
        if messages is not None:
            session.messages = list(messages)
        return session

    def new_chat(self) -> None:
        if self._busy:
            return
        self._persist_chat()
        self.session = self._make_session(
            messages=self._system_only(),
            web_enabled=self._template.web_enabled,
        )
        record = chats.create(
            self.chats_dir,
            model=self.model_name,
            web_enabled=self.session.web_enabled,
            messages=list(self.session.messages),
        )
        self._chat_id = record["id"]
        self._items = []
        self._show_intro()
        self._refresh_chat_list()
        self._refresh_status()

    def select_chat(self, chat_id: str) -> None:
        if self._busy or chat_id == self._chat_id:
            return
        self._persist_chat()
        record = chats.load(chat_id, self.chats_dir)
        self._apply_record(record, show_intro=False)
        self._refresh_chat_list()

    def _on_chat_select(self, _event: Any = None) -> None:
        selection = self.chat_list.curselection()
        if not selection:
            return
        index = int(selection[0])
        rows = chats.list_chats(self.chats_dir)
        if index < 0 or index >= len(rows):
            return
        self.select_chat(rows[index]["id"])

    def _refresh_chat_list(self) -> None:
        self.chat_list.delete(0, "end")
        active = 0
        for i, row in enumerate(chats.list_chats(self.chats_dir)):
            title = row.get("title") or chats.DEFAULT_TITLE
            self.chat_list.insert("end", title)
            if row.get("id") == self._chat_id:
                active = i
        if self.chat_list.size():
            self.chat_list.selection_clear(0, "end")
            self.chat_list.selection_set(active)
            self.chat_list.see(active)

    def _persist_chat(self) -> None:
        if not self._chat_id:
            return
        title = chats.title_from_messages(self.session.messages)
        chats.save(
            {
                "id": self._chat_id,
                "title": title,
                "model": self.model_name,
                "web_enabled": self.session.web_enabled,
                "messages": list(self.session.messages),
            },
            self.chats_dir,
        )

    def _rebuild_cards_from_messages(self) -> None:
        self._items = []
        for message in self.session.messages:
            role = message.get("role")
            content = str(message.get("content") or "")
            if role == "user":
                self._items.append(("question", content))
            elif role == "assistant" and not message.get("tool_calls"):
                self._items.append(("answer", content))
        self._render_cards()

    def _show_intro(self) -> None:
        self._items = []
        if self.session.web_enabled:
            self._items.append(
                (
                    "system",
                    "Local model on this machine. Repo search stays here. Web search is on.",
                )
            )
        else:
            self._items.append(
                (
                    "system",
                    "Local model on this machine. Repo search stays here. "
                    "Web search stays off unless a .gak file sets webSearch: true "
                    "or you type /web on.",
                )
            )
        self._items.append(("system", TERMINAL_HINT))
        for notice in self.notices:
            self._items.append(("system", notice))
        self._render_cards()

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

    def _refresh_header(self) -> None:
        extra = ""
        if self._file is not None:
            mark = "• " if self._dirty else ""
            extra = "   {0}{1}/{2}".format(mark, self._file[0], self._file[1])
        text = "gagoo {0}   {1}   local{2}".format(
            __version__, self.model_name, extra
        )
        self.header.configure(state="normal")
        self.header.delete("1.0", "end")
        self.header.insert("1.0", text)
        self.root.title("gagoo" + extra)

    def _status_text(self) -> str:
        bits = [
            self.session.status_line(),
            "ollama {0}".format(OLLAMA_HOST),
            "phone server off",
            "enter send",
            "cmd-s save",
        ]
        if self._file is not None:
            state = "modified" if self._dirty else "unmodified"
            bits.insert(0, "{0}/{1}    {2}".format(self._file[0], self._file[1], state))
        return "    ".join(bits)

    def _refresh_status(self) -> None:
        self.status.configure(state="normal")
        self.status.delete("1.0", "end")
        self.status.insert("1.0", self._status_text())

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
        self.box.configure(bg=PROMPT_BORDER_FOCUS)

    def _on_focus_out(self, _event: Any = None) -> None:
        self._show_placeholder_if_empty()
        self.box.configure(bg=PROMPT_BORDER)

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
        self.prompt.configure(fg=NAVY)
        self._paint_prompt()

    def _hide_placeholder(self) -> None:
        if not self._placeholder_on:
            return
        self.prompt.delete("1.0", "end")
        self.prompt.configure(fg=NAVY)
        self._placeholder_on = False
        self._paint_prompt()

    def _clear_prompt(self) -> None:
        self._placeholder_on = False
        self.prompt.delete("1.0", "end")
        self.prompt.configure(fg=NAVY)
        self._paint_prompt()

    def _paint_prompt(self, _event: Any = None) -> None:
        try:
            self.prompt.tag_add("input", "1.0", "end")
        except self.tk.TclError:
            return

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
            self._persist_chat()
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
            self._append_question(text)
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
            self._append_answer(reply or "")
        self._set_busy(False)
        self._persist_chat()
        self._refresh_chat_list()
        self._refresh_status()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        if not busy and self._alive:
            self.prompt.focus_set()

    def _append_question(self, text: str) -> None:
        self._items.append(("question", text))
        self._render_cards()

    def _append_answer(self, text: str) -> None:
        self._items.append(("answer", text))
        self._render_cards()

    def _append_system(self, text: str) -> None:
        self._items.append(("system", text))
        self._render_cards()

    def _show_thinking(self) -> None:
        self._thinking = True
        self._items.append(("answer", "Thinking…"))
        self._render_cards()

    def _clear_thinking(self) -> None:
        if not self._thinking:
            return
        self._thinking = False
        if self._items and self._items[-1] == ("answer", "Thinking…"):
            self._items.pop()
        self._render_cards()

    def _render_cards(self) -> None:
        term = self.terminal
        term.configure(state="normal")
        term.delete("1.0", "end")
        for kind, text in self._items:
            if kind == "question":
                term.insert("end", "you> ", "prompt")
                term.insert("end", text + "\n\n", "you")
            elif kind == "answer":
                term.insert("end", "gagoo> ", "prompt")
                term.insert("end", text + "\n\n", "gagoo")
            else:
                term.insert("end", text + "\n\n", "system")
        term.see("end")

    def _show_help(self) -> None:
        self._append_system(HELP_TEXT)


class CloneDialog:
    def __init__(self, window: GagooWindow) -> None:
        self.window = window
        tk = window.tk
        self.top = tk.Toplevel(window.root)
        self.top.title("Clone repository")
        self.top.configure(bg=SKY)
        self.top.transient(window.root)
        self._busy = False
        self._result = None
        pad = {"bg": SKY, "fg": NAVY, "font": window._small_font}
        tk.Label(self.top, text="Git URL (https or ssh)", **pad).pack(
            anchor="w", padx=12, pady=(12, 0)
        )
        self.url = tk.Entry(self.top, width=48, bg=PEACH, fg=NAVY, insertbackground=NAVY)
        self.url.pack(fill="x", padx=12, pady=4)
        tk.Label(self.top, text="Clone into folder", **pad).pack(
            anchor="w", padx=12, pady=(8, 0)
        )
        dest_row = tk.Frame(self.top, bg=SKY)
        dest_row.pack(fill="x", padx=12, pady=4)
        self.dest = tk.Entry(dest_row, width=40, bg=PEACH, fg=NAVY, insertbackground=NAVY)
        self.dest.pack(side="left", fill="x", expand=True)
        tk.Button(dest_row, text="…", command=self._browse, width=3).pack(side="left", padx=(6, 0))
        self.will = tk.Label(self.top, text="Will create: ", **pad, wraplength=420, justify="left")
        self.will.pack(anchor="w", padx=12, pady=4)
        tk.Label(
            self.top,
            text=CLONE_NOTICE,
            bg=SKY,
            fg=NAVY,
            font=window._small_font,
            wraplength=420,
            justify="left",
        ).pack(anchor="w", padx=12, pady=4)
        self.status = tk.Label(self.top, text="", bg=SKY, fg=NAVY, wraplength=420, justify="left")
        self.status.pack(anchor="w", padx=12, pady=4)
        buttons = tk.Frame(self.top, bg=SKY)
        buttons.pack(fill="x", padx=12, pady=(4, 12))
        self.cancel_btn = tk.Button(buttons, text="Cancel", command=self.top.destroy)
        self.cancel_btn.pack(side="right")
        self.clone_btn = tk.Button(buttons, text="Clone", command=self._start)
        self.clone_btn.pack(side="right", padx=(0, 8))
        self.url.bind("<KeyRelease>", self._refresh_will)
        self.dest.bind("<KeyRelease>", self._refresh_will)

    def _browse(self) -> None:
        chosen = self.window.filedialog.askdirectory(title="Clone into folder")
        if chosen:
            self.dest.delete(0, "end")
            self.dest.insert(0, chosen)
            self._refresh_will()

    def _refresh_will(self, _event: Any = None) -> None:
        url = self.url.get().strip()
        parent = self.dest.get().strip()
        try:
            name = clone_name_from_url(url) if url else ""
        except WorkspaceError:
            name = ""
        if name and parent:
            self.will.configure(text="Will create: {0}".format(str(Path(parent) / name)))
        else:
            self.will.configure(text="Will create: ")

    def _start(self) -> None:
        if self._busy:
            return
        url = self.url.get().strip()
        parent = self.dest.get().strip()
        if not url or not parent:
            self.status.configure(text="URL and folder are required.", fg=ORANGE)
            return
        self._busy = True
        self._result = None
        self.clone_btn.configure(state="disabled")
        self.cancel_btn.configure(state="disabled")
        try:
            name = clone_name_from_url(url)
        except WorkspaceError:
            name = url
        self.status.configure(
            text="Cloning {0}…\ngit clone {1}\n{2}".format(name, url, parent),
            fg=NAVY,
        )
        self.top.update()
        thread = threading.Thread(target=self._worker, args=(url, parent), daemon=True)
        thread.start()
        self.top.after(40, self._poll)

    def _worker(self, url: str, parent: str) -> None:
        try:
            clone_repo(
                url,
                Path(parent),
                roots_path=self.window.roots_path,
                repo_root=self.window.repo_root,
            )
            self._result = ("ok", None)
        except Exception as exc:
            self._result = ("err", exc)

    def _poll(self) -> None:
        result = getattr(self, "_result", None)
        if result is None:
            self.top.after(40, self._poll)
            return
        kind, payload = result
        if kind == "ok":
            self.window.refresh_tree()
            self.window._append_system("Added checkout from clone. Tracked files only.")
            self.top.destroy()
            return
        self._busy = False
        self.clone_btn.configure(state="normal")
        self.cancel_btn.configure(state="normal")
        self.status.configure(
            text=str(payload) if payload else "Clone failed.",
            fg=ORANGE,
        )


def run_gui(
    session: ChatSession,
    model: str,
    notices: Optional[List[str]] = None,
    session_factory: Optional[Callable[[], ChatSession]] = None,
) -> int:
    """Open the desktop app. Its own window, drawn with Qt."""
    from desktop_qt import run_qt

    return run_qt(
        session,
        model,
        notices=notices,
        session_factory=session_factory,
    )


if __name__ == "__main__":
    from chat import main

    extra = [arg for arg in sys.argv[1:] if arg != "--gui"]
    raise SystemExit(main(["--gui"] + extra))
