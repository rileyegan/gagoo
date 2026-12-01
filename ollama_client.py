"""HTTP client for a local Ollama server (no extra HTTP library)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from paths import DEFAULT_EMBED_MODEL, DEFAULT_MODEL, OLLAMA_HOST

# Shown in the desktop window. The terminal command stays out of that window.
DESKTOP_MODEL_UNAVAILABLE = "The local model is not available."
_LOOPBACK = {"127.0.0.1", "localhost", "::1"}
_BINARY_CANDIDATES = (
    "/opt/homebrew/bin/ollama",
    "/usr/local/bin/ollama",
    "/Applications/Ollama.app/Contents/Resources/ollama",
)
_start_lock = threading.Lock()


class OllamaError(RuntimeError):
    """Ollama is unreachable or returned an error."""


# Injected in tests: (Request, timeout) -> http response with .read() and .__enter__
UrlOpener = Callable[..., Any]


class OllamaClient:
    def __init__(
        self,
        host: str = OLLAMA_HOST,
        model: str = DEFAULT_MODEL,
        embed_model: str = DEFAULT_EMBED_MODEL,
        timeout: float = 120.0,
        opener: Optional[UrlOpener] = None,
        autostart: bool = False,
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.timeout = timeout
        self.autostart = autostart
        self._opener = opener or urlopen

    def _post(self, route: str, payload: Dict[str, Any], retried: bool = False) -> Dict[str, Any]:
        url = self.host + route
        body = json.dumps(payload).encode("utf-8")
        req = Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with self._opener(req, timeout=self.timeout) as resp:
                raw = resp.read()
        except HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise OllamaError(
                "Ollama HTTP {0} at {1}: {2}".format(exc.code, url, detail)
            ) from exc
        except URLError as exc:
            if self.autostart and not retried and _loopback_host(self.host):
                if ensure_ollama(self.host):
                    return self._post(route, payload, retried=True)
                raise OllamaError(DESKTOP_MODEL_UNAVAILABLE) from exc
            raise OllamaError(
                "Cannot reach Ollama at {0}. Is `ollama serve` running?".format(
                    self.host
                )
            ) from exc
        try:
            return json.loads(raw.decode("utf-8"))
        except json.JSONDecodeError as exc:
            raise OllamaError("Ollama returned non-JSON from {0}.".format(url)) from exc

    def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
            "stream": False,
        }
        if tools:
            payload["tools"] = tools
        data = self._post("/api/chat", payload)
        message = data.get("message")
        if not isinstance(message, dict):
            raise OllamaError("Ollama chat response missing 'message'.")
        return message

    def embed(self, text: str, model: Optional[str] = None) -> List[float]:
        payload = {
            "model": model or self.embed_model,
            "prompt": text,
        }
        data = self._post("/api/embeddings", payload)
        vec = data.get("embedding")
        if not isinstance(vec, list) or not vec:
            raise OllamaError("Ollama embeddings response missing 'embedding'.")
        return [float(x) for x in vec]


def _loopback_host(host: str) -> bool:
    parsed = urlparse(host)
    return (parsed.hostname or "") in _LOOPBACK


def ollama_binary() -> Optional[str]:
    """The ollama executable, including paths a Finder-launched app cannot see."""
    found = shutil.which("ollama")
    if found:
        return found
    for candidate in _BINARY_CANDIDATES:
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def _spawn_ollama(binary: str, host: str) -> subprocess.Popen:
    """Start `ollama serve` with no window and no tie to this process."""
    parsed = urlparse(host)
    hostname = parsed.hostname or "127.0.0.1"
    port = parsed.port or 11434
    if ":" in hostname:
        bind = "[{0}]:{1}".format(hostname, port)
    else:
        bind = "{0}:{1}".format(hostname, port)
    env = os.environ.copy()
    env["OLLAMA_HOST"] = bind
    return subprocess.Popen(
        [binary, "serve"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=env,
        start_new_session=True,
        close_fds=True,
    )


def ensure_ollama(host: str = OLLAMA_HOST, timeout: float = 8.0) -> bool:
    """True when a loopback Ollama server is answering. Starts one if it is down.

    A host that is not loopback is only checked. Quitting gagoo leaves the
    server running.
    """
    if not _loopback_host(host):
        return ollama_reachable(host)
    if ollama_reachable(host, timeout=0.5):
        return True
    with _start_lock:
        if ollama_reachable(host, timeout=0.5):
            return True
        binary = ollama_binary()
        if not binary:
            return False
        proc = _spawn_ollama(binary, host)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if ollama_reachable(host, timeout=0.4):
                return True
            if proc.poll() is not None:
                return ollama_reachable(host, timeout=0.4)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(0.2, remaining))
    return False


def ollama_reachable(host: str, timeout: float = 2.0) -> bool:
    """True when the local Ollama server answers /api/tags."""
    from urllib.request import urlopen

    url = host.rstrip("/") + "/api/tags"
    try:
        with urlopen(url, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            return 200 <= int(status) < 300
    except Exception:
        return False
