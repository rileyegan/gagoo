"""The desktop runs the Textual agent headless, in-process."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import chats
from session import ChatSession
from tui_bridge import TuiBridge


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
        self.asked = []

    def ask(self, user_text: str) -> str:
        self.asked.append(user_text)
        self.messages.append({"role": "user", "content": user_text})
        reply = "pong: {0}".format(user_text)
        self.messages.append({"role": "assistant", "content": reply})
        return reply


def _bridge(session: ChatSession, tmp_path: Path, factory=None) -> TuiBridge:
    return TuiBridge(
        session,
        model="qwen2.5:7b",
        chats_dir=tmp_path,
        session_factory=factory or _FakeSession,
    )


def test_submit_shows_the_line_before_the_reply(tmp_path: Path) -> None:
    bridge = _bridge(_FakeSession(), tmp_path)
    bridge.start()
    try:
        snap = bridge.submit("hi can you read this")
        texts = [line["text"] for line in snap["lines"]]
        assert "hi can you read this" in texts
        assert "Waiting on the model…" in texts
        assert snap["busy"] is True
        done = bridge.wait_until_idle(str(snap["active_id"]))
        assert any(
            line["text"] == "pong: hi can you read this" for line in done["lines"]
        )
        assert done["busy"] is False
    finally:
        bridge.stop()


def test_a_reply_keeps_running_after_a_new_chat(tmp_path: Path) -> None:
    gate = threading.Event()

    class _Slow(_FakeSession):
        def ask(self, user_text: str) -> str:
            if user_text == "slow":
                assert gate.wait(5)
            return super().ask(user_text)

    bridge = _bridge(_Slow(), tmp_path)
    bridge.start()
    try:
        first = bridge.submit("slow")
        slow_id = str(first["active_id"])
        assert first["busy"] is True
        assert slow_id in (first["busy_ids"] or [])
        opened = bridge.new_chat()
        assert opened["active_id"] != slow_id
        second = bridge.submit("hi")
        done = bridge.wait_until_idle(str(second["active_id"]))
        assert any(line["text"] == "pong: hi" for line in done["lines"])
        assert slow_id in (bridge.chat_snapshot()["busy_ids"] or [])
        gate.set()
        bridge.wait_until_idle(slow_id)
        saved = chats.load(slow_id, tmp_path)
        assert any(
            message.get("content") == "pong: slow" for message in saved["messages"]
        )
    finally:
        gate.set()
        bridge.stop()


def test_startup_prompt_runs_without_user_input(tmp_path: Path) -> None:
    session = _FakeSession()
    session.startup_prompt = "do standing web task"
    bridge = _bridge(session, tmp_path)
    bridge.start()
    try:
        deadline = time.monotonic() + 5
        while session.asked != ["do standing web task"] and time.monotonic() < deadline:
            time.sleep(0.05)
        assert session.asked == ["do standing web task"]
    finally:
        bridge.stop()
