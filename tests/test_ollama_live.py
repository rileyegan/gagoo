from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from indexer import build_index, search_index
from ollama_client import OllamaClient, OllamaError
from paths import DEFAULT_EMBED_MODEL, DEFAULT_MODEL, OLLAMA_HOST
from roots import load_roots

pytestmark = pytest.mark.ollama


def _ollama_available():
    return shutil.which("ollama") is not None


def _model_present(tag: str) -> bool:
    proc = subprocess.run(["ollama", "list"], capture_output=True, text=True)
    if proc.returncode != 0:
        return False
    return tag.split(":")[0] in proc.stdout


def test_live_chat_roundtrip():
    if not _ollama_available():
        pytest.skip("ollama binary not installed")
    if not _model_present(DEFAULT_MODEL):
        pytest.skip("{0} is not pulled".format(DEFAULT_MODEL))
    client = OllamaClient(host=OLLAMA_HOST, model=DEFAULT_MODEL, timeout=180)
    try:
        message = client.chat(
            [
                {"role": "system", "content": "Reply with the single word pong."},
                {"role": "user", "content": "ping"},
            ]
        )
    except OllamaError as exc:
        pytest.skip(str(exc))
    assert "pong" in (message.get("content") or "").lower()


def test_live_embed_and_search(roots_file):
    if not _ollama_available():
        pytest.skip("ollama binary not installed")
    if not _model_present(DEFAULT_EMBED_MODEL):
        pytest.skip("{0} is not pulled".format(DEFAULT_EMBED_MODEL))
    client = OllamaClient(host=OLLAMA_HOST, timeout=180)
    try:
        roots = load_roots(roots_file)
        index = build_index(roots, client.embed, DEFAULT_EMBED_MODEL)
        hits = search_index(index, "pipeline-widget-42", client.embed, top_k=3)
    except OllamaError as exc:
        pytest.skip(str(exc))
    assert hits
    assert "pipeline-widget-42" in (hits[0].get("text") or "")
