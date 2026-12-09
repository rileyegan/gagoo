"""Read-only aggregates from datastuff's ledger.sqlite.

Tool text is totals, counts, and card names. Transaction descriptions,
benefit-page text, and card numbers longer than four digits stay out.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence
from urllib.parse import quote

STALE_DAYS = 90
STATEMENT_DUE_DAYS = 45
_SOURCE_LIMIT = 40

LEDGER_TOOLS: List[Dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "best_card",
            "description": (
                "Which household card fits a spending category or merchant, "
                "from the ledger views category_best_card and merchant_best_card. "
                "Returns card names, totals, and counts. Call this before "
                "recommending a card."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Household category or subcategory",
                    },
                    "merchant": {
                        "type": "string",
                        "description": "Amalgamated merchant name",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "missed_value",
            "description": (
                "Rewards left on the table, from missed_value_by_category and "
                "missed_value_monthly. Totals and counts only."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "period": {
                        "type": "string",
                        "description": "all, a year YYYY, or a month YYYY-MM",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "card_values",
            "description": (
                "Yearly net value and the assumed cents per point, from "
                "card_net_value_yearly and card_point_values. Point values "
                "are assumptions."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "year": {
                        "type": "string",
                        "description": "Calendar year YYYY. Empty returns every year on file.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "ledger_status",
            "description": (
                "When the ledger file was last built, the latest statement "
                "per account, and card facts older than 90 days. Counts, "
                "card names, and the last four digits only."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

LEDGER_TOOL_NAMES = tuple(tool["function"]["name"] for tool in LEDGER_TOOLS)


def connect_ro(path: Path) -> sqlite3.Connection:
    """Open a database that rejects writes."""
    full = Path(path).resolve()
    uri = "file://{0}?mode=ro".format(quote(full.as_posix(), safe="/"))
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON")
    return conn


def ledger_paths(datastuff: Optional[Path]) -> Dict[str, Optional[Path]]:
    root = Path(datastuff) if datastuff is not None else None
    if root is None:
        return {"db": None, "benefits": None, "report": None, "captures": None}
    amended = root / "statements-amended"
    return {
        "db": amended / "ledger.sqlite",
        "benefits": root / "scripts" / "card-benefits.json",
        "report": amended / "refresh-report.md",
        "captures": amended / "benefit-captures",
    }


def last4_only(value: Any) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) >= 4:
        return digits[-4:]
    return digits


def _contains(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%{0}%".format(escaped.lower())


def _rows(conn: sqlite3.Connection, sql: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    cur = conn.execute(sql, tuple(params))
    names = [item[0] for item in cur.description or []]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _label(parent: Any, sub: Any) -> str:
    parent_s = str(parent or "").strip()
    sub_s = str(sub or "").strip()
    if parent_s and sub_s:
        return "{0} · {1}".format(parent_s, sub_s)
    return parent_s or sub_s or "Uncategorized"


def _short_source(value: Any) -> str:
    text = " ".join(str(value or "").split())
    if not text or len(text) > _SOURCE_LIMIT or "http" in text.lower():
        return "assumption"
    return text


def best_card(conn: sqlite3.Connection, category: str = "", merchant: str = "") -> str:
    cat = (category or "").strip()
    merch = (merchant or "").strip()
    if not cat and not merch:
        return "best_card: pass a category or a merchant."
    lines: List[str] = []
    if merch:
        found = _rows(
            conn,
            """
            SELECT amalgamated_merchant, spend, best_card, best_cents_per_dollar,
                   runner_up, runner_up_cents_per_dollar
            FROM merchant_best_card
            WHERE lower(amalgamated_merchant) LIKE ? ESCAPE '\\'
            ORDER BY spend DESC
            LIMIT 8
            """,
            (_contains(merch),),
        )
        counted = _rows(
            conn,
            """
            SELECT COUNT(*) AS n, ROUND(SUM(spend), 2) AS total
            FROM purchases
            WHERE lower(amalgamated_merchant) LIKE ? ESCAPE '\\'
            """,
            (_contains(merch),),
        )
        total = _num(counted[0]["total"]) if counted else 0.0
        count = int(_num(counted[0]["n"])) if counted else 0
        lines.append(
            "Best card for merchant {0}: {1:.2f} across {2} purchase(s).".format(
                merch, total, count
            )
        )
        for row in found:
            lines.append(_best_line(str(row.get("amalgamated_merchant") or merch), row, "spend"))
    if cat:
        found = _rows(
            conn,
            """
            SELECT household_category, household_subcategory, category_spend,
                   best_card, best_cents_per_dollar, runner_up, runner_up_cents_per_dollar
            FROM category_best_card
            WHERE lower(household_category) LIKE ? ESCAPE '\\'
               OR lower(ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'
               OR lower(household_category || ' ' || ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'
            ORDER BY category_spend DESC
            LIMIT 8
            """,
            (_contains(cat), _contains(cat), _contains(cat)),
        )
        counted = _rows(
            conn,
            """
            SELECT COUNT(*) AS n, ROUND(SUM(spend), 2) AS total
            FROM purchases
            WHERE lower(household_category) LIKE ? ESCAPE '\\'
               OR lower(ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'
               OR lower(household_category || ' ' || ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'
            """,
            (_contains(cat), _contains(cat), _contains(cat)),
        )
        total = _num(counted[0]["total"]) if counted else 0.0
        count = int(_num(counted[0]["n"])) if counted else 0
        lines.append(
            "Best card for category {0}: {1:.2f} across {2} purchase(s).".format(
                cat, total, count
            )
        )
        for row in found:
            lines.append(
                _best_line(
                    _label(row.get("household_category"), row.get("household_subcategory")),
                    row,
                    "category_spend",
                )
            )
    if len(lines) == (2 if cat and merch else 1) and all("purchase(s)." in line for line in lines):
        if all(line.endswith("across 0 purchase(s).") for line in lines):
            lines.append("No matching card.")
    return "\n".join(lines)


def _best_line(label: str, row: Dict[str, Any], spend_key: str) -> str:
    runner = str(row.get("runner_up") or "").strip()
    text = "- {0}: {1} at {2:.3f} cents per dollar on {3:.2f}".format(
        label,
        str(row.get("best_card") or "unknown"),
        _num(row.get("best_cents_per_dollar")),
        _num(row.get(spend_key)),
    )
    if runner:
        text += ". Runner up: {0} at {1:.3f}".format(
            runner, _num(row.get("runner_up_cents_per_dollar"))
        )
    return text + "."


def missed_value(conn: sqlite3.Connection, period: str = "") -> str:
    window = (period or "all").strip() or "all"
    month_filter = ""
    params: List[Any] = []
    if window != "all":
        if len(window) == 4 and window.isdigit():
            month_filter = "WHERE year_month LIKE ?"
            params = ["{0}-%".format(window)]
        elif len(window) == 7 and window[4] == "-" and window[:4].isdigit() and window[5:].isdigit():
            month_filter = "WHERE year_month = ?"
            params = [window]
        else:
            return "missed_value: period must be all, YYYY, or YYYY-MM."
    monthly = _rows(
        conn,
        """
        SELECT year_month, spend, missed_value
        FROM missed_value_monthly
        {0}
        ORDER BY year_month
        """.format(month_filter),
        params,
    )
    spend = sum(_num(row.get("spend")) for row in monthly)
    missed = sum(_num(row.get("missed_value")) for row in monthly)
    lines = [
        "Missed value {0}: {1:.2f} missed on {2:.2f} spend across {3} month(s).".format(
            window, missed, spend, len(monthly)
        )
    ]
    if window == "all":
        categories = _rows(
            conn,
            """
            SELECT household_category, household_subcategory, spend, missed_value,
                   purchases_on_wrong_card
            FROM missed_value_by_category
            ORDER BY missed_value DESC
            LIMIT 8
            """,
        )
        cat_missed = sum(_num(row.get("missed_value")) for row in categories)
        cat_count = sum(int(_num(row.get("purchases_on_wrong_card"))) for row in categories)
        lines.append(
            "Top categories: {0:.2f} missed across {1} purchase(s) on a lower card.".format(
                cat_missed, cat_count
            )
        )
        for row in categories:
            lines.append(
                "- {0}: {1:.2f} missed on {2:.2f} ({3} purchases).".format(
                    _label(row.get("household_category"), row.get("household_subcategory")),
                    _num(row.get("missed_value")),
                    _num(row.get("spend")),
                    int(_num(row.get("purchases_on_wrong_card"))),
                )
            )
    return "\n".join(lines)


def card_values(conn: sqlite3.Connection, year: str = "") -> str:
    year_s = (year or "").strip()
    if year_s and not (len(year_s) == 4 and year_s.isdigit()):
        return "card_values: year must be YYYY."
    if year_s:
        yearly = _rows(
            conn,
            """
            SELECT card, year, rewards_earned, credits_offered, annual_fees_paid, net_value
            FROM card_net_value_yearly
            WHERE year = ?
            ORDER BY card
            """,
            (year_s,),
        )
    else:
        yearly = _rows(
            conn,
            """
            SELECT card, year, rewards_earned, credits_offered, annual_fees_paid, net_value
            FROM card_net_value_yearly
            ORDER BY year, card
            LIMIT 20
            """,
        )
    points = _rows(
        conn,
        """
        SELECT card, reward_currency, cents_per_point, source
        FROM card_point_values
        ORDER BY card
        """,
    )
    label = year_s or "all years"
    lines = [
        "Card values {0}: {1} card row(s). Point values are assumptions.".format(
            label, len(yearly)
        ),
        "card_net_value_yearly:",
    ]
    if not yearly:
        lines.append("- none")
    for row in yearly:
        lines.append(
            "- {0} {1}: net {2:.2f} (rewards {3:.2f}, credits {4:.2f}, fees {5:.2f}).".format(
                row.get("year") or label,
                row.get("card") or "unknown",
                _num(row.get("net_value")),
                _num(row.get("rewards_earned")),
                _num(row.get("credits_offered")),
                _num(row.get("annual_fees_paid")),
            )
        )
    lines.append("card_point_values:")
    if not points:
        lines.append("- none")
    for row in points:
        lines.append(
            "- {0}: {1:.3f} cents per {2} ({3}).".format(
                row.get("card") or "unknown",
                _num(row.get("cents_per_point")),
                row.get("reward_currency") or "point",
                _short_source(row.get("source")),
            )
        )
    return "\n".join(lines)


def _parse_day(value: Any) -> Optional[date]:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def load_card_facts(path: Optional[Path], today: date) -> List[Dict[str, Any]]:
    """Card name, check date, age, and source URL. Benefit prose is ignored."""
    if path is None or not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(data, dict):
        return []
    fallback = str(data.get("checked_on") or "")
    products = data.get("products")
    if not isinstance(products, list):
        return []
    out: List[Dict[str, Any]] = []
    for product in products:
        if not isinstance(product, dict):
            continue
        issuer = str(product.get("issuer") or "").strip()
        name = str(product.get("product_name") or "").strip()
        card = "{0} {1}".format(issuer, name).strip() or "unknown card"
        raw = str(product.get("benefits_checked_on") or fallback or "")
        checked = _parse_day(raw)
        age = (today - checked).days if checked is not None else None
        url = str(product.get("benefits_source_url") or "").strip()
        if not url.startswith("https://") or len(url) > 300:
            url = ""
        out.append(
            {
                "card": card,
                "issuer": issuer,
                "product": name,
                "checked_on": raw or "never",
                "age_days": age,
                "stale": age is None or age > STALE_DAYS,
                "url": url,
            }
        )
    return out


def account_rows(conn: sqlite3.Connection, today: date) -> List[Dict[str, Any]]:
    found = _rows(
        conn,
        """
        SELECT m.name AS member, p.issuer AS issuer, p.product_name AS product,
               a.last4 AS last4, a.last_statement AS last_statement
        FROM accounts a
        JOIN household_members m ON m.member_id = a.member_id
        JOIN card_products p ON p.product_id = a.product_id
        WHERE a.replaced_by_account_id IS NULL
        ORDER BY m.name, p.issuer, a.last4
        """,
    )
    out: List[Dict[str, Any]] = []
    for row in found:
        last = _parse_day(row.get("last_statement"))
        age = (today - last).days if last is not None else None
        out.append(
            {
                "member": str(row.get("member") or "").strip(),
                "issuer": str(row.get("issuer") or "").strip(),
                "product": str(row.get("product") or "").strip(),
                "last4": last4_only(row.get("last4")),
                "last_statement": last.isoformat() if last is not None else "none",
                "age_days": age,
                "overdue": age is not None and age > STATEMENT_DUE_DAYS,
            }
        )
    return out


def status_data(
    db_path: Optional[Path],
    benefits_path: Optional[Path],
    today: Optional[date] = None,
) -> Dict[str, Any]:
    day = today or date.today()
    cards = load_card_facts(benefits_path, day)
    stale = [card for card in cards if card.get("stale")]
    data: Dict[str, Any] = {
        "present": False,
        "built": "missing",
        "accounts": [],
        "account_count": 0,
        "overdue": [],
        "overdue_count": 0,
        "stale_cards": stale,
        "stale_count": len(stale),
        "accounts_unavailable": False,
    }
    if db_path is None or not db_path.is_file() or db_path.stat().st_size <= 0:
        return data
    stamp = datetime.fromtimestamp(db_path.stat().st_mtime)
    data["present"] = True
    data["built"] = stamp.strftime("%Y-%m-%d %H:%M")
    try:
        conn = connect_ro(db_path)
    except sqlite3.Error:
        data["accounts_unavailable"] = True
        return data
    try:
        try:
            accounts = account_rows(conn, day)
        except sqlite3.Error:
            accounts = []
            data["accounts_unavailable"] = True
    finally:
        conn.close()
    overdue = [item for item in accounts if item.get("overdue")]
    data["accounts"] = accounts
    data["account_count"] = len(accounts)
    data["overdue"] = overdue
    data["overdue_count"] = len(overdue)
    return data


def format_status(data: Dict[str, Any]) -> str:
    if not data.get("present"):
        lines = [
            "Ledger database is missing. {0} stale card fact(s).".format(data.get("stale_count") or 0)
        ]
    else:
        lines = [
            "Ledger file time {0}. {1} account(s). {2} overdue. {3} stale card fact(s).".format(
                data.get("built"),
                data.get("account_count") or 0,
                data.get("overdue_count") or 0,
                data.get("stale_count") or 0,
            )
        ]
    if data.get("accounts_unavailable"):
        lines.append("Account list unavailable.")
    for item in data.get("accounts") or []:
        age = item.get("age_days")
        age_text = "unknown" if age is None else str(age)
        lines.append(
            "- {0} {1} {2} {3}: last statement {4} ({5} days).".format(
                item.get("member") or "member",
                item.get("issuer") or "issuer",
                item.get("product") or "card",
                item.get("last4") or "",
                item.get("last_statement") or "none",
                age_text,
            )
        )
    for card in data.get("stale_cards") or []:
        age = card.get("age_days")
        age_text = "unknown" if age is None else str(age)
        lines.append(
            "- Stale card {0}: checked {1} ({2} days).".format(
                card.get("card") or "card",
                card.get("checked_on") or "never",
                age_text,
            )
        )
    return "\n".join(lines)


class LedgerService:
    def __init__(
        self,
        db_path: Optional[Path] = None,
        benefits_path: Optional[Path] = None,
        datastuff: Optional[Path] = None,
        today: Optional[date] = None,
    ) -> None:
        self.db_path = Path(db_path) if db_path is not None else None
        self.benefits_path = Path(benefits_path) if benefits_path is not None else None
        self.datastuff = Path(datastuff) if datastuff is not None else None
        self.today = today

    def _paths(self) -> Dict[str, Optional[Path]]:
        found = ledger_paths(self._root())
        if self.db_path is not None:
            found["db"] = self.db_path
        if self.benefits_path is not None:
            found["benefits"] = self.benefits_path
        return found

    def _root(self) -> Optional[Path]:
        if self.datastuff is not None:
            return self.datastuff
        from spend import datastuff_root_from_roots

        try:
            from roots import load_roots

            return datastuff_root_from_roots(load_roots())
        except Exception:
            return datastuff_root_from_roots([])

    def run(self, name: str, arguments: Optional[Dict[str, Any]] = None) -> str:
        args = arguments or {}
        paths = self._paths()
        try:
            if name == "ledger_status":
                return format_status(
                    status_data(paths.get("db"), paths.get("benefits"), today=self.today)
                )
            db = paths.get("db")
            if db is None or not db.is_file() or db.stat().st_size <= 0:
                return "{0} error: ledger database is missing.".format(name)
            conn = connect_ro(db)
            try:
                if name == "best_card":
                    return best_card(
                        conn,
                        category=str(args.get("category") or ""),
                        merchant=str(args.get("merchant") or ""),
                    )
                if name == "missed_value":
                    return missed_value(conn, period=str(args.get("period") or ""))
                if name == "card_values":
                    return card_values(conn, year=str(args.get("year") or ""))
            finally:
                conn.close()
        except sqlite3.Error as exc:
            return "{0} error: {1}".format(name, exc)
        except ValueError as exc:
            return "{0} error: {1}".format(name, exc)
        return "{0} error: unknown tool.".format(name)
