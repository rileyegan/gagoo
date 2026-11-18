from __future__ import annotations

import pytest

from accounts import AccountRegistry
from automations import AutomationError, AutomationsHub
from spend import SpendQuery


ROWS = [
    {
        "Transaction Date": "01/06/2026",
        "Description": "LOCAL CAFE",
        "Amount": "-20.00",
        "Type": "Sale",
        "_household_category": "Dining and cafes",
        "_household_subcategory": "Restaurants and cafes",
        "_amalgamated": "Local Cafe",
    }
]


def test_catalog_includes_weekly_money(tmp_path):
    hub = AutomationsHub(state_dir=tmp_path)
    rows = hub.list_automations()
    ids = [row["id"] for row in rows]
    assert "weekly-money-report" in ids
    money = hub.list_automations(category="money")
    assert money and money[0]["enabled"] is True


def test_run_weekly_money_automation(tmp_path):
    accounts = AccountRegistry(tmp_path / "accounts.json")
    accounts.attach(
        {
            "person": "riley",
            "institution": "Chase",
            "account_kind": "credit_card",
            "last4": "1111",
        }
    )
    hub = AutomationsHub(
        state_dir=tmp_path,
        accounts=accounts,
        spend=SpendQuery(rows_loader=lambda: ROWS),
        reports_dir=tmp_path / "reports",
    )
    result = hub.run("weekly-money-report")
    assert result["status"] == "ok"
    assert result["id"] == "weekly-money-report"
    assert "result" in result
    listed = hub.list_automations()[0]
    assert listed["last_status"] == "ok"
    assert listed["last_run_at"]


def test_disable_blocks_due_but_force_runs(tmp_path):
    hub = AutomationsHub(
        state_dir=tmp_path,
        spend=SpendQuery(rows_loader=lambda: ROWS),
        reports_dir=tmp_path / "reports",
    )
    hub.set_enabled("weekly-money-report", False)
    assert hub.run_due() == []
    result = hub.run("weekly-money-report", force=True)
    assert result["status"] == "ok"


def test_unknown_automation(tmp_path):
    hub = AutomationsHub(state_dir=tmp_path)
    with pytest.raises(AutomationError, match="unknown"):
        hub.run("not-a-real-job")
