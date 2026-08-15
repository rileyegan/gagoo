"""HTTP client for a local Ollama server (no extra HTTP library)."""

from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from paths import DEFAULT_EMBED_MODEL, DEFAULT_MODEL, OLLAMA_HOST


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
    ) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.embed_model = embed_model
        self.timeout = timeout
        self._opener = opener or urlopen

    def _post(self, route: str, payload: Dict[str, Any]) -> Dict[str, Any]:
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
