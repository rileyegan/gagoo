from __future__ import annotations

import functools
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

import chats
from paths import REPO_ROOT
from session import ChatSession


class _DummyClient:
    model = "dummy"


class _DummyDispatcher:
    pass


class _FakeSession(ChatSession):
    def __init__(self) -> None:
        super().__init__(
            client=_DummyClient(),  # type: ignore[arg-type]
            dispatcher=_DummyDispatcher(),  # type: ignore[arg-type]
            web_enabled=False,
            repo_enabled=True,
        )
        self.asked = []

    def ask(self, user_text: str) -> str:
        self.asked.append(user_text)
        self.messages.append({"role": "user", "content": user_text})
        reply = "pong: {0}".format(user_text)
        self.messages.append({"role": "assistant", "content": reply})
        return reply


@functools.lru_cache(maxsize=1)
def _tk_window_works() -> bool:
    probe = (
        "import tkinter as tk\n"
        "root = tk.Tk()\n"
        "root.withdraw()\n"
        "root.update()\n"
        "root.destroy()\n"
    )
    try:
        result = subprocess.run(
            [sys.executable, "-c", probe],
            timeout=8,
            capture_output=True,
            env=os.environ.copy(),
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def test_tk_python_candidates_include_venv_when_present():
    from gagoo import tk_python_candidates

    found = tk_python_candidates()
    venv = REPO_ROOT / ".venv" / "bin" / "python3"
    if venv.is_file():
        assert str(venv) in found


def test_ensure_tk_python_returns_when_import_works():
    from gagoo import current_python_has_tk, ensure_tk_python

    if not current_python_has_tk():
        pytest.skip("this interpreter has no tkinter")
    ensure_tk_python()


def test_ensure_tk_python_reexecs_a_candidate(monkeypatch):
    import gagoo

    monkeypatch.setattr(gagoo, "current_python_has_tk", lambda: False)
    monkeypatch.delenv("GAGOO_TK_REEXEC", raising=False)
    monkeypatch.setattr(gagoo, "tk_python_candidates", lambda: ["/opt/fake/python3"])
    monkeypatch.setattr(gagoo, "python_has_tk", lambda exe: True)
    monkeypatch.setattr(gagoo.os.path, "realpath", lambda path, **_kwargs: path)
    monkeypatch.setattr(gagoo.sys, "argv", ["gagoo.py", "--web"])
    called = []

    def fake_execv(exe, argv):
        called.append((exe, list(argv)))
        raise SystemExit(0)

    monkeypatch.setattr(gagoo.os, "execv", fake_execv)
    with pytest.raises(SystemExit):
        gagoo.ensure_tk_python()
    assert called[0][0] == "/opt/fake/python3"
    assert called[0][1][0] == "/opt/fake/python3"
    assert called[0][1][1].endswith("gagoo.py")
    assert called[0][1][2] == "--web"


def _make_window(
    session,
    model="qwen2.5:7b",
    notices=None,
    tmp_path=None,
    repo_root=None,
    roots_path=None,
):
    if not _tk_window_works():
        pytest.skip("tkinter cannot open a window in this environment")
    from gagoo import GagooWindow

    if tmp_path is None:
        tmp_path = Path(tempfile.mkdtemp(prefix="gagoo-ide-"))
    chats_dir = tmp_path / "chats"
    window = GagooWindow(
        session,
        model=model,
        notices=notices,
        chats_dir=chats_dir,
        roots_path=roots_path or (tmp_path / "roots.json"),
        repo_root=repo_root or REPO_ROOT,
        session_factory=_FakeSession,
    )
    window.root.withdraw()
    window.root.update()
    return window


def _wait_idle(window, timeout=2.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        window.root.update()
        if not window._busy:
            window.root.update()
            return
        time.sleep(0.02)
    window.root.update()
    assert not window._busy, "GUI stayed busy"


def test_gui_composes_prompt_and_status():
    window = _make_window(_FakeSession())
    try:
        assert window.prompt.winfo_exists()
        assert window.prompt.winfo_reqheight() > 20
        assert "Message gagoo" in window.prompt.get("1.0", "end-1c")
        assert "web off" in window.status_text()
        assert "qwen2.5:7b" in window.header_text()
        assert "gagoo" in window.header_text()
        assert "gagoo" in window.root.title()
        assert window.new_chat_btn.cget("text") == "New Chat"
        assert window.terminal.winfo_exists()
        assert window.prompt.cget("bg") == "#f1b873"
        assert window.prompt.cget("fg") == "#30598a"
        assert window.editor_pane.grid_info() == {}
        body = window.transcript_text()
        assert "Local model on this machine" in body
        assert window.file_menu.entrycget(0, "label").startswith("Clone")
    finally:
        window.close()


def test_gui_sends_prompt_and_shows_reply():
    session = _FakeSession()
    window = _make_window(session)
    try:
        window.submit("hi")
        _wait_idle(window)
        assert session.asked == ["hi"]
        body = window.transcript_text()
        assert "QUESTION" in body
        assert "hi" in body
        assert "ANSWER" in body
        assert "pong: hi" in body
        assert "thinking" not in body.lower()
    finally:
        window.close()


def test_gui_startup_prompt_runs_without_user_input():
    session = _FakeSession()
    session.startup_prompt = "do standing web task"
    session.web_enabled = True
    session.rebuild_tools()
    window = _make_window(session)
    try:
        _wait_idle(window)
        assert session.asked == ["do standing web task"]
        assert "web on" in window.status_text()
        assert "QUESTION" not in window.transcript_text().splitlines()
    finally:
        window.close()


def test_gui_help_is_a_system_message():
    window = _make_window(_FakeSession())
    try:
        window.submit("/help")
        window.root.update()
        assert "/web on" in window.transcript_text()
        assert window._alive
    finally:
        window.close()


def test_gui_quit_closes_window():
    window = _make_window(_FakeSession())
    window.submit("/quit")
    assert window._alive is False


def test_gui_tree_lists_tracked_not_ignored(mini_repo, tmp_path):
    window = _make_window(_FakeSession(), tmp_path=tmp_path, repo_root=mini_repo)
    try:
        texts = window.tree_item_texts()
        assert "note.md" in texts
        assert "secret.csv" not in texts
        assert "statements" not in texts
    finally:
        window.close()


def test_gui_open_and_save_file(mini_repo, tmp_path):
    window = _make_window(_FakeSession(), tmp_path=tmp_path, repo_root=mini_repo)
    try:
        window.open_file(mini_repo.name, "note.md")
        window.root.update()
        assert window.editor_pane.grid_info()
        body = window.editor.get("1.0", "end-1c")
        assert "pipeline-widget-42" in body
        window.editor.insert("end", "\nextra-from-ide\n")
        window._on_editor_key()
        window.save_editor()
        saved = (mini_repo / "note.md").read_text(encoding="utf-8")
        assert "extra-from-ide" in saved
        assert "unmodified" in window.status_text()
    finally:
        window.close()


def test_gui_new_chat_and_switch_restores_messages(tmp_path):
    window = _make_window(_FakeSession(), tmp_path=tmp_path)
    try:
        window.submit("first question")
        _wait_idle(window)
        first_id = window._chat_id
        window.new_chat()
        window.root.update()
        window.submit("second question")
        _wait_idle(window)
        assert "second question" in window.transcript_text()
        assert "first question" not in window.transcript_text()
        window.select_chat(first_id)
        window.root.update()
        body = window.transcript_text()
        assert "first question" in body
        assert "pong: first question" in body
        rows = chats.list_chats(window.chats_dir)
        assert len(rows) == 2
    finally:
        window.close()


def test_gui_clone_into_adds_tree_root(mini_repo, tmp_path):
    home = tmp_path / "gagoo"
    home.mkdir()
    dest_parent = tmp_path / "checkouts"
    dest_parent.mkdir()
    window = _make_window(
        _FakeSession(),
        tmp_path=tmp_path,
        repo_root=home,
        roots_path=tmp_path / "roots.json",
    )
    try:
        window.clone_into(str(mini_repo), dest_parent)
        window.root.update()
        texts = window.tree_item_texts()
        assert "mini" in texts
        assert "note.md" in texts
        assert "from clone" in window.transcript_text()
    finally:
        window.close()
