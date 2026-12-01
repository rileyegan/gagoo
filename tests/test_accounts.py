from __future__ import annotations

import pytest

from accounts import AccountError, AccountRegistry


def test_attach_list_detach(tmp_path):
    registry = AccountRegistry(tmp_path / "accounts.json")
    entry = registry.attach(
        {
            "person": "riley",
            "institution": "Chase",
            "account_kind": "credit_card",
            "last4": "1234",
            "label": "Riley Sapphire",
        }
    )
    assert entry["id"].startswith("acct_")
    assert entry["status"] == "linked"
    rows = registry.list_accounts(person="riley")
    assert len(rows) == 1
    assert rows[0]["last4"] == "1234"
    removed = registry.detach(entry["id"])
    assert removed["institution"] == "Chase"
    assert registry.list_accounts() == []


def test_rejects_full_card_fields(tmp_path):
    registry = AccountRegistry(tmp_path / "accounts.json")
    with pytest.raises(AccountError, match="refusing"):
        registry.attach(
            {
                "person": "celia",
                "institution": "Amex",
                "account_kind": "credit_card",
                "card_number": "do-not-store",
            }
        )
    with pytest.raises(AccountError, match="four digits"):
        registry.attach(
            {
                "person": "celia",
                "institution": "Amex",
                "account_kind": "credit_card",
                "last4": "12",
            }
        )


def test_summary_when_empty(tmp_path):
    registry = AccountRegistry(tmp_path / "accounts.json")
    assert registry.summary_lines() == ["No accounts linked yet."]
