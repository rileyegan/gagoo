"""Opt-in spend aggregates from datastuff loaders. Never indexes raw CSVs."""

from __future__ import annotations

import importlib.util
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from paths import REPO_ROOT

RowsLoader = Callable[[], List[Dict[str, Any]]]

QUERY_SPEND_TOOL = {
    "type": "function",
    "function": {
        "name": "query_spend",
        "description": (
            "Household spend totals from ledger.sqlite when that database exists, "
            "otherwise from local statement exports (datastuff). "
            "Returns aggregates only — totals, counts, top merchants or categories. "
            "Do not invent amounts. Do not claim you read raw statement files."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "start": {
                    "type": "string",
                    "description": "Inclusive start date YYYY-MM-DD (default: 30 days ago)",
                },
                "end": {
                    "type": "string",
                    "description": "Inclusive end date YYYY-MM-DD (default: today)",
                },
                "category": {
                    "type": "string",
                    "description": "Substring match on household category or subcategory",
                },
                "merchant": {
                    "type": "string",
                    "description": "Substring match on amalgamated or raw merchant",
                },
                "rollup": {
                    "type": "string",
                    "description": "category, merchant, or week",
                },
                "top_n": {
                    "type": "integer",
                    "description": "How many groups to return (default 8, max 20)",
                },
            },
        },
    },
}

WEEKLY_MONEY_REPORT_TOOL = {
    "type": "function",
    "function": {
        "name": "weekly_money_report",
        "description": (
            "Convenience wrapper for the in-app weekly-money-report automation "
            "(completed Mon–Sun week). Prefer run_automation with that id when "
            "talking about automations. Writes under .gagoo/reports/. Aggregates only."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "mode": {
                    "type": "string",
                    "description": "run (rebuild and save) or latest (read last saved report)",
                },
            },
        },
    },
}

ATTACH_ACCOUNT_TOOL = {
    "type": "function",
    "function": {
        "name": "attach_account",
        "description": (
            "Link a household bank or card for Riley or Celia. "
            "Metadata only: person, institution, kind, optional last4. "
            "Never accept full card numbers, routing numbers, CVV, or passwords."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "person": {
                    "type": "string",
                    "description": "riley, celia, or household",
                },
                "institution": {"type": "string"},
                "account_kind": {
                    "type": "string",
                    "description": "credit_card, checking, savings, or other",
                },
                "last4": {"type": "string", "description": "Optional four digits only"},
                "label": {"type": "string"},
                "notes": {"type": "string"},
                "source": {
                    "type": "string",
                    "description": "statement_drop (default) or open_banking (pending)",
                },
            },
            "required": ["person", "institution", "account_kind"],
        },
    },
}

LIST_ACCOUNTS_TOOL = {
    "type": "function",
    "function": {
        "name": "list_accounts",
        "description": "List linked household bank/card accounts (metadata only).",
        "parameters": {
            "type": "object",
            "properties": {
                "person": {
                    "type": "string",
                    "description": "Optional filter: riley, celia, or household",
                },
            },
        },
    },
}

FINANCE_TOOLS = [
    QUERY_SPEND_TOOL,
    WEEKLY_MONEY_REPORT_TOOL,
    ATTACH_ACCOUNT_TOOL,
    LIST_ACCOUNTS_TOOL,
]

_PAYMENT_TYPES = {"payment"}
_PAYMENT_CATEGORIES = {"credit card payments"}


def parse_amount(row: Dict[str, Any]) -> float:
    raw = row.get("Amount")
    if raw is None:
        raw = row.get("amount")
    try:
        return float(str(raw).replace("$", "").replace(",", "").strip())
    except (TypeError, ValueError):
        return 0.0


def parse_row_date(row: Dict[str, Any]) -> Optional[datetime]:
    for key in ("Transaction Date", "Post Date", "Date", "date"):
        raw = row.get(key)
        if not raw:
            continue
        text = str(raw).strip().split()[0]
        for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y"):
            try:
                return datetime.strptime(text, fmt)
            except ValueError:
                continue
    return None


def spend_amount(row: Dict[str, Any]) -> float:
    """Positive dollars of merchant spend; payments are zero."""
    typ = str(row.get("Type") or "").strip().lower()
    if typ in _PAYMENT_TYPES:
        return 0.0
    cat = str(row.get("_household_category") or row.get("Category") or "").strip().lower()
    if cat in _PAYMENT_CATEGORIES:
        return 0.0
    amt = parse_amount(row)
    if typ in ("sale", "fee", "charge"):
        return abs(amt)
    if amt < 0:
        return abs(amt)
    if typ in ("return", "refund", "payment thank you"):
        return 0.0
    # Positive sale-like rows with no Type.
    return abs(amt) if amt else 0.0


def merchant_name(row: Dict[str, Any]) -> str:
    for key in ("_amalgamated", "Amalgamated merchant", "Description"):
        val = str(row.get(key) or "").strip()
        if val:
            return val
    return "(unknown)"


def category_name(row: Dict[str, Any]) -> str:
    parent = str(row.get("_household_category") or "").strip()
    sub = str(row.get("_household_subcategory") or "").strip()
    if parent and sub:
        return "{0} · {1}".format(parent, sub)
    if parent:
        return parent
    return str(row.get("Category") or "Uncategorized").strip() or "Uncategorized"


def _parse_day(text: str, label: str) -> datetime:
    try:
        return datetime.strptime(text.strip()[:10], "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("{0} must be YYYY-MM-DD, not {1!r}".format(label, text)) from exc


def week_monday(day: datetime) -> datetime:
    return day - timedelta(days=day.weekday())


def filter_rows(
    rows: Iterable[Dict[str, Any]],
    start: datetime,
    end: datetime,
    category: str = "",
    merchant: str = "",
) -> List[Tuple[Dict[str, Any], float, datetime]]:
    cat_n = category.strip().lower()
    merch_n = merchant.strip().lower()
    end_inclusive = end.replace(hour=23, minute=59, second=59)
    out: List[Tuple[Dict[str, Any], float, datetime]] = []
    for row in rows:
        when = parse_row_date(row)
        if when is None:
            continue
        if when < start or when > end_inclusive:
            continue
        amount = spend_amount(row)
        if amount <= 0:
            continue
        if cat_n:
            blob = (category_name(row) + " " + str(row.get("Category") or "")).lower()
            if cat_n not in blob:
                continue
        if merch_n and merch_n not in merchant_name(row).lower():
            continue
        out.append((row, amount, when))
    return out


def rollup_buckets(
    matched: Sequence[Tuple[Dict[str, Any], float, datetime]],
    kind: str,
    top_n: int = 8,
) -> List[Dict[str, Any]]:
    """Ranked spend buckets for category, merchant, or week."""
    buckets: Dict[str, float] = defaultdict(float)
    bucket_n: Dict[str, int] = defaultdict(int)
    for row, amt, when in matched:
        if kind == "merchant":
            key = merchant_name(row)
        elif kind == "week":
            key = "week of {0}".format(week_monday(when).strftime("%Y-%m-%d"))
        else:
            key = category_name(row)
        buckets[key] += amt
        bucket_n[key] += 1
    ranked = sorted(buckets.items(), key=lambda item: item[1], reverse=True)[:top_n]
    return [
        {"name": key, "amount": round(amt, 2), "count": bucket_n[key]}
        for key, amt in ranked
    ]


def previous_week_window(
    today: Optional[datetime] = None,
) -> Tuple[datetime, datetime, datetime, datetime]:
    """Return (this_start, this_end, prior_start, prior_end) for Mon–Sun weeks.

    ``this`` is the most recently completed calendar week (Mon–Sun) before
    ``today``. ``prior`` is the week before that.
    """
    now = today if today is not None else datetime.now()
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    this_monday = week_monday(day)
    # If today is Monday, the completed week ended yesterday (Sunday).
    # Otherwise use the Monday of the current week as the start of "next",
    # so the completed week is the prior Mon–Sun.
    if day.weekday() == 0:
        this_end = day - timedelta(days=1)
        this_start = week_monday(this_end)
    else:
        this_end = this_monday - timedelta(days=1)
        this_start = week_monday(this_end)
    prior_end = this_start - timedelta(days=1)
    prior_start = week_monday(prior_end)
    return this_start, this_end, prior_start, prior_end


def build_weekly_money_report(
    rows: Sequence[Dict[str, Any]],
    account_lines: Optional[Sequence[str]] = None,
    top_n: int = 8,
    today: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Structured weekly household spend summary for automation / API / GUI."""
    this_start, this_end, prior_start, prior_end = previous_week_window(today=today)
    n = max(1, min(int(top_n or 8), 20))
    this_matched = filter_rows(rows, this_start, this_end)
    prior_matched = filter_rows(rows, prior_start, prior_end)
    this_total = round(sum(amt for _r, amt, _w in this_matched), 2)
    prior_total = round(sum(amt for _r, amt, _w in prior_matched), 2)
    delta = round(this_total - prior_total, 2)
    payload: Dict[str, Any] = {
        "kind": "weekly_money_report",
        "week_start": this_start.strftime("%Y-%m-%d"),
        "week_end": this_end.strftime("%Y-%m-%d"),
        "prior_week_start": prior_start.strftime("%Y-%m-%d"),
        "prior_week_end": prior_end.strftime("%Y-%m-%d"),
        "total": this_total,
        "purchase_count": len(this_matched),
        "prior_total": prior_total,
        "prior_purchase_count": len(prior_matched),
        "delta_vs_prior": delta,
        "by_category": rollup_buckets(this_matched, "category", top_n=n),
        "by_merchant": rollup_buckets(this_matched, "merchant", top_n=n),
        "accounts": list(account_lines or []),
        "generated_at": (today or datetime.now()).strftime("%Y-%m-%dT%H:%M:%S"),
    }
    return payload


def format_weekly_money_report(payload: Dict[str, Any]) -> str:
    """Markdown body for the weekly money talk."""
    lines = [
        "# Weekly money report",
        "",
        "Week **{0}** to **{1}**.".format(
            payload.get("week_start"), payload.get("week_end")
        ),
        "",
        "- Spend: `{0:.2f}` across {1} purchase(s).".format(
            float(payload.get("total") or 0),
            int(payload.get("purchase_count") or 0),
        ),
        "- Prior week ({0} to {1}): `{2:.2f}` ({3} purchase(s)).".format(
            payload.get("prior_week_start"),
            payload.get("prior_week_end"),
            float(payload.get("prior_total") or 0),
            int(payload.get("prior_purchase_count") or 0),
        ),
        "- Change vs prior: `{0:+.2f}`.".format(float(payload.get("delta_vs_prior") or 0)),
        "",
        "## By category",
    ]
    cats = list(payload.get("by_category") or [])
    if not cats:
        lines.append("- No matching purchases.")
    else:
        for row in cats:
            lines.append(
                "- {0}: `{1:.2f}` ({2})".format(
                    row.get("name"), float(row.get("amount") or 0), row.get("count")
                )
            )
    lines.extend(["", "## By merchant"])
    merchants = list(payload.get("by_merchant") or [])
    if not merchants:
        lines.append("- No matching purchases.")
    else:
        for row in merchants:
            lines.append(
                "- {0}: `{1:.2f}` ({2})".format(
                    row.get("name"), float(row.get("amount") or 0), row.get("count")
                )
            )
    lines.extend(["", "## Linked accounts"])
    accounts = list(payload.get("accounts") or [])
    if not accounts:
        lines.append("- No accounts linked yet.")
    else:
        lines.extend(str(item) for item in accounts)
    lines.extend(
        [
            "",
            "_Totals only. Raw statement files are not copied into gagoo._",
            "",
        ]
    )
    return "\n".join(lines)


def format_spend_report(
    rows: Sequence[Dict[str, Any]],
    start: str = "",
    end: str = "",
    category: str = "",
    merchant: str = "",
    rollup: str = "category",
    top_n: int = 8,
    today: Optional[datetime] = None,
) -> str:
    now = today if today is not None else datetime.now()
    if end.strip():
        end_dt = _parse_day(end, "end")
    else:
        end_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if start.strip():
        start_dt = _parse_day(start, "start")
    else:
        start_dt = end_dt - timedelta(days=30)
    try:
        n = int(top_n)
    except (TypeError, ValueError):
        n = 8
    n = max(1, min(n, 20))
    kind = (rollup or "category").strip().lower()
    if kind not in ("category", "merchant", "week"):
        return "query_spend: rollup must be category, merchant, or week."
    matched = filter_rows(rows, start_dt, end_dt, category=category, merchant=merchant)
    total = sum(amt for _row, amt, _when in matched)
    count = len(matched)
    header = "Spend {0} to {1}: {2:.2f} across {3} purchase(s).".format(
        start_dt.strftime("%Y-%m-%d"),
        end_dt.strftime("%Y-%m-%d"),
        total,
        count,
    )
    if not matched:
        return header + " No matching purchases."
    ranked = rollup_buckets(matched, kind, top_n=n)
    lines = [header, "By {0}:".format(kind)]
    for row in ranked:
        lines.append(
            "- {0}: {1:.2f} ({2})".format(row["name"], row["amount"], row["count"])
        )
    return "\n".join(lines)


def _load_module(path: Path, name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load {0}".format(path))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def datastuff_root_from_roots(roots: Sequence[Dict[str, str]]) -> Optional[Path]:
    for item in roots:
        if str(item.get("id") or "") == "datastuff":
            path = Path(str(item.get("path") or ""))
            if path.is_dir():
                return path
    sibling = REPO_ROOT.parent / "datastuff"
    if sibling.is_dir():
        return sibling
    return None


def load_rows_from_datastuff(roots: Sequence[Dict[str, str]]) -> List[Dict[str, Any]]:
    root = datastuff_root_from_roots(roots)
    if root is None:
        raise RuntimeError("no datastuff root in roots.json")
    script = root / "scripts" / "load-statements.py"
    if not script.is_file():
        raise RuntimeError("datastuff scripts/load-statements.py is missing")
    loader = _load_module(script, "gagoo_datastuff_load_statements")
    stmt_dir = root / "statements"
    if not stmt_dir.is_dir():
        raise RuntimeError("datastuff statements/ folder is missing")
    if not hasattr(loader, "load_statement_activity"):
        raise RuntimeError("load_statement_activity is not available")
    cards, checking = loader.load_statement_activity(stmt_dir, include_checking=True)
    rows = list(cards or []) + list(checking or [])
    if not rows:
        raise RuntimeError("no statement activity loaded")
    return rows


def _month_last_day(day: datetime) -> datetime:
    month_start = day.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    next_month = (month_start + timedelta(days=32)).replace(day=1)
    return next_month - timedelta(days=1)


def covers_full_months(start: datetime, end: datetime) -> bool:
    if start > end or start.day != 1:
        return False
    return end.date() == _month_last_day(end).date()


def _like(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return "%{0}%".format(escaped.lower())


def _category_label(parent: Any, sub: Any) -> str:
    parent_s = str(parent or "").strip()
    sub_s = str(sub or "").strip()
    if parent_s and sub_s:
        return "{0} · {1}".format(parent_s, sub_s)
    return parent_s or sub_s or "Uncategorized"


def format_groups(
    start: datetime,
    end: datetime,
    kind: str,
    total: float,
    count: int,
    groups: Sequence[Tuple[str, float, int]],
    source: str,
) -> str:
    header = "Spend {0} to {1}: {2:.2f} across {3} purchase(s).".format(
        start.strftime("%Y-%m-%d"),
        end.strftime("%Y-%m-%d"),
        total,
        count,
    )
    if count <= 0:
        body = header + " No matching purchases."
    else:
        lines = [header, "By {0}:".format(kind)]
        for key, amt, n in groups:
            lines.append("- {0}: {1:.2f} ({2})".format(key, amt, n))
        body = "\n".join(lines)
    return body + "\nSource: {0}.".format(source)


def query_spend_db(db_path: Path, arguments: Dict[str, Any], today: Optional[datetime] = None) -> str:
    """Aggregate purchases or monthly_by_category. Descriptions are not selected."""
    from ledger import connect_ro

    now = today if today is not None else datetime.now()
    end_text = str(arguments.get("end") or "")
    start_text = str(arguments.get("start") or "")
    if end_text.strip():
        end_dt = _parse_day(end_text, "end")
    else:
        end_dt = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if start_text.strip():
        start_dt = _parse_day(start_text, "start")
    else:
        start_dt = end_dt - timedelta(days=30)
    try:
        n = int(arguments.get("top_n") or 8)
    except (TypeError, ValueError):
        n = 8
    n = max(1, min(n, 20))
    kind = str(arguments.get("rollup") or "category").strip().lower()
    if kind not in ("category", "merchant", "week"):
        return "query_spend: rollup must be category, merchant, or week."
    category = str(arguments.get("category") or "").strip()
    merchant = str(arguments.get("merchant") or "").strip()
    use_monthly = (
        kind == "category"
        and not merchant
        and covers_full_months(start_dt, end_dt)
    )
    groups: List[Tuple[str, float, int]] = []
    total = 0.0
    count = 0
    source = "ledger.sqlite (purchases)"
    conn = connect_ro(db_path)
    try:
        if use_monthly:
            params: List[Any] = [
                start_dt.strftime("%Y-%m"),
                end_dt.strftime("%Y-%m"),
            ]
            cat_sql = ""
            if category:
                pattern = _like(category)
                cat_sql = (
                    " AND (lower(household_category) LIKE ? ESCAPE '\\'"
                    " OR lower(ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'"
                    " OR lower(household_category || ' ' || ifnull(household_subcategory, ''))"
                    " LIKE ? ESCAPE '\\')"
                )
                params.extend([pattern, pattern, pattern])
            # cat_sql is one of two fixed strings built above. Every value the
            # caller supplies is bound through a ? placeholder.
            # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
            found = conn.execute(
                """
                SELECT household_category, household_subcategory,
                       ROUND(SUM(spend), 2) AS spend, SUM(purchases) AS purchases
                FROM monthly_by_category
                WHERE year_month >= ? AND year_month <= ?
                {0}
                GROUP BY household_category, household_subcategory
                ORDER BY spend DESC
                LIMIT ?
                """.format(cat_sql),
                tuple(params + [n]),
            ).fetchall()
            groups = [
                (
                    _category_label(row[0], row[1]),
                    float(row[2] or 0),
                    int(row[3] or 0),
                )
                for row in found
            ]
            # Same fixed cat_sql as above; values are bound through ? placeholders.
            # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
            total_row = conn.execute(
                """
                SELECT ROUND(SUM(spend), 2), SUM(purchases)
                FROM monthly_by_category
                WHERE year_month >= ? AND year_month <= ?
                {0}
                """.format(cat_sql),
                tuple(params),
            ).fetchone()
            total = float(total_row[0] or 0) if total_row else 0.0
            count = int(total_row[1] or 0) if total_row else 0
            source = "ledger.sqlite (monthly_by_category)"
        else:
            where = ["date(transaction_date) >= date(?)", "date(transaction_date) <= date(?)"]
            params = [start_dt.strftime("%Y-%m-%d"), end_dt.strftime("%Y-%m-%d")]
            if category:
                pattern = _like(category)
                where.append(
                    "(lower(household_category) LIKE ? ESCAPE '\\'"
                    " OR lower(ifnull(household_subcategory, '')) LIKE ? ESCAPE '\\'"
                    " OR lower(household_category || ' ' || ifnull(household_subcategory, ''))"
                    " LIKE ? ESCAPE '\\')"
                )
                params.extend([pattern, pattern, pattern])
            if merchant:
                where.append("lower(amalgamated_merchant) LIKE ? ESCAPE '\\'")
                params.append(_like(merchant))
            if kind == "merchant":
                key_sql = "ifnull(amalgamated_merchant, '(unknown)')"
            elif kind == "week":
                key_sql = (
                    "'week of ' || date(transaction_date, '-' || "
                    "((cast(strftime('%w', transaction_date) as integer) + 6) % 7) || ' days')"
                )
            else:
                key_sql = (
                    "CASE WHEN ifnull(household_subcategory, '') != '' "
                    "THEN household_category || ' · ' || household_subcategory "
                    "ELSE ifnull(household_category, 'Uncategorized') END"
                )
            # key_sql and every entry in `where` are fixed strings chosen above by
            # rollup kind. Dates, category, and merchant are bound through ? placeholders.
            # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
            found = conn.execute(
                """
                SELECT {key} AS bucket, ROUND(SUM(spend), 2) AS spend, COUNT(*) AS purchases
                FROM purchases
                WHERE {where}
                GROUP BY bucket
                ORDER BY spend DESC
                LIMIT ?
                """.format(key=key_sql, where=" AND ".join(where)),
                tuple(params + [n]),
            ).fetchall()
            groups = [
                (str(row[0] or "Uncategorized"), float(row[1] or 0), int(row[2] or 0))
                for row in found
            ]
            # Same fixed `where` entries as above; values are bound through ? placeholders.
            # nosemgrep: python.sqlalchemy.security.sqlalchemy-execute-raw-query.sqlalchemy-execute-raw-query
            total_row = conn.execute(
                "SELECT ROUND(SUM(spend), 2), COUNT(*) FROM purchases WHERE {0}".format(
                    " AND ".join(where)
                ),
                tuple(params),
            ).fetchone()
            total = float(total_row[0] or 0) if total_row else 0.0
            count = int(total_row[1] or 0) if total_row else 0
            source = "ledger.sqlite (purchases)"
    finally:
        conn.close()
    return format_groups(start_dt, end_dt, kind, total, count, groups, source)


class SpendQuery:
    def __init__(
        self,
        rows_loader: Optional[RowsLoader] = None,
        db_path: Optional[Path] = None,
    ) -> None:
        self.rows_loader = rows_loader
        self.db_path = Path(db_path) if db_path is not None else None

    def _database(self) -> Optional[Path]:
        if self.db_path is not None:
            return self.db_path
        try:
            from roots import load_roots

            root = datastuff_root_from_roots(load_roots())
        except Exception:
            root = datastuff_root_from_roots([])
        if root is None:
            return None
        return root / "statements-amended" / "ledger.sqlite"

    def run(self, arguments: Dict[str, Any]) -> str:
        if self.rows_loader is not None:
            try:
                rows = self.rows_loader()
                text = format_spend_report(
                    rows,
                    start=str(arguments.get("start") or ""),
                    end=str(arguments.get("end") or ""),
                    category=str(arguments.get("category") or ""),
                    merchant=str(arguments.get("merchant") or ""),
                    rollup=str(arguments.get("rollup") or "category"),
                    top_n=int(arguments.get("top_n") or 8),
                )
            except ValueError as exc:
                return "query_spend error: {0}".format(exc)
            except Exception as exc:
                return "query_spend error: {0}".format(exc)
            return text + "\nSource: statement files."
        db = self._database()
        if db is not None and db.is_file() and db.stat().st_size > 0:
            try:
                return query_spend_db(db, arguments)
            except ValueError as exc:
                return "query_spend error: {0}".format(exc)
            except Exception as exc:
                return "query_spend error: {0}".format(exc)
        try:
            from roots import load_roots

            rows = load_rows_from_datastuff(load_roots())
            text = format_spend_report(
                rows,
                start=str(arguments.get("start") or ""),
                end=str(arguments.get("end") or ""),
                category=str(arguments.get("category") or ""),
                merchant=str(arguments.get("merchant") or ""),
                rollup=str(arguments.get("rollup") or "category"),
                top_n=int(arguments.get("top_n") or 8),
            )
        except ValueError as exc:
            return "query_spend error: {0}".format(exc)
        except Exception as exc:
            return "query_spend error: {0}".format(exc)
        return text + "\nSource: statement files (ledger.sqlite missing)."
