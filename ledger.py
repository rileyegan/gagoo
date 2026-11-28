"""Read-only aggregates from datastuff's ledger database.

The connection uses SQLite's read-only URI. Tool text is totals, counts,
and card or account names. Statement descriptions and benefit-page captures
are never selected.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

STALE_CARD_DAYS = 90
STATEMENT_DUE_DAYS = 45
CARD_REVIEW_LIST = "card review"

_BEST_CATEGORY_SQL = """
SELECT household_category, household_subcategory, category_spend,
       best_card, best_cents_per_dollar, runner_up, runner_up_cents_per_dollar
FROM category_best_card
WHERE lower(household_category || ' ' || ifnull(household_subcategory, '')) LIKE ?
ORDER BY category_spend DESC
LIMIT 8
"""

_BEST_MERCHANT_SQL = """
SELECT amalgamated_merchant, spend, best_card, best_cents_per_dollar,
       runner_up, runner_up_cents_per_dollar
FROM merchant_best_card
WHERE lower(amalgamated_merchant) LIKE ?
ORDER BY spend DESC
LIMIT 8
"""

_MISSED_CATEGORY_SQL = """
SELECT household_category, household_subcategory, spend, missed_value,
       purchases_on_wrong_card
FROM missed_value_by_category
WHERE lower(household_category || ' ' || ifnull(household_subcategory, '')) LIKE ?
ORDER BY missed_value DESC
LIMIT 12
"""

_MISSED_MONTH_SQL = """
SELECT year_month, spend, actual_value, best_value, missed_value
FROM missed_value_monthly
WHERE year_month >= ? AND year_month <= ?
ORDER BY year_month
LIMIT 24
"""

_CARD_YEAR_SQL = """
SELECT card, year, rewards_earned, credits_offered, annual_fees_paid, net_value
FROM card_net_value_yearly
WHERE year = ?
ORDER BY card
"""

_POINT_SQL = """
SELECT card, reward_currency, cents_per_point, source
FROM card_point_values
ORDER BY card
"""

_ACCOUNTS_SQL = """
SELECT m.name AS member, p.issuer AS issuer, p.product_name AS product_name,
       a.last4 AS last4, a.last_statement AS last_statement
FROM accounts a
JOIN household_members m ON m.member_id = a.member_id
JOIN card_products p ON p.product_id = a.product_id
WHERE a.replaced_by_account_id IS NULL
ORDER BY m.name, p.issuer, a.last4
"""

_PURCHASE_SQL = """
SELECT transaction_date, year_month, household_category, household_subcategory,
       amalgamated_merchant, spend, type
FROM purchases
"""

_MONTHLY_SQL = """
SELECT year_month, household_category, household_subcategory, spend, purchases
FROM monthly_by_category
WHERE year_month >= ? AND year_month <= ?
"""


def connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Open a ledger database so writes fail."""
    path = Path(db_path).resolve()
    uri = "{0}?mode=ro".format(path.as_uri())
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def _like(text: str) -> str:
    cleaned = (text or "").replace("\\", "").replace("%", "").replace("_", "").strip().lower()
    return "%{0}%".format(cleaned)


def _money(value: Any) -> str:
    try:
        return "{0:.2f}".format(float(value))
    except (TypeError, ValueError):
        return "0.00"


def _cents(value: Any) -> str:
    try:
        return "{0:.2f}".format(float(value))
    except (TypeError, ValueError):
        return "0.00"


def _int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def last4_only(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) >= 4:
        return digits[-4:]
    return digits


def _rows(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> List[sqlite3.Row]:
    return list(conn.execute(sql, params))


def _category_label(row: sqlite3.Row) -> str:
    parent = str(row["household_category"] or "").strip()
    sub = str(row["household_subcategory"] or "").strip()
    if parent and sub:
        return "{0} · {1}".format(parent, sub)
    return parent or sub or "Uncategorized"


def _card_name(issuer: str, product: str) -> str:
    return "{0} {1}".format(issuer.strip(), product.strip()).strip()


def datastuff_root() -> Optional[Path]:
    from roots import RootsError, load_roots
    from spend import datastuff_root_from_roots

    try:
        roots = load_roots()
    except RootsError:
        roots = []
    return datastuff_root_from_roots(roots)


def default_db_path() -> Optional[Path]:
    root = datastuff_root()
    if root is None:
        return None
    return root / "statements-amended" / "ledger.sqlite"


def default_benefits_path() -> Optional[Path]:
    root = datastuff_root()
    if root is None:
        return None
    return root / "scripts" / "card-benefits.json"


def load_benefits(path: Optional[Path]) -> Dict[str, Any]:
    if path is None or not Path(path).is_file():
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def card_facts(benefits: Dict[str, Any], today: date, max_age_days: int = STALE_CARD_DAYS) -> List[Dict[str, Any]]:
    """Stale flags from benefits_checked_on. No page text."""
    products = benefits.get("products") or []
    out: List[Dict[str, Any]] = []
    if not isinstance(products, list):
        return out
    for product in products:
        if not isinstance(product, dict):
            continue
        issuer = str(product.get("issuer") or "").strip()
        name = str(product.get("product_name") or "").strip()
        checked = str(product.get("benefits_checked_on") or benefits.get("checked_on") or "").strip()
        age: Optional[int]
        try:
            age = (today - date.fromisoformat(checked)).days if checked else None
        except ValueError:
            age = None
        out.append(
            {
                "card": _card_name(issuer, name),
                "issuer": issuer,
                "product": name,
                "checked_on": checked or "never",
                "age_days": age,
                "stale": age is None or age > max_age_days,
                "url": str(product.get("benefits_source_url") or "").strip(),
            }
        )
    return out


def known_card_names(benefits: Dict[str, Any]) -> List[str]:
    names = []
    for fact in card_facts(benefits, date.today()):
        if fact["card"] and fact["card"] not in names:
            names.append(fact["card"])
    return names


class Ledger:
    def __init__(
        self,
        db_path: Optional[Path] = None,
        benefits_path: Optional[Path] = None,
        today: Optional[date] = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else None
        self.benefits_path = Path(benefits_path) if benefits_path is not None else None
        self.today = today or date.today()

    def resolved_db(self) -> Optional[Path]:
        if self.db_path is not None:
            return self.db_path
        return default_db_path()

    def resolved_benefits(self) -> Optional[Path]:
        if self.benefits_path is not None:
            return self.benefits_path
        return default_benefits_path()

    def _missing(self) -> str:
        return "Ledger database is missing. Run a refresh after statements are on disk."

    def best_card(self, category: str = "", merchant: str = "") -> str:
        category = (category or "").strip()
        merchant = (merchant or "").strip()
        if not category and not merchant:
            return "best_card: provide a category or a merchant."
        db = self.resolved_db()
        if db is None or not db.is_file():
            return self._missing()
        conn = connect_readonly(db)
        try:
            lines: List[str] = []
            if category:
                rows = _rows(conn, _BEST_CATEGORY_SQL, (_like(category),))
                lines.append(
                    "Best card for category: {0} match(es).".format(len(rows))
                )
                if not rows:
                    lines.append("No category match.")
                for row in rows:
                    lines.append(
                        "- {0}: {1}, {2} cents per dollar, spend {3}. Runner-up: {4}, {5} cents per dollar.".format(
                            _category_label(row),
                            row["best_card"] or "",
                            _cents(row["best_cents_per_dollar"]),
                            _money(row["category_spend"]),
                            row["runner_up"] or "none",
                            _cents(row["runner_up_cents_per_dollar"]),
                        )
                    )
            if merchant:
                rows = _rows(conn, _BEST_MERCHANT_SQL, (_like(merchant),))
                lines.append(
                    "Best card for merchant: {0} match(es).".format(len(rows))
                )
                if not rows:
                    lines.append("No merchant match.")
                for row in rows:
                    lines.append(
                        "- {0}: {1}, {2} cents per dollar, spend {3}. Runner-up: {4}, {5} cents per dollar.".format(
                            row["amalgamated_merchant"] or "",
                            row["best_card"] or "",
                            _cents(row["best_cents_per_dollar"]),
                            _money(row["spend"]),
                            row["runner_up"] or "none",
                            _cents(row["runner_up_cents_per_dollar"]),
                        )
                    )
            return "\n".join(lines)
        finally:
            conn.close()

    def missed_value(self, period: str = "") -> str:
        period = (period or "").strip()
        db = self.resolved_db()
        if db is None or not db.is_file():
            return self._missing()
        conn = connect_readonly(db)
        try:
            if _is_month_period(period):
                start, end = _month_bounds(period)
                rows = _rows(conn, _MISSED_MONTH_SQL, (start, end))
                total = sum(float(row["missed_value"] or 0) for row in rows)
                lines = [
                    "Missed value for {0}: {1} across {2} month(s).".format(
                        period, _money(total), len(rows)
                    )
                ]
                for row in rows:
                    lines.append(
                        "- {0}: missed {1}, spend {2}, earned {3}, best {4}.".format(
                            row["year_month"],
                            _money(row["missed_value"]),
                            _money(row["spend"]),
                            _money(row["actual_value"]),
                            _money(row["best_value"]),
                        )
                    )
                if not rows:
                    lines.append("No months in that period.")
                return "\n".join(lines)
            needle = "" if period.lower() in ("", "all", "category") else period
            rows = _rows(conn, _MISSED_CATEGORY_SQL, (_like(needle),))
            total = sum(float(row["missed_value"] or 0) for row in rows)
            wrong = sum(_int(row["purchases_on_wrong_card"]) for row in rows)
            lines = [
                "Missed value by category: {0} across {1} purchase(s) on a worse card. {2} category match(es).".format(
                    _money(total), wrong, len(rows)
                )
            ]
            for row in rows:
                lines.append(
                    "- {0}: missed {1}, spend {2}, {3} purchase(s).".format(
                        _category_label(row),
                        _money(row["missed_value"]),
                        _money(row["spend"]),
                        _int(row["purchases_on_wrong_card"]),
                    )
                )
            if not rows:
                lines.append("No category match.")
            return "\n".join(lines)
        finally:
            conn.close()

    def card_values(self, year: str = "") -> str:
        year_text = (year or str(self.today.year)).strip()
        if len(year_text) != 4 or not year_text.isdigit():
            return "card_values: year must be YYYY."
        db = self.resolved_db()
        if db is None or not db.is_file():
            return self._missing()
        conn = connect_readonly(db)
        try:
            yearly = _rows(conn, _CARD_YEAR_SQL, (year_text,))
            points = _rows(conn, _POINT_SQL)
            lines = [
                "Card value for {0}: {1} card(s).".format(year_text, len(yearly))
            ]
            if not yearly:
                lines.append("No card totals for that year.")
            for row in yearly:
                lines.append(
                    "- {0}: rewards {1}, credits {2}, annual fees {3}, net {4}.".format(
                        row["card"] or "",
                        _money(row["rewards_earned"]),
                        _money(row["credits_offered"]),
                        _money(row["annual_fees_paid"]),
                        _money(row["net_value"]),
                    )
                )
            lines.append(
                "Point values from card_point_values: {0} card(s). These are assumptions.".format(
                    len(points)
                )
            )
            for row in points:
                source = str(row["source"] or "").replace("\n", " ").strip()
                if len(source) > 80:
                    source = source[:80]
                lines.append(
                    "- {0}: {1} cents per {2} point ({3}).".format(
                        row["card"] or "",
                        _cents(row["cents_per_point"]),
                        row["reward_currency"] or "reward",
                        source or "unspecified",
                    )
                )
            return "\n".join(lines)
        finally:
            conn.close()

    def account_rows(self) -> List[Dict[str, Any]]:
        db = self.resolved_db()
        if db is None or not db.is_file():
            return []
        try:
            conn = connect_readonly(db)
        except sqlite3.Error:
            return []
        try:
            out = []
            for row in _rows(conn, _ACCOUNTS_SQL):
                last = str(row["last_statement"] or "").strip()
                age: Optional[int]
                try:
                    age = (self.today - date.fromisoformat(last)).days if last else None
                except ValueError:
                    age = None
                issuer = str(row["issuer"] or "").strip()
                product = str(row["product_name"] or "").strip()
                out.append(
                    {
                        "member": str(row["member"] or "").strip(),
                        "issuer": issuer,
                        "product": product,
                        "card": _card_name(issuer, product),
                        "last4": last4_only(row["last4"]),
                        "last_statement": last or "none",
                        "age_days": age,
                        "overdue": age is not None and age > STATEMENT_DUE_DAYS,
                    }
                )
            return out
        except sqlite3.Error:
            return []
        finally:
            conn.close()

    def status_facts(self) -> Dict[str, Any]:
        db = self.resolved_db()
        built = ""
        if db is not None and db.is_file():
            stamp = datetime.fromtimestamp(db.stat().st_mtime)
            built = stamp.strftime("%Y-%m-%d %H:%M")
        facts = card_facts(load_benefits(self.resolved_benefits()), self.today)
        accounts = self.account_rows()
        return {
            "built": built,
            "database_present": bool(db is not None and db.is_file()),
            "accounts": accounts,
            "overdue": [item for item in accounts if item["overdue"]],
            "cards": facts,
            "stale_cards": [item for item in facts if item["stale"]],
        }

    def ledger_status(self) -> str:
        facts = self.status_facts()
        if not facts["database_present"]:
            return self._missing()
        accounts = facts["accounts"]
        overdue = facts["overdue"]
        stale = facts["stale_cards"]
        lines = [
            "Ledger file time: {0}.".format(facts["built"] or "unknown"),
            "Accounts: {0}. Overdue: {1}.".format(len(accounts), len(overdue)),
        ]
        for item in accounts:
            lines.append(
                "- {0} …{1}: latest statement {2}, {3} days.".format(
                    item["card"],
                    item["last4"],
                    item["last_statement"],
                    item["age_days"] if item["age_days"] is not None else "unknown",
                )
            )
        lines.append("Stale card facts: {0}.".format(len(stale)))
        for item in stale:
            lines.append(
                "- {0}: last checked {1}.".format(item["card"], item["checked_on"])
            )
        return "\n".join(lines)


def _is_month_period(period: str) -> bool:
    if len(period) == 4 and period.isdigit():
        return True
    if len(period) == 7 and period[4] == "-" and period[:4].isdigit() and period[5:].isdigit():
        return True
    return False


def _month_bounds(period: str) -> Tuple[str, str]:
    if len(period) == 4:
        return "{0}-01".format(period), "{0}-12".format(period)
    return period, period


def purchase_rows(db_path: Path) -> List[Dict[str, Any]]:
    """Safe purchase columns for spend rollups. Descriptions stay in the database."""
    conn = connect_readonly(db_path)
    try:
        rows = []
        for row in _rows(conn, _PURCHASE_SQL):
            spend = row["spend"]
            try:
                amount = -abs(float(spend))
            except (TypeError, ValueError):
                amount = 0.0
            rows.append(
                {
                    "Transaction Date": str(row["transaction_date"] or ""),
                    "Amount": amount,
                    "Type": str(row["type"] or "Sale"),
                    "_household_category": str(row["household_category"] or ""),
                    "_household_subcategory": str(row["household_subcategory"] or ""),
                    "_amalgamated": str(row["amalgamated_merchant"] or ""),
                }
            )
        return rows
    finally:
        conn.close()


def monthly_category_rows(db_path: Path, start_month: str, end_month: str) -> List[sqlite3.Row]:
    conn = connect_readonly(db_path)
    try:
        return _rows(conn, _MONTHLY_SQL, (start_month, end_month))
    finally:
        conn.close()


BEST_CARD_TOOL = {
    "type": "function",
    "function": {
        "name": "best_card",
        "description": (
            "Which card wins for a household category or a merchant, from the "
            "ledger views category_best_card and merchant_best_card. Returns "
            "card names, cents per dollar, spend, and a runner-up. Call this "
            "before recommending a card."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "category": {
                    "type": "string",
                    "description": "Household category or subcategory text",
                },
                "merchant": {
                    "type": "string",
                    "description": "Merchant name",
                },
            },
        },
    },
}

MISSED_VALUE_TOOL = {
    "type": "function",
    "function": {
        "name": "missed_value",
        "description": (
            "Reward value left on the table. period YYYY or YYYY-MM reads "
            "missed_value_monthly. Any other period, including category, reads "
            "missed_value_by_category. Totals and counts only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "period": {
                    "type": "string",
                    "description": "category, YYYY, or YYYY-MM",
                },
            },
        },
    },
}

CARD_VALUES_TOOL = {
    "type": "function",
    "function": {
        "name": "card_values",
        "description": (
            "Yearly net value from card_net_value_yearly and assumed point "
            "prices from card_point_values. Cite those point values as assumptions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "year": {
                    "type": "string",
                    "description": "Calendar year YYYY. Defaults to this year.",
                },
            },
        },
    },
}

LEDGER_STATUS_TOOL = {
    "type": "function",
    "function": {
        "name": "ledger_status",
        "description": (
            "Ledger file time, latest statement per open account, and card "
            "facts older than 90 days. Counts, dates, card names, and last four "
            "digits only."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

REFRESH_LEDGER_TOOL = {
    "type": "function",
    "function": {
        "name": "refresh_ledger",
        "description": (
            "File the statement drop folder, rebuild the ledger, and screenshot "
            "issuer benefit pages. Runs only when the user says yes in this "
            "message. Does not edit card benefit facts."
        ),
        "parameters": {"type": "object", "properties": {}},
    },
}

LEDGER_TOOLS = [
    BEST_CARD_TOOL,
    MISSED_VALUE_TOOL,
    CARD_VALUES_TOOL,
    LEDGER_STATUS_TOOL,
    REFRESH_LEDGER_TOOL,
]
