"""In-app Automations feature: catalog, enable/disable, run, last-run state.

The weekly household money report is one built-in automation. More jobs can
register in BUILTIN_AUTOMATIONS without going through Cursor.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from paths import AUTOMATIONS_PATH, REPORTS_DIR, STATE_DIR
from store import JsonStore, StoreError

RunFn = Callable[["AutomationsHub", Dict[str, Any]], Dict[str, Any]]


class AutomationError(RuntimeError):
    """An automation could not be listed, configured, or run."""


@dataclass(frozen=True)
class AutomationSpec:
    id: str
    title: str
    description: str
    schedule: str
    category: str
    run_fn: RunFn


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _run_weekly_money_report(
    hub: "AutomationsHub", arguments: Dict[str, Any]
) -> Dict[str, Any]:
    from accounts import AccountRegistry
    from money_report import MoneyReportError, run_weekly_money_report
    from spend import SpendQuery

    accounts = hub.accounts if hub.accounts is not None else AccountRegistry(
        hub.state_dir / "accounts.json"
    )
    spend = hub.spend if hub.spend is not None else SpendQuery()
    reports_dir = hub.reports_dir if hub.reports_dir is not None else hub.state_dir / "reports"
    try:
        result = run_weekly_money_report(
            accounts=accounts,
            spend=spend,
            directory=reports_dir,
            top_n=int(arguments.get("top_n") or 8),
        )
    except MoneyReportError as exc:
        raise AutomationError(str(exc)) from exc
    report = result["report"]
    summary = "Week {0} to {1}: {2:.2f} across {3} purchase(s).".format(
        report.get("week_start"),
        report.get("week_end"),
        float(report.get("total") or 0),
        int(report.get("purchase_count") or 0),
    )
    return {
        "summary": summary,
        "markdown": result["markdown"],
        "report": report,
        "paths": result["paths"],
    }


BUILTIN_AUTOMATIONS: List[AutomationSpec] = [
    AutomationSpec(
        id="weekly-money-report",
        title="Weekly money report",
        description=(
            "Builds the last completed Mon–Sun household spend summary "
            "(categories, merchants, vs prior week) plus linked-account status. "
            "Uses local statement aggregates; never stores full card numbers."
        ),
        schedule="weekly Monday 09:00",
        category="money",
        run_fn=_run_weekly_money_report,
    ),
]


LIST_AUTOMATIONS_TOOL = {
    "type": "function",
    "function": {
        "name": "list_automations",
        "description": (
            "List gagoo in-app automations (id, title, schedule, enabled, last run). "
            "The weekly money report is one of these."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Optional filter, e.g. money",
                },
            },
        },
    },
}

RUN_AUTOMATION_TOOL = {
    "type": "function",
    "function": {
        "name": "run_automation",
        "description": (
            "Run one gagoo automation by id (for example weekly-money-report). "
            "Prefer this over inventing totals."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "id": {
                    "type": "string",
                    "description": "Automation id from list_automations",
                },
            },
            "required": ["id"],
        },
    },
}

SET_AUTOMATION_TOOL = {
    "type": "function",
    "function": {
        "name": "set_automation",
        "description": "Enable or disable a gagoo automation by id.",
        "parameters": {
            "type": "object",
            "properties": {
                "id": {"type": "string"},
                "enabled": {"type": "boolean"},
            },
            "required": ["id", "enabled"],
        },
    },
}

AUTOMATION_TOOLS = [LIST_AUTOMATIONS_TOOL, RUN_AUTOMATION_TOOL, SET_AUTOMATION_TOOL]


class AutomationsHub:
    """Catalog + persisted enable/last-run state for in-app automations."""

    def __init__(
        self,
        state_dir: Optional[Path] = None,
        path: Optional[Path] = None,
        accounts: Any = None,
        spend: Any = None,
        reports_dir: Optional[Path] = None,
        specs: Optional[List[AutomationSpec]] = None,
    ) -> None:
        self.state_dir = Path(state_dir) if state_dir is not None else STATE_DIR
        store_path = Path(path) if path is not None else (
            self.state_dir / "automations.json"
            if state_dir is not None
            else AUTOMATIONS_PATH
        )
        self.store = JsonStore(store_path, default={"items": {}})
        self.accounts = accounts
        self.spend = spend
        self.reports_dir = (
            Path(reports_dir)
            if reports_dir is not None
            else (self.state_dir / "reports" if state_dir is not None else REPORTS_DIR)
        )
        self._specs = {
            spec.id: spec for spec in (specs if specs is not None else BUILTIN_AUTOMATIONS)
        }

    def get_spec(self, automation_id: str) -> AutomationSpec:
        ident = str(automation_id or "").strip()
        spec = self._specs.get(ident)
        if spec is None:
            raise AutomationError("unknown automation: {0}".format(ident))
        return spec

    def _item_state(self, automation_id: str) -> Dict[str, Any]:
        data = self.store.read()
        items = data.get("items") or {}
        row = items.get(automation_id) or {}
        if not isinstance(row, dict):
            row = {}
        enabled = row.get("enabled")
        if enabled is None:
            enabled = True
        return {
            "enabled": bool(enabled),
            "last_run_at": str(row.get("last_run_at") or ""),
            "last_status": str(row.get("last_status") or ""),
            "last_summary": str(row.get("last_summary") or ""),
        }

    def _write_item(self, automation_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        updated: Dict[str, Any] = {}

        def mutator(data: Dict[str, Any]) -> None:
            nonlocal updated
            items = dict(data.get("items") or {})
            current = dict(items.get(automation_id) or {})
            current.update(patch)
            items[automation_id] = current
            data["items"] = items
            updated = current

        try:
            self.store.update(mutator)
        except StoreError as exc:
            raise AutomationError(str(exc)) from exc
        return updated

    def list_automations(self, category: str = "") -> List[Dict[str, Any]]:
        want = category.strip().lower()
        rows: List[Dict[str, Any]] = []
        for spec in sorted(self._specs.values(), key=lambda item: item.id):
            if want and spec.category.lower() != want:
                continue
            state = self._item_state(spec.id)
            rows.append(
                {
                    "id": spec.id,
                    "title": spec.title,
                    "description": spec.description,
                    "schedule": spec.schedule,
                    "category": spec.category,
                    "enabled": state["enabled"],
                    "last_run_at": state["last_run_at"],
                    "last_status": state["last_status"],
                    "last_summary": state["last_summary"],
                }
            )
        return rows

    def set_enabled(self, automation_id: str, enabled: bool) -> Dict[str, Any]:
        self.get_spec(automation_id)
        self._write_item(automation_id, {"enabled": bool(enabled)})
        for row in self.list_automations():
            if row["id"] == automation_id:
                return row
        raise AutomationError("unknown automation: {0}".format(automation_id))

    def run(
        self,
        automation_id: str,
        arguments: Optional[Dict[str, Any]] = None,
        *,
        force: bool = True,
    ) -> Dict[str, Any]:
        spec = self.get_spec(automation_id)
        state = self._item_state(spec.id)
        if not force and not state["enabled"]:
            raise AutomationError(
                "automation {0} is disabled; enable it or pass force".format(spec.id)
            )
        started = _now()
        try:
            payload = spec.run_fn(self, arguments or {})
            summary = str(payload.get("summary") or "ok")
            self._write_item(
                spec.id,
                {
                    "last_run_at": started,
                    "last_status": "ok",
                    "last_summary": summary[:500],
                },
            )
            return {
                "id": spec.id,
                "title": spec.title,
                "status": "ok",
                "ran_at": started,
                "summary": summary,
                "result": payload,
            }
        except Exception as exc:
            self._write_item(
                spec.id,
                {
                    "last_run_at": started,
                    "last_status": "error",
                    "last_summary": str(exc)[:500],
                },
            )
            if isinstance(exc, AutomationError):
                raise
            raise AutomationError(str(exc)) from exc

    def run_due(self) -> List[Dict[str, Any]]:
        """Run every enabled automation (used by the schedule runner)."""
        results: List[Dict[str, Any]] = []
        for row in self.list_automations():
            if not row.get("enabled"):
                continue
            results.append(self.run(str(row["id"]), force=True))
        return results

    def format_list(self, category: str = "") -> str:
        rows = self.list_automations(category=category)
        if not rows:
            return "No automations registered."
        lines = ["Gagoo automations:"]
        for row in rows:
            enabled = "on" if row.get("enabled") else "off"
            last = row.get("last_run_at") or "never"
            lines.append(
                "- {0} [{1}] ({2}, {3}) last={4}".format(
                    row.get("id"),
                    enabled,
                    row.get("schedule"),
                    row.get("category"),
                    last,
                )
            )
            if row.get("last_summary"):
                lines.append("  {0}".format(row.get("last_summary")))
        return "\n".join(lines)
