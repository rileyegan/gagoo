from __future__ import annotations

import asyncio
import threading

import chats
from ollama_client import DESKTOP_MODEL_UNAVAILABLE
from session import ChatSession
from tui import GagooApp, _desktop_model_line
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
        self.messages.append({"role": "user", "content": user_text})
        reply = "pong: {0}".format(user_text)
        self.messages.append({"role": "assistant", "content": reply})
        return reply


def _static_text(widget) -> str:
    return str(getattr(widget, "content", widget))


def _bodies(app, chat_id=None):
    if chat_id is None:
        pane = app._active()
    else:
        pane = app._panes[chat_id]
    scroll = pane.query_one("VerticalScroll")
    return [_static_text(child) for child in scroll.children]


def _app(session, tmp_path, **kwargs):
    kwargs.setdefault("session_factory", _FakeSession)
    return GagooApp(session, model="qwen2.5:7b", chats_dir=tmp_path, **kwargs)


async def _until(pilot, pred, rounds=40):
    for _ in range(rounds):
        if pred():
            return
        await pilot.pause(0.05)
    assert pred()


def test_desktop_transcript_hides_the_serve_command():
    raw = "Cannot reach Ollama at http://127.0.0.1:11434. Is `ollama serve` running?"
    shown = _desktop_model_line(raw)
    assert shown == DESKTOP_MODEL_UNAVAILABLE
    assert "ollama serve" not in shown
    assert _desktop_model_line("team general: answer from files") == "team general: answer from files"


def test_tui_composes_header_and_prompt(tmp_path):
    app = _app(_FakeSession(), tmp_path)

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
            assert "ctrl+n" in status

    asyncio.run(run())


def test_tui_sends_prompt_and_shows_reply(tmp_path):
    session = _FakeSession()
    app = _app(session, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("hi"), "enter")
            await _until(
                pilot, lambda: any("pong: hi" in body for body in _bodies(app))
            )
            assert session.asked == ["hi"]

    asyncio.run(run())


def test_tui_startup_prompt_runs_without_user_input(tmp_path):
    session = _FakeSession()
    session.startup_prompt = "do standing web task"
    session.web_enabled = True
    session.rebuild_tools()
    app = _app(session, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await _until(pilot, lambda: session.asked == ["do standing web task"])
            status = _static_text(app.query_one("#status"))
            assert "web on" in status

    asyncio.run(run())


def test_tui_help_is_a_system_message(tmp_path):
    app = _app(_FakeSession(), tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("/help"), "enter")
            await pilot.pause()
            bodies = _bodies(app)
            assert any("/web on" in body for body in bodies)
            assert any("/new" in body for body in bodies)

    asyncio.run(run())


def test_tui_new_chat_keeps_the_other_transcript(tmp_path):
    first = _FakeSession()
    app = _app(first, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("first question"), "enter")
            await _until(
                pilot,
                lambda: any("pong: first question" in body for body in _bodies(app)),
            )
            first_id = next(
                chat_id
                for chat_id, pane in app._panes.items()
                if pane.session is first
            )
            await pilot.press("ctrl+n")
            await _until(pilot, lambda: len(app._panes) == 2)
            await pilot.click("#prompt")
            await pilot.press(*list("second question"), "enter")
            await _until(
                pilot,
                lambda: any("pong: second question" in body for body in _bodies(app)),
            )
            assert "second question" in "\n".join(_bodies(app))
            assert "first question" not in "\n".join(_bodies(app))
            app._agents().active = app._panes[first_id].id
            await pilot.pause()
            body = "\n".join(_bodies(app))
            assert "first question" in body
            assert "pong: first question" in body
            assert "second question" not in body
            assert len(chats.list_chats(tmp_path)) == 2

    asyncio.run(run())


def test_tui_close_keeps_history_and_reopen(tmp_path):
    session = _FakeSession()
    app = _app(session, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("keep me"), "enter")
            await _until(
                pilot, lambda: any("pong: keep me" in body for body in _bodies(app))
            )
            closed_id = next(iter(app._panes))
            await pilot.press("ctrl+w")
            await _until(
                pilot,
                lambda: closed_id not in app._panes and len(app._panes) == 1,
            )
            assert "keep me" not in "\n".join(_bodies(app))
            saved = chats.load(closed_id, tmp_path)
            assert saved["title"] == "keep me"
            await pilot.press("ctrl+o")
            await pilot.pause()
            await pilot.press("enter")
            await _until(pilot, lambda: closed_id in app._panes)
            body = "\n".join(_bodies(app, closed_id))
            assert "keep me" in body
            assert "pong: keep me" in body

    asyncio.run(run())


def test_tui_restores_open_windows_without_rerunning_them(tmp_path):
    record = chats.create(
        tmp_path,
        model="qwen2.5:7b",
        messages=[
            {"role": "system", "content": "sys"},
            {"role": "user", "content": "old question"},
            {"role": "assistant", "content": "old answer"},
        ],
    )
    chats.save_windows([record["id"]], record["id"], tmp_path)
    asked = []

    def factory():
        session = _FakeSession()
        original = session.ask

        def ask(text, _original=original):
            asked.append(text)
            return _original(text)

        session.ask = ask  # type: ignore[method-assign]
        return session

    template = _FakeSession()
    template.startup_prompt = "do standing web task"
    app = GagooApp(
        template,
        model="qwen2.5:7b",
        chats_dir=tmp_path,
        session_factory=factory,
    )

    async def run():
        async with app.run_test() as pilot:
            await _until(pilot, lambda: asked == ["do standing web task"])
            assert app._active() is not None
            assert app._active().chat_id == record["id"]
            body = "\n".join(_bodies(app, record["id"]))
            assert "old question" in body
            assert "old answer" in body
            assert "do standing web task" not in body
            startup_panes = [
                pane
                for pane in app._panes.values()
                if pane.chat_id != record["id"]
            ]
            assert len(startup_panes) == 1
            assert startup_panes[0].session.asked == ["do standing web task"]

    asyncio.run(run())


def test_tui_new_chat_while_another_reply_is_running(tmp_path):
    gate = threading.Event()
    first = _FakeSession()
    original = first.ask

    def ask(text, _original=original):
        if text == "slow":
            gate.wait(5)
        return _original(text)

    first.ask = ask  # type: ignore[method-assign]
    app = _app(first, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("slow"), "enter")
            await _until(pilot, lambda: any(pane.busy for pane in app._panes.values()))
            await pilot.press("ctrl+w")
            await pilot.pause()
            assert "still replying" in "\n".join(_bodies(app))
            assert any(pane.busy for pane in app._panes.values())
            await pilot.press("ctrl+n")
            await _until(pilot, lambda: len(app._panes) == 2)
            await pilot.click("#prompt")
            await pilot.press(*list("hi"), "enter")
            await _until(
                pilot, lambda: any("pong: hi" in body for body in _bodies(app))
            )
            assert "pong: hi" in "\n".join(_bodies(app))
            assert "slow" not in "\n".join(_bodies(app))
            gate.set()
            await _until(pilot, lambda: first.asked == ["slow"])
            first_id = next(
                chat_id
                for chat_id, pane in app._panes.items()
                if pane.session is first
            )
            app._agents().active = app._panes[first_id].id
            await pilot.pause()
            body = "\n".join(_bodies(app, first_id))
            assert "slow" in body
            assert "pong: slow" in body

    asyncio.run(run())


def test_tui_quit_restores_the_same_window(tmp_path):
    session = _FakeSession()
    app = _app(session, tmp_path)

    async def run():
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#prompt")
            await pilot.press(*list("remember this"), "enter")
            await _until(
                pilot,
                lambda: any("pong: remember this" in body for body in _bodies(app)),
            )
            app.action_quit()

    asyncio.run(run())
    state = chats.load_windows(tmp_path)
    assert state["open_ids"]
    again = _app(_FakeSession(), tmp_path)

    async def run_again():
        async with again.run_test() as pilot:
            await pilot.pause()
            body = "\n".join(_bodies(again))
            assert "remember this" in body
            assert "pong: remember this" in body

    asyncio.run(run_again())
