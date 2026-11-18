"""HTTP helpers for household money APIs (accounts + weekly report)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

from accounts import AccountError, AccountRegistry
from automations import AutomationError, AutomationsHub
from money_report import load_latest_markdown, load_latest_report
from spend import SpendQuery

BindResult = Tuple[int, str, bytes]
RowsLoader = Callable[[], Any]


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
        raise AccountError("invalid json") from exc
    if not isinstance(data, dict):
        raise AccountError("invalid json")
    return data


class FinanceApi:
    """Token-gated money routes used by ServeApp (not Cursor)."""

    def __init__(
        self,
        accounts: Optional[AccountRegistry] = None,
        spend: Optional[SpendQuery] = None,
        reports_dir: Optional[Path] = None,
        automations: Optional[AutomationsHub] = None,
    ) -> None:
        self.accounts = accounts if accounts is not None else AccountRegistry()
        self.spend = spend if spend is not None else SpendQuery()
        self.reports_dir = reports_dir
        self.automations = automations
        if self.automations is None:
            self.automations = AutomationsHub(
                accounts=self.accounts,
                spend=self.spend,
                reports_dir=reports_dir,
            )

    def handle(
        self,
        method: str,
        path: str,
        body: bytes,
    ) -> Optional[BindResult]:
        parsed = urlparse(path)
        route = parsed.path or "/"
        query = parse_qs(parsed.query or "")

        if method == "GET" and route == "/api/accounts":
            person = ""
            if "person" in query and query["person"]:
                person = str(query["person"][0] or "")
            return _json(200, {"accounts": self.accounts.list_accounts(person=person)})

        if method == "POST" and route == "/api/accounts":
            try:
                entry = self.accounts.attach(_read_json(body))
            except AccountError as exc:
                return _json(400, {"error": str(exc)})
            return _json(200, {"account": entry})

        if method == "DELETE" and route.startswith("/api/accounts/"):
            account_id = route[len("/api/accounts/") :].strip("/")
            try:
                removed = self.accounts.detach(account_id)
            except AccountError as exc:
                return _json(404 if "not found" in str(exc) else 400, {"error": str(exc)})
            return _json(200, {"removed": removed})

        if method == "GET" and route == "/api/money/weekly-report":
            payload = load_latest_report(self.reports_dir)
            if payload is None:
                return _json(404, {"error": "no weekly report yet; POST /api/money/weekly-report/run"})
            return _json(
                200,
                {
                    "report": payload,
                    "markdown": load_latest_markdown(self.reports_dir),
                },
            )

        if method == "POST" and route == "/api/money/weekly-report/run":
            try:
                ran = self.automations.run("weekly-money-report")
            except AutomationError as exc:
                return _json(400, {"error": str(exc)})
            except Exception as exc:
                return _json(500, {"error": str(exc)})
            payload = ran.get("result") or {}
            return _json(
                200,
                {
                    "automation_id": "weekly-money-report",
                    "report": payload.get("report"),
                    "markdown": payload.get("markdown"),
                    "paths": payload.get("paths"),
                    "summary": ran.get("summary"),
                },
            )

        return None
