"""Desktop chat list stays intact while a reply is still running."""

from __future__ import annotations

from pathlib import Path

import pytest

import chats
from desktop import DesktopHub
from session import ChatSession


class _Client:
    model = "dummy"


class _Dispatcher:
    pass


class _FakeSession(ChatSession):
    def __init__(self) -> None:
        super().__init__(
            client=_Client(),  # type: ignore[arg-type]
            dispatcher=_Dispatcher(),  # type: ignore[arg-type]
            web_enabled=False,
            repo_enabled=False,
        )

    def ask(self, user_text: str) -> str:
        self.messages.append({"role": "user", "content": user_text})
        reply = "pong: {0}".format(user_text)
        self.messages.append({"role": "assistant", "content": reply})
        return reply


def _hub(tmp_path: Path) -> DesktopHub:
    return DesktopHub(
        _FakeSession(),
        model="qwen2.5:7b",
        chats_dir=tmp_path / "chats",
        roots_path=tmp_path / "roots.json",
        repo_root=tmp_path,
        session_factory=_FakeSession,
    )


@pytest.fixture
def hub(tmp_path: Path):
    made = _hub(tmp_path)
    try:
        yield made
    finally:
        made.request_stop()


def test_arm_shows_the_line_before_the_model_replies(hub: DesktopHub) -> None:
    state = hub.arm("hi can you read this")
    texts = [line["text"] for line in state["lines"]]
    assert "hi can you read this" in texts
    assert any(line["text"] == "Waiting on the model…" for line in state["lines"])
    assert state["busy"] is True


def test_new_chat_while_busy_keeps_the_old_one(hub: DesktopHub) -> None:
    hub.arm("hi can you read this")
    first_id = hub._inflight_id
    state = hub.new_chat()
    ids = [row["id"] for row in state["chats"]]
    assert first_id in ids
    assert hub.chat_id in ids
    assert hub.chat_id != first_id
    assert len(ids) == 2
    active = [row for row in state["chats"] if row["active"]]
    assert active[0]["id"] == hub.chat_id
    finished = hub.complete()
    assert all(line["text"] != "hi can you read this" for line in finished["lines"])
    saved = chats.load(first_id, hub.chats_dir)
    assert any(message.get("content") == "pong: hi can you read this" for message in saved["messages"])
    assert len(chats.list_chats(hub.chats_dir)) == 2
    assert [row["id"] for row in finished["chats"]] == [first_id, hub.chat_id]


def test_open_order_stays_put_when_a_reply_lands(hub: DesktopHub) -> None:
    first = hub.chat_id
    hub.new_chat()
    second = hub.chat_id
    hub.new_chat()
    third = hub.chat_id
    hub.select_chat(first)
    hub.arm("hello from the first")
    state = hub.complete()
    assert [row["id"] for row in state["chats"]] == [first, second, third]
    assert [row["id"] for row in state["chats"] if row["active"]] == [first]


def test_close_drops_an_empty_chat_and_keeps_the_others_in_order(hub: DesktopHub) -> None:
    first = hub.chat_id
    hub.new_chat()
    second = hub.chat_id
    hub.new_chat()
    third = hub.chat_id
    state = hub.close_chat(second)
    assert [row["id"] for row in state["chats"]] == [first, third]
    assert hub.chat_id == third
    try:
        chats.load(second, hub.chats_dir)
    except chats.ChatError:
        missing = True
    else:
        missing = False
    assert missing


def test_close_keeps_a_transcript_that_has_a_message(hub: DesktopHub) -> None:
    first = hub.chat_id
    hub.arm("keep me")
    hub.complete()
    hub.new_chat()
    current = hub.chat_id
    state = hub.close_chat(first)
    assert [row["id"] for row in state["chats"]] == [current]
    saved = chats.load(first, hub.chats_dir)
    assert any(message.get("content") == "keep me" for message in saved["messages"])


def test_close_last_chat_opens_a_fresh_one(hub: DesktopHub) -> None:
    only = hub.chat_id
    state = hub.close_chat(only)
    assert [row["id"] for row in state["chats"]] != [only]
    assert len(state["chats"]) == 1
    assert state["chats"][0]["active"] is True


def test_saved_windows_restore_in_open_order(tmp_path: Path) -> None:
    store = tmp_path / "chats"
    older = chats.create(store, messages=[{"role": "user", "content": "older"}])
    newer = chats.create(store, messages=[{"role": "user", "content": "newer"}])
    chats.save_windows([older["id"], newer["id"]], newer["id"], store)
    hub = DesktopHub(
        _FakeSession(),
        model="qwen2.5:7b",
        chats_dir=store,
        roots_path=tmp_path / "roots.json",
        repo_root=tmp_path,
        session_factory=_FakeSession,
    )
    try:
        assert [row["id"] for row in hub.state()["chats"]] == [older["id"], newer["id"]]
        assert hub.chat_id == newer["id"]
        texts = [line["text"] for line in hub.state()["lines"]]
        assert "newer" in texts
    finally:
        hub.request_stop()


def test_rename_stays_after_the_next_reply(hub: DesktopHub) -> None:
    hub.arm("hello there")
    hub.complete()
    hub.rename_chat(hub.chat_id, "Admin notes")
    hub.arm("again")
    state = hub.complete()
    assert state["chats"][0]["title"] == "Admin notes"
    assert state["chats"][0]["id"]


def test_order_by_name_then_back_to_opened(hub: DesktopHub) -> None:
    first = hub.chat_id
    hub.rename_chat(first, "Zebra")
    hub.new_chat()
    second = hub.chat_id
    hub.rename_chat(second, "Alpha")
    by_name = hub.set_sort("name")
    assert [row["title"] for row in by_name["chats"]] == ["Alpha", "Zebra"]
    assert [row["id"] for row in by_name["chats"] if row["active"]] == [second]
    opened = hub.set_sort("opened")
    assert [row["id"] for row in opened["chats"]] == [first, second]


def test_highlight_follows_the_chat_you_open(hub: DesktopHub, monkeypatch) -> None:
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    from desktop_qt import open_window

    app = QApplication.instance() or QApplication([])
    hub.new_chat()
    hub.new_chat()
    first_new = hub.open_ids[1]
    window = open_window(hub.session, "qwen2.5:7b", [], hub=hub)
    window.render(hub.select_chat(first_new))
    app.processEvents()
    current = window.chats.currentItem()
    assert current is not None
    assert current.data(Qt.UserRole) == first_new
    widget = window.chats.itemWidget(current)
    assert widget is not None
    assert widget.property("active") is True
    assert widget.property("chatId") == first_new
    window.close()


def test_right_click_opens_the_chat_menu(hub: DesktopHub, monkeypatch) -> None:
    pytest.importorskip("PySide6")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    from desktop_qt import open_window

    app = QApplication.instance() or QApplication([])
    window = open_window(hub.session, "qwen2.5:7b", [], hub=hub)
    opened = []
    window._chat_menu = lambda chat_id, pos: opened.append(chat_id)
    window.render(hub.state())
    app.processEvents()
    current = window.chats.currentItem()
    widget = window.chats.itemWidget(current)
    assert widget is not None
    local = QPointF(8, 8)
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        local,
        local,
        Qt.RightButton,
        Qt.RightButton,
        Qt.NoModifier,
    )
    widget.mousePressEvent(event)
    assert opened == [hub.chat_id]
    window.close()
