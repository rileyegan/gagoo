from __future__ import annotations

from datetime import datetime

from accounts import AccountRegistry
from money_report import load_latest_report, run_weekly_money_report
from spend import build_weekly_money_report, format_weekly_money_report


ROWS = [
    {
        "Transaction Date": "01/06/2026",
        "Description": "LOCAL CAFE",
        "Amount": "-20.00",
        "Type": "Sale",
        "_household_category": "Dining and cafes",
        "_household_subcategory": "Restaurants and cafes",
        "_amalgamated": "Local Cafe",
    },
    {
        "Transaction Date": "01/07/2026",
        "Description": "SUPERMARKET",
        "Amount": "-50.00",
        "Type": "Sale",
        "_household_category": "Groceries (in-store)",
        "_household_subcategory": "Supermarkets",
        "_amalgamated": "Supermarket",
    },
    {
        "Transaction Date": "12/30/2025",
        "Description": "LOCAL CAFE",
        "Amount": "-10.00",
        "Type": "Sale",
        "_household_category": "Dining and cafes",
        "_household_subcategory": "Restaurants and cafes",
        "_amalgamated": "Local Cafe",
    },
]


def test_weekly_window_and_delta():
    # Wednesday 2026-01-14 → completed week is Mon 2026-01-05 .. Sun 2026-01-11
    payload = build_weekly_money_report(
        ROWS,
        account_lines=["- riley: Chase credit_card"],
        today=datetime(2026, 1, 14),
    )
    assert payload["week_start"] == "2026-01-05"
    assert payload["week_end"] == "2026-01-11"
    assert payload["total"] == 70.0
    assert payload["prior_total"] == 10.0
    assert payload["delta_vs_prior"] == 60.0
    text = format_weekly_money_report(payload)
    assert "Weekly money report" in text
    assert "Local Cafe" in text
    assert "riley: Chase" in text


def test_run_weekly_writes_files(tmp_path):
    accounts = AccountRegistry(tmp_path / "accounts.json")
    accounts.attach(
        {
            "person": "celia",
            "institution": "Ally",
            "account_kind": "checking",
            "last4": "9876",
        }
    )
    result = run_weekly_money_report(
        accounts=accounts,
        rows=ROWS,
        directory=tmp_path / "reports",
        today=datetime(2026, 1, 14),
    )
    assert result["report"]["total"] == 70.0
    latest = load_latest_report(tmp_path / "reports")
    assert latest is not None
    assert latest["purchase_count"] == 2
    assert "celia" in result["markdown"]
