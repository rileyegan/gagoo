from __future__ import annotations

from datetime import datetime

from spend import SpendQuery, format_spend_report, spend_amount
from tools import ToolDispatcher, enabled_tools, tool_names
from domains import DomainHub, ToolFlags


ROWS = [
    {
        "Transaction Date": "01/15/2026",
        "Description": "LOCAL CAFE DOWNTOWN",
        "Amount": "-24.50",
        "Type": "Sale",
        "_household_category": "Dining and cafes",
        "_household_subcategory": "Restaurants and cafes",
        "_amalgamated": "Local Cafe",
    },
    {
        "Transaction Date": "01/20/2026",
        "Description": "SUPERMARKET 12",
        "Amount": "-80.00",
        "Type": "Sale",
        "_household_category": "Groceries (in-store)",
        "_household_subcategory": "Supermarkets",
        "_amalgamated": "Supermarket",
    },
    {
        "Transaction Date": "01/22/2026",
        "Description": "LOCAL CAFE DOWNTOWN",
        "Amount": "-12.00",
        "Type": "Sale",
        "_household_category": "Dining and cafes",
        "_household_subcategory": "Restaurants and cafes",
        "_amalgamated": "Local Cafe",
    },
    {
        "Transaction Date": "01/25/2026",
        "Description": "Payment Thank You-Shop",
        "Amount": "200.00",
        "Type": "Payment",
        "_household_category": "Credit card payments",
        "_household_subcategory": "Chase card payments",
        "_amalgamated": "Payment Thank You",
    },
]


def test_payments_are_not_spend():
    assert spend_amount(ROWS[-1]) == 0.0
    assert spend_amount(ROWS[0]) == 24.5


def test_query_spend_category_rollup():
    text = format_spend_report(
        ROWS,
        start="2026-01-01",
        end="2026-01-31",
        rollup="category",
        today=datetime(2026, 2, 1),
    )
    assert "116.50" in text
    assert "Dining and cafes" in text
    assert "Groceries (in-store)" in text
    assert "Credit card payments" not in text


def test_query_spend_filters_and_merchant_rollup():
    text = format_spend_report(
        ROWS,
        start="2026-01-01",
        end="2026-01-31",
        category="dining",
        rollup="merchant",
        today=datetime(2026, 2, 1),
    )
    assert "Local Cafe" in text
    assert "36.50" in text
    assert "Supermarket" not in text


def test_spend_tool_on_dispatcher(tmp_path):
    hub = DomainHub(state_dir=tmp_path, spend=SpendQuery(rows_loader=lambda: ROWS))
    flags = ToolFlags(repo=False, finance=True)
    names = tool_names(enabled_tools(flags=flags))
    assert "query_spend" in names
    assert "weekly_money_report" in names
    assert "attach_account" in names
    assert "list_accounts" in names
    assert "list_automations" in names
    assert "run_automation" in names
    dispatcher = ToolDispatcher(embed_fn=lambda text: [1.0], hub=hub)
    listed = dispatcher.dispatch("list_automations", {"category": "money"})
    assert "weekly-money-report" in listed
    out = dispatcher.dispatch(
        "query_spend",
        {"start": "2026-01-01", "end": "2026-01-31", "rollup": "merchant"},
    )
    assert "Local Cafe" in out
    assert "Supermarket" in out
    linked = dispatcher.dispatch(
        "attach_account",
        {
            "person": "celia",
            "institution": "Ally",
            "account_kind": "checking",
            "last4": "5555",
        },
    )
    assert "Ally" in linked
    listed = dispatcher.dispatch("list_accounts", {"person": "celia"})
    assert "Ally" in listed
    report = dispatcher.dispatch(
        "run_automation", {"id": "weekly-money-report"}
    )
    assert "Weekly money report" in report
    report2 = dispatcher.dispatch("weekly_money_report", {"mode": "run"})
    assert "Weekly money report" in report2
