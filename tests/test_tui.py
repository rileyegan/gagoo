from __future__ import annotations

import asyncio

from session import ChatSession
from tui import GagooApp
from version import __version__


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
        return "pong: {0}".format(user_text)


def _static_text(widget) -> str:
    return str(getattr(widget, "content", widget))


def test_tui_composes_header_and_prompt():
    app = GagooApp(_FakeSession(), model="qwen2.5:7b")

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            header = _static_text(app.query_one("#header"))
            assert "gagoo" in header
            assert __version__ in header
            assert "qwen2.5:7b" in header
            prompt = app.query_one("#prompt")
            assert prompt.placeholder.startswith("Message gagoo")
            status = _static_text(app.query_one("#status"))
            assert "web off" in status

    asyncio.run(run())


def test_tui_sends_prompt_and_shows_reply():
    session = _FakeSession()
    app = GagooApp(session, model="qwen2.5:7b")

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("hi"), "enter")
            for _ in range(30):
                await pilot.pause(0.05)
                if session.asked:
                    break
            assert session.asked == ["hi"]
            bodies = [
                _static_text(child) for child in app.query_one("#transcript").children
            ]
            assert any("pong: hi" in body for body in bodies)

    asyncio.run(run())


def test_tui_startup_prompt_runs_without_user_input():
    session = _FakeSession()
    session.startup_prompt = "do standing web task"
    session.web_enabled = True
    session.rebuild_tools()
    app = GagooApp(session, model="qwen2.5:7b")

    async def run():
        async with app.run_test() as pilot:
            for _ in range(40):
                await pilot.pause(0.05)
                if session.asked:
                    break
            assert session.asked == ["do standing web task"]
            status = _static_text(app.query_one("#status"))
            assert "web on" in status

    asyncio.run(run())


def test_tui_help_is_a_system_message():
    app = GagooApp(_FakeSession(), model="qwen2.5:7b")

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("/help"), "enter")
            await pilot.pause()
            transcript = app.query_one("#transcript")
            bodies = [_static_text(child) for child in transcript.children]
            assert any("/web on" in body for body in bodies)

    asyncio.run(run())
