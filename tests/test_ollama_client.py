from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from ollama_client import OllamaClient, OllamaError


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or "0")
        self.rfile.read(length)
        if self.path == "/api/chat":
            payload = {"message": {"role": "assistant", "content": "hello-from-stub"}}
        elif self.path == "/api/embeddings":
            payload = {"embedding": [0.1, 0.2, 0.3]}
        else:
            self.send_error(404)
            return
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, format, *args):
        return


@pytest.fixture
def ollama_stub():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host = "http://127.0.0.1:{0}".format(server.server_address[1])
    try:
        yield host
    finally:
        server.shutdown()
        server.server_close()


def test_chat_parses_completion(ollama_stub):
    client = OllamaClient(host=ollama_stub, timeout=5)
    message = client.chat([{"role": "user", "content": "hi"}])
    assert message["content"] == "hello-from-stub"


def test_embed_parses_vector(ollama_stub):
    client = OllamaClient(host=ollama_stub, timeout=5)
    vec = client.embed("hello")
    assert vec == [0.1, 0.2, 0.3]


def test_missing_server_raises_clear_error():
    client = OllamaClient(host="http://127.0.0.1:1", timeout=1)
    with pytest.raises(OllamaError, match="Cannot reach Ollama"):
        client.chat([{"role": "user", "content": "hi"}])


class _Body:
    def __init__(self, raw: bytes) -> None:
        self._raw = raw

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_Body":
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def test_desktop_autostart_retries_then_answers(monkeypatch):
    monkeypatch.setattr("ollama_client.ensure_ollama", lambda host, timeout=8.0: True)
    calls = {"n": 0}

    def opener(req, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            from urllib.error import URLError

            raise URLError("refused")
        return _Body(b'{"message":{"role":"assistant","content":"back"}}')

    client = OllamaClient(
        host="http://127.0.0.1:11434",
        timeout=1,
        opener=opener,
        autostart=True,
    )
    assert client.chat([{"role": "user", "content": "hi"}])["content"] == "back"
    assert calls["n"] == 2


def test_desktop_autostart_hides_the_terminal_command(monkeypatch):
    monkeypatch.setattr("ollama_client.ensure_ollama", lambda host, timeout=8.0: False)

    def opener(req, timeout):
        from urllib.error import URLError

        raise URLError("refused")

    client = OllamaClient(
        host="http://127.0.0.1:11434",
        timeout=1,
        opener=opener,
        autostart=True,
    )
    with pytest.raises(OllamaError, match="local model is not available") as exc:
        client.chat([{"role": "user", "content": "hi"}])
    assert "ollama serve" not in str(exc.value)


def test_desktop_autostart_leaves_a_remote_host_alone():
    def opener(req, timeout):
        from urllib.error import URLError

        raise URLError("refused")

    client = OllamaClient(
        host="http://example.com:11434",
        timeout=1,
        opener=opener,
        autostart=True,
    )
    with pytest.raises(OllamaError, match="Cannot reach Ollama"):
        client.chat([{"role": "user", "content": "hi"}])


def test_ensure_starts_loopback_server_when_down(monkeypatch):
    from ollama_client import ensure_ollama

    calls = {"n": 0}
    spawned = []

    def reachable(host, timeout=2.0):
        calls["n"] += 1
        return calls["n"] >= 3

    def spawn(binary, host):
        spawned.append((binary, host))

        class _Proc:
            def poll(self):
                return None

        return _Proc()

    monkeypatch.setattr("ollama_client.ollama_reachable", reachable)
    monkeypatch.setattr("ollama_client.ollama_binary", lambda: "/opt/homebrew/bin/ollama")
    monkeypatch.setattr("ollama_client._spawn_ollama", spawn)
    assert ensure_ollama("http://127.0.0.1:11434") is True
    assert spawned == [("/opt/homebrew/bin/ollama", "http://127.0.0.1:11434")]


def test_ensure_does_not_spawn_when_already_up(monkeypatch):
    from ollama_client import ensure_ollama

    monkeypatch.setattr("ollama_client.ollama_reachable", lambda host, timeout=2.0: True)

    def spawn(binary, host):
        raise AssertionError("server was already up")

    monkeypatch.setattr("ollama_client._spawn_ollama", spawn)
    assert ensure_ollama("http://127.0.0.1:11434") is True


def test_ensure_does_not_spawn_without_a_binary(monkeypatch):
    from ollama_client import ensure_ollama

    monkeypatch.setattr("ollama_client.ollama_reachable", lambda host, timeout=2.0: False)
    monkeypatch.setattr("ollama_client.ollama_binary", lambda: None)
    spawned = []
    monkeypatch.setattr(
        "ollama_client._spawn_ollama",
        lambda binary, host: spawned.append((binary, host)),
    )
    assert ensure_ollama("http://127.0.0.1:11434", timeout=0.05) is False
    assert spawned == []


def test_ensure_does_not_spawn_for_a_remote_host(monkeypatch):
    from ollama_client import ensure_ollama

    seen = []

    def reachable(host, timeout=2.0):
        seen.append(host)
        return False

    monkeypatch.setattr("ollama_client.ollama_reachable", reachable)
    monkeypatch.setattr(
        "ollama_client._spawn_ollama",
        lambda binary, host: (_ for _ in ()).throw(AssertionError("remote spawn")),
    )
    assert ensure_ollama("http://example.com:11434") is False
    assert seen == ["http://example.com:11434"]


def test_ensure_stops_waiting_when_the_process_exits(monkeypatch):
    from ollama_client import ensure_ollama

    monkeypatch.setattr("ollama_client.ollama_reachable", lambda host, timeout=2.0: False)
    monkeypatch.setattr("ollama_client.ollama_binary", lambda: "/opt/homebrew/bin/ollama")

    class _Proc:
        def poll(self):
            return 1

    monkeypatch.setattr("ollama_client._spawn_ollama", lambda binary, host: _Proc())
    assert ensure_ollama("http://127.0.0.1:11434", timeout=5) is False
