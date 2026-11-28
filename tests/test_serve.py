from __future__ import annotations

import json
from paths import WEB_UI_PATH

from serve import ServeApp, SessionHub, resolve_bind, token_ok
from serve import ServeError
from transcripts import load_messages
import pytest


class _DummySession:
    def __init__(self) -> None:
        self.messages = [{"role": "system", "content": "sys"}]

    def ask(self, text: str) -> str:
        self.messages.append({"role": "user", "content": text})
        reply = "echo:{0}".format(text)
        self.messages.append({"role": "assistant", "content": reply})
        return reply


def test_resolve_bind_refuses_wildcard():
    with pytest.raises(ServeError, match="all interfaces"):
        resolve_bind("0.0.0.0")


def test_token_ok_bearer():
    headers = {"Authorization": "Bearer secret-token-value"}
    assert token_ok("secret-token-value", headers) is True
    assert token_ok("secret-token-value", {"Authorization": "Bearer nope"}) is False
    assert token_ok("secret-token-value", {}) is False


def test_session_hub_persists(tmp_path):
    hub = SessionHub(lambda: _DummySession(), "sys", sessions_dir=tmp_path)
    assert hub.ask("phone-ab", "hello") == "echo:hello"
    loaded = load_messages("phone-ab", "sys", directory=tmp_path)
    assert any(m.get("content") == "hello" for m in loaded)
    assert hub.ask("phone-ab", "again") == "echo:again"
    loaded = load_messages("phone-ab", "sys", directory=tmp_path)
    users = [m["content"] for m in loaded if m.get("role") == "user"]
    assert users == ["hello", "again"]


def test_serve_app_chat_and_auth(tmp_path):
    html = "<html>gagoo-ui</html>"
    hub = SessionHub(lambda: _DummySession(), "sys", sessions_dir=tmp_path)
    app = ServeApp("tokentokentokentoken12", hub.ask, html)
    status, ctype, body = app.handle("GET", "/", {}, b"")
    assert status == 200
    assert b"gagoo-ui" in body
    status, ctype, body = app.handle("POST", "/api/chat", {}, b'{"message":"hi"}')
    assert status == 401
    headers = {"Authorization": "Bearer tokentokentokentoken12"}
    payload = json.dumps({"session_id": "phone-ui", "message": "weather?"})
    status, ctype, body = app.handle(
        "POST", "/api/chat", headers, payload.encode("utf-8")
    )
    assert status == 200
    data = json.loads(body.decode("utf-8"))
    assert data["reply"] == "echo:weather?"
    status, ctype, body = app.handle("GET", "/api/health", {}, b"")
    assert status == 200


def test_ui_file_exists():
    text = WEB_UI_PATH.read_text(encoding="utf-8")
    assert "Ask gagoo" in text
    assert "apple-mobile-web-app-capable" in text
    assert 'id="notices"' in text


def test_serve_notices_need_token(tmp_path):
    notices = tmp_path / "notices.json"
    notices.write_text(
        json.dumps(
            {
                "notices": [
                    {
                        "at": "2026-11-26T07:30:00-06:00",
                        "level": "attention",
                        "summary": "Ledger refresh needs attention. Exit code 1.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    app = ServeApp("tokentokentokentoken12", lambda _sid, text: text, "<html></html>", notices)
    status, _ctype, body = app.handle("GET", "/api/notices", {}, b"")
    assert status == 401
    headers = {"Authorization": "Bearer tokentokentokentoken12"}
    status, _ctype, body = app.handle("GET", "/api/notices", headers, b"")
    assert status == 200
    data = json.loads(body.decode("utf-8"))
    assert data["notices"][0]["level"] == "attention"
    assert "Exit code 1" in data["notices"][0]["summary"]
