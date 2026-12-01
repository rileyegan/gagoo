"""HTTP helpers for the in-app Automations feature."""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from automations import AutomationError, AutomationsHub

BindResult = Tuple[int, str, bytes]


def _json(status: int, payload: Dict[str, Any]) -> BindResult:
    return (
        status,
        "application/json; charset=utf-8",
        json.dumps(payload).encode("utf-8"),
    )


def _read_json(body: bytes) -> Dict[str, Any]:
    try:
        data = json.loads(body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AutomationError("invalid json") from exc
    if not isinstance(data, dict):
        raise AutomationError("invalid json")
    return data


class AutomationsApi:
    """Token-gated automations routes used by ServeApp."""

    def __init__(self, hub: Optional[AutomationsHub] = None) -> None:
        self.hub = hub if hub is not None else AutomationsHub()

    def handle(
        self,
        method: str,
        path: str,
        body: bytes,
    ) -> Optional[BindResult]:
        parsed = urlparse(path)
        route = parsed.path or "/"
        query = parse_qs(parsed.query or "")

        if method == "GET" and route == "/api/automations":
            category = ""
            if "category" in query and query["category"]:
                category = str(query["category"][0] or "")
            return _json(200, {"automations": self.hub.list_automations(category=category)})

        if method == "POST" and route.startswith("/api/automations/") and route.endswith("/run"):
            middle = route[len("/api/automations/") : -len("/run")].strip("/")
            try:
                args = _read_json(body) if body else {}
                result = self.hub.run(middle, args)
            except AutomationError as exc:
                return _json(400, {"error": str(exc)})
            return _json(200, result)

        if method == "PATCH" and route.startswith("/api/automations/"):
            automation_id = route[len("/api/automations/") :].strip("/")
            if not automation_id or "/" in automation_id:
                return _json(404, {"error": "not found"})
            try:
                payload = _read_json(body)
                if "enabled" not in payload:
                    raise AutomationError("enabled is required")
                row = self.hub.set_enabled(automation_id, bool(payload.get("enabled")))
            except AutomationError as exc:
                return _json(400, {"error": str(exc)})
            return _json(200, {"automation": row})

        return None
