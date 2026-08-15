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
