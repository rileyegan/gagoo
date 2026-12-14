from __future__ import annotations

from io import BytesIO
from urllib.parse import urlsplit

import pytest

from web_search import FetchError, assert_public_http_url, fetch_url


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = BytesIO(body)

    def read(self, n: int = -1) -> bytes:
        return self._body.read() if n < 0 else self._body.read(n)

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, *args) -> bool:
        return False


def test_fetch_rejects_localhost():
    with pytest.raises(FetchError, match="localhost"):
        fetch_url("http://127.0.0.1:56528/v1/models", check_dns=False)
    with pytest.raises(FetchError, match="localhost"):
        assert_public_http_url("http://localhost:11434/api/chat", check_dns=False)


def test_fetch_rejects_file_scheme():
    with pytest.raises(FetchError, match="http"):
        fetch_url("file:///etc/passwd", check_dns=False)


def test_fetch_returns_body_with_injected_opener():
    def opener(req, timeout=None):
        # Compare the parsed host, not a substring: "api.weather.gov" could also
        # appear in the path or query of an address on some other host.
        assert urlsplit(req.full_url).hostname == "api.weather.gov"
        return _FakeResponse(b'{"forecast":"ok"}')

    text = fetch_url(
        "https://api.weather.gov/points/41.921,-87.702",
        opener=opener,
        check_dns=False,
    )
    assert text == '{"forecast":"ok"}'
