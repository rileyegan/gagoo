"""Household bank and card account registry (metadata only, never PANs)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from paths import ACCOUNTS_PATH
from store import JsonStore, StoreError

PERSONS = frozenset({"riley", "celia", "household"})
ACCOUNT_KINDS = frozenset({"credit_card", "checking", "savings", "other"})
# statement_drop = local exports into datastuff; open_banking = future provider link.
SOURCES = frozenset({"statement_drop", "open_banking"})

_LAST4_RE = re.compile(r"^\d{4}$")
# Reject anything that looks like a full card or long account number.
_FORBIDDEN_KEYS = frozenset(
    {
        "pan",
        "number",
        "card_number",
        "account_number",
        "routing_number",
        "cvv",
        "cvc",
        "pin",
        "password",
        "secret",
        "access_token",
        "refresh_token",
    }
)


class AccountError(ValueError):
    """Invalid account payload or missing account."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _clean_str(value: Any, field: str, *, required: bool = False, max_len: int = 80) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise AccountError("{0} is required".format(field))
    if len(text) > max_len:
        raise AccountError("{0} is too long (max {1})".format(field, max_len))
    return text


def sanitize_attach_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Validate attach body. Never accepts full card or account numbers."""
    if not isinstance(payload, dict):
        raise AccountError("body must be a JSON object")
    for key in payload:
        lowered = str(key).strip().lower()
        if lowered in _FORBIDDEN_KEYS:
            raise AccountError(
                "refusing to store {0}; attach institution metadata and last4 only".format(
                    key
                )
            )
    person = _clean_str(payload.get("person"), "person", required=True, max_len=32).lower()
    if person not in PERSONS:
        raise AccountError("person must be riley, celia, or household")
    kind = _clean_str(
        payload.get("account_kind") or payload.get("kind"),
        "account_kind",
        required=True,
        max_len=32,
    ).lower()
    if kind not in ACCOUNT_KINDS:
        raise AccountError(
            "account_kind must be credit_card, checking, savings, or other"
        )
    institution = _clean_str(payload.get("institution"), "institution", required=True)
    label = _clean_str(payload.get("label") or institution, "label", max_len=80)
    source = _clean_str(
        payload.get("source") or "statement_drop", "source", max_len=32
    ).lower()
    if source not in SOURCES:
        raise AccountError("source must be statement_drop or open_banking")
    last4 = _clean_str(payload.get("last4") or "", "last4", max_len=4)
    if last4 and not _LAST4_RE.match(last4):
        raise AccountError("last4 must be exactly four digits when set")
    notes = _clean_str(payload.get("notes") or "", "notes", max_len=240)
    return {
        "person": person,
        "account_kind": kind,
        "institution": institution,
        "label": label,
        "source": source,
        "last4": last4,
        "notes": notes,
    }


class AccountRegistry:
    """Local registry of who linked which bank/card (gitignored JSON)."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.store = JsonStore(
            Path(path) if path is not None else ACCOUNTS_PATH,
            default={"accounts": []},
        )

    def list_accounts(self, person: str = "") -> List[Dict[str, Any]]:
        data = self.store.read()
        rows = list(data.get("accounts") or [])
        want = person.strip().lower()
        if want:
            rows = [row for row in rows if str(row.get("person") or "") == want]
        return sorted(rows, key=lambda row: (row.get("person") or "", row.get("label") or ""))

    def attach(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        clean = sanitize_attach_payload(payload)
        now = _now()
        entry = {
            "id": "acct_{0}".format(uuid.uuid4().hex[:12]),
            "person": clean["person"],
            "account_kind": clean["account_kind"],
            "institution": clean["institution"],
            "label": clean["label"],
            "source": clean["source"],
            "last4": clean["last4"],
            "notes": clean["notes"],
            "created_at": now,
            "updated_at": now,
            "last_sync_at": "",
            "status": "linked" if clean["source"] == "statement_drop" else "pending",
        }

        def mutator(data: Dict[str, Any]) -> None:
            accounts = list(data.get("accounts") or [])
            accounts.append(entry)
            data["accounts"] = accounts

        try:
            self.store.update(mutator)
        except StoreError as exc:
            raise AccountError(str(exc)) from exc
        return entry

    def detach(self, account_id: str) -> Dict[str, Any]:
        ident = str(account_id or "").strip()
        if not ident:
            raise AccountError("account id is required")
        removed: Dict[str, Any] = {}

        def mutator(data: Dict[str, Any]) -> None:
            nonlocal removed
            accounts = list(data.get("accounts") or [])
            keep = []
            for row in accounts:
                if str(row.get("id") or "") == ident:
                    removed = dict(row)
                else:
                    keep.append(row)
            if not removed:
                raise AccountError("account not found: {0}".format(ident))
            data["accounts"] = keep

        try:
            self.store.update(mutator)
        except StoreError as exc:
            raise AccountError(str(exc)) from exc
        return removed

    def mark_synced(self, account_id: str = "", when: Optional[str] = None) -> int:
        """Stamp last_sync_at. Empty id stamps every statement_drop account."""
        stamp = when or _now()
        ident = str(account_id or "").strip()
        count = 0

        def mutator(data: Dict[str, Any]) -> None:
            nonlocal count
            accounts = list(data.get("accounts") or [])
            for row in accounts:
                if ident and str(row.get("id") or "") != ident:
                    continue
                if not ident and str(row.get("source") or "") != "statement_drop":
                    continue
                row["last_sync_at"] = stamp
                row["updated_at"] = stamp
                if row.get("status") == "pending":
                    row["status"] = "linked"
                count += 1
            data["accounts"] = accounts

        try:
            self.store.update(mutator)
        except StoreError as exc:
            raise AccountError(str(exc)) from exc
        return count

    def summary_lines(self) -> List[str]:
        rows = self.list_accounts()
        if not rows:
            return ["No accounts linked yet."]
        lines = []
        for row in rows:
            last4 = row.get("last4") or "????"
            sync = row.get("last_sync_at") or "never"
            lines.append(
                "- {0}: {1} {2} (····{3}, {4}, sync {5})".format(
                    row.get("person"),
                    row.get("institution"),
                    row.get("account_kind"),
                    last4,
                    row.get("source"),
                    sync,
                )
            )
        return lines
