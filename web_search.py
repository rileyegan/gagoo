"""Opt-in web search and public URL fetch. Query/URL text leaves the machine."""

from __future__ import annotations

import ipaddress
import socket
from typing import Any, Callable, List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

WEB_WARNING = (
    "Web search is on: query text and fetched URLs leave this machine. "
    "Repo index and chat still stay local."
)

FETCH_MAX_BYTES = 200000
FETCH_TIMEOUT = 20.0
FETCH_USER_AGENT = (
    "gagoo/0.1 (+https://github.com/rileyegan/gagoo; local Ollama agent)"
)
_BLOCKED_HOSTS = frozenset(
    {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
)
_SEARCH_BACKENDS = ("auto", "duckduckgo", "bing")


class WebSearchError(RuntimeError):
    """Search backend failed."""


class FetchError(RuntimeError):
    """Public URL fetch failed or was refused."""


SearchFn = Callable[[str, int], str]
UrlOpener = Callable[..., Any]


def web_search(query: str, max_results: int = 5) -> str:
    """Live search. Tests should inject a stub instead of calling this."""
    try:
        from ddgs import DDGS
    except ImportError as exc:
        raise WebSearchError(
            "The ddgs package is not installed. pip install -r requirements.txt"
        ) from exc
    last_error: Optional[BaseException] = None
    for backend in _SEARCH_BACKENDS:
        try:
            return _ddgs_text(DDGS, query, max_results, backend)
        except WebSearchError:
            raise
        except Exception as exc:
            last_error = exc
            continue
    raise WebSearchError("Web search failed: {0}".format(last_error)) from last_error


def _ddgs_text(ddgs_cls: Any, query: str, max_results: int, backend: str) -> str:
    rows: List[str] = []
    with ddgs_cls() as client:
        for item in client.text(query, max_results=max_results, backend=backend):
            title = item.get("title") or ""
            href = item.get("href") or ""
            body = item.get("body") or ""
            rows.append("{0}\n{1}\n{2}".format(title, href, body).strip())
    return "\n\n".join(rows) if rows else "No web results."


def _ip_is_blocked(ip: Any) -> bool:
    return bool(
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _hostname_literal_blocked(hostname: str) -> bool:
    host = hostname.strip().lower().rstrip(".")
    if host in _BLOCKED_HOSTS or host.endswith(".localhost"):
        return True
    try:
        return _ip_is_blocked(ipaddress.ip_address(host))
    except ValueError:
        return False


def assert_public_http_url(url: str, check_dns: bool = True) -> None:
    """Refuse file:, localhost, and private IPs (including after DNS)."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise FetchError(
            "Only http and https URLs are allowed, not {0}.".format(
                parsed.scheme or "a missing scheme"
            )
        )
    host = parsed.hostname
    if not host:
        raise FetchError("URL is missing a hostname.")
    if _hostname_literal_blocked(host):
        raise FetchError(
            "Refusing to fetch localhost or private addresses ({0}).".format(host)
        )
    if not check_dns:
        return
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise FetchError("Could not resolve host {0}: {1}".format(host, exc)) from exc
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _ip_is_blocked(ip):
            raise FetchError(
                "Refusing to fetch {0}: it resolves to a private address.".format(host)
            )


class _PublicRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        assert_public_http_url(newurl, check_dns=True)
        return HTTPRedirectHandler.redirect_request(
            self, req, fp, code, msg, headers, newurl
        )


def fetch_url(
    url: str,
    opener: Optional[UrlOpener] = None,
    check_dns: bool = True,
    timeout: float = FETCH_TIMEOUT,
) -> str:
    """GET one public page or JSON API. Tests should pass opener and check_dns=False."""
    assert_public_http_url(url, check_dns=check_dns)
    req = Request(
        url,
        headers={"User-Agent": FETCH_USER_AGENT, "Accept": "*/*"},
        method="GET",
    )
    open_fn = opener
    if open_fn is None:
        open_fn = build_opener(_PublicRedirectHandler()).open
    try:
        with open_fn(req, timeout=timeout) as resp:
            raw = resp.read(FETCH_MAX_BYTES + 1)
    except HTTPError as exc:
        detail = exc.read(2000).decode("utf-8", errors="replace")
        raise FetchError(
            "HTTP {0} fetching {1}: {2}".format(exc.code, url, detail[:500])
        ) from exc
    except URLError as exc:
        raise FetchError("Could not fetch {0}: {1}".format(url, exc.reason)) from exc
    except FetchError:
        raise
    except Exception as exc:
        raise FetchError("Could not fetch {0}: {1}".format(url, exc)) from exc
    truncated = len(raw) > FETCH_MAX_BYTES
    text = raw[:FETCH_MAX_BYTES].decode("utf-8", errors="replace")
    if truncated:
        text += "\n\n[truncated after {0} bytes]".format(FETCH_MAX_BYTES)
    return text
