"""Ledger tools stay read-only and return aggregates."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from ledger import Ledger, card_facts, connect_readonly
from spend import SpendQuery

SECRET = "SECRET DESCRIPTION PAGE TEXT"
FULL_NUMBER = "4111111111111111"
PAGE = "BANK PAGE SENTENCE unique-should-not-leak"


def make_ledger(path: Path) -> None:
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE household_members (
          member_id INTEGER PRIMARY KEY,
          name TEXT
        );
        CREATE TABLE card_products (
          product_id INTEGER PRIMARY KEY,
          issuer TEXT,
          product_name TEXT
        );
        CREATE TABLE accounts (
          account_id INTEGER PRIMARY KEY,
          member_id INTEGER,
          product_id INTEGER,
          last4 TEXT,
          last_statement TEXT,
          replaced_by_account_id INTEGER
        );
        INSERT INTO household_members (member_id, name) VALUES (1, 'Riley');
        INSERT INTO card_products (product_id, issuer, product_name) VALUES
          (1, 'Chase', 'Sapphire Preferred'),
          (2, 'Chase', 'Freedom'),
          (3, 'Chase', 'Old Card');
        INSERT INTO accounts (
          account_id, member_id, product_id, last4, last_statement, replaced_by_account_id
        ) VALUES
          (1, 1, 1, '3661', '2026-09-01', NULL),
          (2, 1, 2, '1111', '2026-11-20', NULL),
          (3, 1, 3, '0000', '2020-01-01', 1);
        CREATE VIEW category_best_card AS
          SELECT 'Dining and cafes' AS household_category,
                 'Restaurants and cafes' AS household_subcategory,
                 36.5 AS category_spend,
                 'Chase Sapphire Preferred' AS best_card,
                 3.0 AS best_cents_per_dollar,
                 'Chase Freedom' AS runner_up,
                 1.5 AS runner_up_cents_per_dollar,
                 '{secret}' AS description;
        CREATE VIEW merchant_best_card AS
          SELECT 'Local Cafe' AS amalgamated_merchant,
                 36.5 AS spend,
                 'Chase Sapphire Preferred' AS best_card,
                 3.0 AS best_cents_per_dollar,
                 'Chase Freedom' AS runner_up,
                 1.5 AS runner_up_cents_per_dollar,
                 '{secret}' AS description;
        CREATE VIEW missed_value_by_category AS
          SELECT 'Dining and cafes' AS household_category,
                 'Restaurants and cafes' AS household_subcategory,
                 36.5 AS spend,
                 1.25 AS missed_value,
                 2 AS purchases_on_wrong_card,
                 '{secret}' AS description;
        CREATE VIEW missed_value_monthly AS
          SELECT '2026-01' AS year_month,
                 100.0 AS spend,
                 2.0 AS actual_value,
                 3.25 AS best_value,
                 1.25 AS missed_value,
                 '{secret}' AS description;
        CREATE VIEW card_net_value_yearly AS
          SELECT 'Chase Sapphire Preferred' AS card,
                 '2026' AS year,
                 40.0 AS rewards_earned,
                 50.0 AS credits_offered,
                 95.0 AS annual_fees_paid,
                 -5.0 AS net_value,
                 '{secret}' AS description;
        CREATE VIEW card_point_values AS
          SELECT 'Chase Sapphire Preferred' AS card,
                 'Ultimate Rewards' AS reward_currency,
                 2.0 AS cents_per_point,
                 'assumed' AS source,
                 '{secret}' AS description;
        CREATE VIEW purchases AS
          SELECT '2026-01-15' AS transaction_date,
                 '2026-01' AS year_month,
                 'Dining and cafes' AS household_category,
                 'Restaurants and cafes' AS household_subcategory,
                 'Local Cafe' AS amalgamated_merchant,
                 24.5 AS spend,
                 'Sale' AS type,
                 '{secret}' AS description,
                 '{number}' AS account_number;
        CREATE VIEW monthly_by_category AS
          SELECT '2026-01' AS year_month,
                 'Dining and cafes' AS household_category,
                 'Restaurants and cafes' AS household_subcategory,
                 24.5 AS spend,
                 1 AS purchases,
                 '{secret}' AS description;
        """.format(secret=SECRET, number=FULL_NUMBER)
    )
    conn.commit()
    conn.close()


def benefits_file(path: Path) -> None:
    path.write_text(
        """
        {
          "products": [
            {
              "issuer": "Chase",
              "product_name": "Sapphire Preferred",
              "benefits_checked_on": "2020-01-01",
              "benefits_source_url": "https://example.com/sapphire"
            },
            {
              "issuer": "Chase",
              "product_name": "Freedom",
              "benefits_checked_on": "2026-11-01",
              "benefits_source_url": "https://example.com/freedom"
            }
          ]
        }
        """,
        encoding="utf-8",
    )


def _ledger(tmp_path: Path) -> Ledger:
    db = tmp_path / "ledger.sqlite"
    benefits = tmp_path / "card-benefits.json"
    make_ledger(db)
    benefits_file(benefits)
    return Ledger(db_path=db, benefits_path=benefits, today=date(2026, 11, 26))


def _assert_public(text: str) -> None:
    assert SECRET not in text
    assert PAGE not in text
    assert FULL_NUMBER not in text
    assert "example.com" not in text


def test_readonly_open_rejects_writes(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    make_ledger(db)
    conn = connect_readonly(db)
    try:
        try:
            conn.execute(
                "INSERT INTO accounts (account_id, member_id, product_id, last4) "
                "VALUES (9, 1, 1, '9999')"
            )
            raised = False
        except sqlite3.OperationalError:
            raised = True
        assert raised
    finally:
        conn.close()


def test_aggregates_omit_descriptions_and_full_numbers(tmp_path: Path):
    ledger = _ledger(tmp_path)
    best = ledger.best_card(category="dining", merchant="cafe")
    missed = ledger.missed_value("2026-01")
    missed_cat = ledger.missed_value("category")
    values = ledger.card_values("2026")
    status = ledger.ledger_status()
    for text in (best, missed, missed_cat, values, status):
        _assert_public(text)
    assert "Chase Sapphire Preferred" in best
    assert "3.00 cents per dollar" in best
    assert "Local Cafe" in best
    assert "1.25" in missed
    assert "2 purchase(s)" in missed_cat
    assert "net -5.00" in values
    assert "card_point_values" in values
    assert "assumed" in values
    assert "3661" in status
    assert "Overdue: 1" in status
    assert "Stale card facts: 1" in status
    assert "Old Card" not in status
    assert "Freedom" in status


def test_stale_boundary_matches_ninety_days():
    benefits = {
        "products": [
            {
                "issuer": "Chase",
                "product_name": "Exact",
                "benefits_checked_on": "2026-08-28",
                "benefits_source_url": "https://example.com/exact",
            },
            {
                "issuer": "Chase",
                "product_name": "Older",
                "benefits_checked_on": "2026-08-27",
                "benefits_source_url": "https://example.com/older",
            },
        ]
    }
    facts = card_facts(benefits, date(2026, 11, 26))
    by_name = {item["product"]: item["stale"] for item in facts}
    assert by_name["Exact"] is False
    assert by_name["Older"] is True


def test_query_spend_uses_monthly_view_for_full_months(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    make_ledger(db)
    text = SpendQuery(db_path=db).run(
        {"start": "2026-01-01", "end": "2026-01-31", "rollup": "category"}
    )
    assert "24.50" in text
    assert "Dining and cafes" in text
    assert "Source: ledger.sqlite monthly_by_category." in text
    _assert_public(text)


def test_query_spend_uses_purchases_for_merchant_rollup(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    make_ledger(db)
    text = SpendQuery(db_path=db).run(
        {
            "start": "2026-01-01",
            "end": "2026-01-31",
            "rollup": "merchant",
            "merchant": "cafe",
        }
    )
    assert "Local Cafe" in text
    assert "24.50" in text
    assert "Source: ledger.sqlite purchases." in text
    _assert_public(text)


def test_query_spend_falls_back_when_database_is_missing(tmp_path: Path):
    rows = [
        {
            "Transaction Date": "2026-01-15",
            "Amount": "-10.00",
            "Type": "Sale",
            "_household_category": "Dining and cafes",
            "_household_subcategory": "Coffee and bakeries",
            "_amalgamated": "Corner Bakery",
        }
    ]
    missing = tmp_path / "missing.sqlite"
    text = SpendQuery(db_path=missing, folder_loader=lambda: rows).run(
        {"start": "2026-01-01", "end": "2026-01-31", "rollup": "merchant"}
    )
    assert "Corner Bakery" in text
    assert "Source: statements folder." in text
