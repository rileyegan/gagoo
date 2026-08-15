"""Opt-in web search. Query text leaves the machine when this runs."""

from __future__ import annotations

from typing import Callable, List, Optional

WEB_WARNING = (
    "Web search is on: query text leaves this machine (DuckDuckGo). "
    "Repo index and chat still stay local."
)


class WebSearchError(RuntimeError):
    """Search backend failed."""


SearchFn = Callable[[str, int], str]


def web_search(query: str, max_results: int = 5) -> str:
    """Live DuckDuckGo search. Tests should inject a stub instead of calling this."""
    try:
        from ddgs import DDGS
    except ImportError as exc:
        raise WebSearchError(
            "The ddgs package is not installed. pip install -r requirements.txt"
        ) from exc
    rows: List[str] = []
    try:
        with DDGS() as client:
            for item in client.text(query, max_results=max_results):
                title = item.get("title") or ""
                href = item.get("href") or ""
                body = item.get("body") or ""
                rows.append("{0}\n{1}\n{2}".format(title, href, body).strip())
    except Exception as exc:
        raise WebSearchError("Web search failed: {0}".format(exc)) from exc
    return "\n\n".join(rows) if rows else "No web results."
