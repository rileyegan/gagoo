"""Local life-domain stores and tool dispatch."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from kitchen import KITCHEN_TOOLS, KitchenStore
from life import (
    CALENDAR_TOOLS,
    EMAIL_TOOLS,
    HEALTH_TOOLS,
    HOME_TOOLS,
    SPORTS_TOOLS,
    TRAVEL_TOOLS,
    CalendarStore,
    EmailStore,
    HealthStore,
    HomeStore,
    TravelStore,
    run_gameday,
)
from ledger import LEDGER_TOOLS, Ledger
from memory import MEMORY_TOOLS, MemoryStore
from paths import STATE_DIR
from accounts import AccountError, AccountRegistry
from automations import AUTOMATION_TOOLS, AutomationError, AutomationsHub
from money_report import load_latest_markdown
from spend import FINANCE_TOOLS, SpendQuery


class ToolFlags:
    def __init__(
        self,
        repo: bool = True,
        web: bool = False,
        memory: bool = False,
        finance: bool = False,
        automations: bool = False,
        kitchen: bool = False,
        calendar: bool = False,
        email: bool = False,
        home: bool = False,
        health: bool = False,
        sports: bool = False,
        travel: bool = False,
        mcp_ollama_tools: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        self.repo = repo
        self.web = web
        self.memory = memory
        self.finance = finance
        self.automations = automations
        self.kitchen = kitchen
        self.calendar = calendar
        self.email = email
        self.home = home
        self.health = health
        self.sports = sports
        self.travel = travel
        self.mcp_ollama_tools = list(mcp_ollama_tools or [])

    def enable_assistant(self) -> None:
        self.memory = True
        self.automations = True
        self.kitchen = True
        self.calendar = True
        self.email = True
        self.home = True
        self.health = True
        self.sports = True
        self.travel = True


def domain_tool_schemas(flags: ToolFlags) -> List[Dict[str, Any]]:
    tools: List[Dict[str, Any]] = []
    if flags.memory:
        tools.extend(MEMORY_TOOLS)
    if flags.automations or flags.finance:
        tools.extend(AUTOMATION_TOOLS)
    if flags.finance:
        tools.extend(FINANCE_TOOLS)
        tools.extend(LEDGER_TOOLS)
    if flags.kitchen:
        tools.extend(KITCHEN_TOOLS)
    if flags.calendar:
        tools.extend(CALENDAR_TOOLS)
    if flags.email:
        tools.extend(EMAIL_TOOLS)
    if flags.home:
        tools.extend(HOME_TOOLS)
    if flags.health:
        tools.extend(HEALTH_TOOLS)
    if flags.sports:
        tools.extend(SPORTS_TOOLS)
    if flags.travel:
        tools.extend(TRAVEL_TOOLS)
    return tools


class DomainHub:
    def __init__(
        self,
        state_dir: Optional[Path] = None,
        spend: Optional[SpendQuery] = None,
        gameday_fn: Optional[Callable[..., str]] = None,
        ledger: Optional[Ledger] = None,
    ) -> None:
        root = Path(state_dir) if state_dir is not None else STATE_DIR
        self.state_dir = root
        self.user_text = ""
        self.memory = MemoryStore(root / "memory.json")
        self.kitchen = KitchenStore(root / "kitchen.json")
        self.calendar = CalendarStore(root / "calendar.json")
        self.email = EmailStore(root / "email.json")
        self.home = HomeStore(root / "home.json")
        self.health = HealthStore(root / "health.json")
        self.travel = TravelStore(root / "travel.json")
        self.spend = spend if spend is not None else SpendQuery()
        self.ledger = ledger if ledger is not None else Ledger()
        self.accounts = AccountRegistry(root / "accounts.json")
        self.reports_dir = root / "reports"
        self.automations = AutomationsHub(
            state_dir=root,
            accounts=self.accounts,
            spend=self.spend,
            reports_dir=self.reports_dir,
        )
        self.gameday_fn = gameday_fn

    def dispatch(self, name: str, arguments: Dict[str, Any]) -> Optional[str]:
        args = arguments or {}
        if name == "remember":
            return self.memory.remember(str(args.get("fact") or ""))
        if name == "recall":
            return self.memory.recall(str(args.get("query") or ""))
        if name == "forget":
            return self.memory.forget(
                str(args.get("id") or ""), str(args.get("query") or "")
            )
        if name == "list_automations":
            return self.automations.format_list(str(args.get("category") or ""))
        if name == "set_automation":
            try:
                enabled = args.get("enabled")
                if enabled is None:
                    raise AutomationError("enabled is required")
                row = self.automations.set_enabled(
                    str(args.get("id") or ""), bool(enabled)
                )
            except AutomationError as exc:
                return "set_automation error: {0}".format(exc)
            return "{0}: enabled={1}".format(
                row["id"], "on" if row["enabled"] else "off"
            )
        if name == "run_automation":
            try:
                result = self.automations.run(str(args.get("id") or ""))
            except AutomationError as exc:
                return "run_automation error: {0}".format(exc)
            payload = result.get("result") or {}
            markdown = payload.get("markdown")
            if markdown:
                return markdown
            return "{0}: {1}".format(result.get("id"), result.get("summary"))
        if name == "query_spend":
            return self.spend.run(args)
        if name == "best_card":
            return self.ledger.best_card(
                str(args.get("category") or ""),
                str(args.get("merchant") or ""),
            )
        if name == "missed_value":
            return self.ledger.missed_value(str(args.get("period") or ""))
        if name == "card_values":
            return self.ledger.card_values(str(args.get("year") or ""))
        if name == "ledger_status":
            return self.ledger.ledger_status()
        if name == "refresh_ledger":
            return self._refresh_ledger()
        if name == "list_accounts":
            person = str(args.get("person") or "")
            lines = self.accounts.summary_lines()
            if person.strip():
                rows = self.accounts.list_accounts(person=person)
                if not rows:
                    return "No accounts linked for {0}.".format(person.strip().lower())
                return "\n".join(
                    "- {0}: {1} {2} (····{3})".format(
                        row.get("person"),
                        row.get("institution"),
                        row.get("account_kind"),
                        row.get("last4") or "????",
                    )
                    for row in rows
                )
            return "\n".join(lines)
        if name == "attach_account":
            try:
                entry = self.accounts.attach(args)
            except AccountError as exc:
                return "attach_account error: {0}".format(exc)
            return "Linked {0} {1} for {2} (id {3}).".format(
                entry.get("institution"),
                entry.get("account_kind"),
                entry.get("person"),
                entry.get("id"),
            )
        if name == "weekly_money_report":
            mode = str(args.get("mode") or "run").strip().lower()
            if mode == "latest":
                text = load_latest_markdown(self.reports_dir)
                if not text.strip():
                    return (
                        "No weekly report saved yet. "
                        "Run automation weekly-money-report (or weekly_money_report mode=run)."
                    )
                return text
            try:
                result = self.automations.run("weekly-money-report")
            except AutomationError as exc:
                return "weekly_money_report error: {0}".format(exc)
            payload = result.get("result") or {}
            return str(payload.get("markdown") or result.get("summary") or "")
        if name == "pantry_update":
            return self.kitchen.pantry_update(
                str(args.get("name") or ""),
                args.get("qty", 1),
                str(args.get("unit") or "count"),
            )
        if name == "pantry_out":
            return self.kitchen.pantry_out(str(args.get("name") or ""))
        if name == "pantry_list":
            return self.kitchen.pantry_list(str(args.get("status") or "all"))
        if name == "import_order":
            items = args.get("items")
            if not isinstance(items, list):
                items = None
            return self.kitchen.import_order(
                items=items,
                text=str(args.get("text") or ""),
                store=str(args.get("store") or ""),
                date=str(args.get("date") or ""),
            )
        if name == "recipe_save":
            return self.kitchen.recipe_save(
                str(args.get("title") or ""),
                str(args.get("body") or ""),
                str(args.get("ingredients") or ""),
            )
        if name == "recipe_list":
            return self.kitchen.recipe_list()
        if name == "recipe_suggest":
            return self.kitchen.recipe_suggest()
        if name == "calendar_add":
            return self.calendar.add(
                str(args.get("title") or ""),
                str(args.get("date") or ""),
                str(args.get("notes") or ""),
            )
        if name == "whats_today":
            return self.calendar.whats_today(str(args.get("date") or ""))
        if name == "email_save_snippet":
            return self.email.save(
                str(args.get("body") or ""),
                str(args.get("subject") or ""),
                str(args.get("source") or ""),
            )
        if name == "email_list":
            return self.email.list_snips(str(args.get("query") or ""))
        if name == "checklist_add":
            return self.home.add(str(args.get("list") or ""), str(args.get("text") or ""))
        if name == "checklist_tick":
            return self.home.tick(
                str(args.get("list") or ""),
                str(args.get("id") or ""),
                str(args.get("text") or ""),
            )
        if name == "checklist_list":
            return self.home.list_items(str(args.get("list") or ""))
        if name == "habit_log":
            return self.health.habit(
                str(args.get("name") or ""),
                str(args.get("note") or ""),
                str(args.get("date") or ""),
            )
        if name == "health_note":
            return self.health.note(str(args.get("text") or ""))
        if name == "health_list":
            return self.health.list_all()
        if name == "sports_gameday":
            if self.gameday_fn is not None:
                return self.gameday_fn()
            return run_gameday()
        if name == "travel_pref":
            return self.travel.pref(str(args.get("key") or ""), str(args.get("value") or ""))
        return None

    def _refresh_ledger(self) -> str:
        from ledger_jobs import run_automation, user_said_yes

        if not user_said_yes(self.user_text):
            return "refresh_ledger: say yes in this message to run the refresh."
        result = run_automation(
            "ledger-inbox",
            state_dir=self.state_dir,
            immediate=True,
            db_path=self.ledger.db_path,
            benefits_path=self.ledger.benefits_path,
            today=self.ledger.today,
        )
        return result.summary
