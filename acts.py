"""One-line speech acts between seats.

ROUTE, DO, TRACE, EP, and FACT are the whole vocabulary. A line is a verb
plus ids from the catalog. This is the FIPA idea (a performative, then a
small content) without the 13-field envelope.
"""

from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

FACT_MAX = 800
_KEY = re.compile(r"^[a-z][a-z0-9_-]{0,31}$")
Fact = Tuple[str, str]


def clip(text: str, limit: int) -> str:
    flat = " ".join((text or "").split())
    if len(flat) <= limit:
        return flat
    if limit < 2:
        return flat[:limit]
    return flat[: limit - 1] + "…"


def _clean_line(raw: str) -> str:
    return raw.strip().strip("`").replace("*", "")


def parse_route(text: str) -> Optional[Tuple[str, List[str]]]:
    """Return ``(agent, skills)`` from the first ROUTE line, at most two skills."""
    for raw in (text or "").splitlines():
        parts = _clean_line(raw).split()
        if len(parts) < 3 or parts[0] != "ROUTE":
            continue
        return parts[1], parts[2:4]
    return None


def parse_facts(text: str) -> List[Fact]:
    found: List[Fact] = []
    for raw in (text or "").splitlines():
        line = _clean_line(raw)
        if not line.startswith("FACT "):
            continue
        pieces = line[5:].strip().split(None, 1)
        if len(pieces) != 2 or _KEY.match(pieces[0]) is None:
            continue
        value = " ".join(pieces[1].split())
        if value:
            found.append((pieces[0], value))
        if len(found) == 12:
            break
    return found


def pack_facts(pairs: Sequence[Fact], cap: int = FACT_MAX) -> str:
    lines: List[str] = []
    for key, value in pairs:
        line = "FACT {0} {1}".format(key, value)
        candidate = line if not lines else "\n".join(lines + [line])
        if len(candidate) > cap:
            break
        lines.append(line)
    return "\n".join(lines)


def trace_line(name: str, ok: bool, note: str) -> str:
    return "TRACE {0} {1} {2}".format(name, "ok" if ok else "err", note)


def ep_line(agent: str, skills: Sequence[str], traces: Sequence[dict]) -> str:
    skill = skills[0] if skills else "none"
    if not traces:
        return "EP {0} {1} none ok".format(agent, skill)
    last = traces[-1]
    flag = "ok" if last.get("ok") else "err"
    return "EP {0} {1} {2} {3}".format(agent, skill, last.get("name") or "none", flag)
