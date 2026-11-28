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
            "Household spend totals from local statement exports (datastuff). "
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


def full_month_span(start: datetime, end: datetime) -> bool:
    """True when the range covers whole calendar months, first day through last day."""
    import calendar

    if start.day != 1:
        return False
    last_day = calendar.monthrange(end.year, end.month)[1]
    if end.day != last_day:
        return False
    return (start.year, start.month) <= (end.year, end.month)


def format_monthly_category_report(
    groups: Sequence[Tuple[str, float, int]],
    start: datetime,
    end: datetime,
    top_n: int = 8,
) -> str:
    total = sum(amount for _label, amount, _count in groups)
    count = sum(count for _label, _amount, count in groups)
    header = "Spend {0} to {1}: {2:.2f} across {3} purchase(s).".format(
        start.strftime("%Y-%m-%d"),
        end.strftime("%Y-%m-%d"),
        total,
        count,
    )
    if not groups:
        return header + " No matching purchases."
    ranked = sorted(groups, key=lambda item: item[1], reverse=True)
    lines = [header, "By category:"]
    for label, amount, count in ranked[:top_n]:
        lines.append("- {0}: {1:.2f} ({2})".format(label, amount, count))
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
    ranked = sorted(buckets.items(), key=lambda item: item[1], reverse=True)[:n]
    lines = [header, "By {0}:".format(kind)]
    for key, amt in ranked:
        lines.append("- {0}: {1:.2f} ({2})".format(key, amt, bucket_n[key]))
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


def _with_source(text: str, source: str) -> str:
    if text.startswith("query_spend"):
        return text
    return "{0}\nSource: {1}.".format(text, source)


def _report_from_rows(rows: Sequence[Dict[str, Any]], arguments: Dict[str, Any]) -> str:
    return format_spend_report(
        rows,
        start=str(arguments.get("start") or ""),
        end=str(arguments.get("end") or ""),
        category=str(arguments.get("category") or ""),
        merchant=str(arguments.get("merchant") or ""),
        rollup=str(arguments.get("rollup") or "category"),
        top_n=int(arguments.get("top_n") or 8),
    )


def _window(arguments: Dict[str, Any]) -> Tuple[datetime, datetime]:
    now = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    end_text = str(arguments.get("end") or "")
    start_text = str(arguments.get("start") or "")
    end_dt = _parse_day(end_text, "end") if end_text.strip() else now
    start_dt = _parse_day(start_text, "start") if start_text.strip() else end_dt - timedelta(days=30)
    return start_dt, end_dt


def report_from_ledger(db_path: Path, arguments: Dict[str, Any]) -> Tuple[str, str]:
    """Spend text from ledger views. Returns (text, source name)."""
    from ledger import monthly_category_rows, purchase_rows

    rollup = str(arguments.get("rollup") or "category").strip().lower()
    merchant = str(arguments.get("merchant") or "").strip()
    start_dt, end_dt = _window(arguments)
    if rollup == "category" and not merchant and full_month_span(start_dt, end_dt):
        rows = monthly_category_rows(
            db_path, start_dt.strftime("%Y-%m"), end_dt.strftime("%Y-%m")
        )
        needle = str(arguments.get("category") or "").strip().lower()
        grouped: Dict[str, List[float]] = {}
        for row in rows:
            parent = str(row["household_category"] or "").strip()
            sub = str(row["household_subcategory"] or "").strip()
            label = "{0} · {1}".format(parent, sub) if parent and sub else (parent or "Uncategorized")
            blob = "{0} {1}".format(parent, sub).lower()
            if needle and needle not in blob and needle not in label.lower():
                continue
            bucket = grouped.setdefault(label, [0.0, 0.0])
            bucket[0] += float(row["spend"] or 0)
            bucket[1] += float(row["purchases"] or 0)
        groups = [(label, vals[0], int(vals[1])) for label, vals in grouped.items()]
        try:
            limit = int(arguments.get("top_n") or 8)
        except (TypeError, ValueError):
            limit = 8
        text = format_monthly_category_report(groups, start_dt, end_dt, top_n=max(1, min(limit, 20)))
        return text, "ledger.sqlite monthly_by_category"
    rows = purchase_rows(db_path)
    return _report_from_rows(rows, arguments), "ledger.sqlite purchases"


class SpendQuery:
    def __init__(
        self,
        rows_loader: Optional[RowsLoader] = None,
        db_path: Optional[Path] = None,
        folder_loader: Optional[RowsLoader] = None,
    ) -> None:
        self.rows_loader = rows_loader
        self.db_path = db_path
        self.folder_loader = folder_loader

    def run(self, arguments: Dict[str, Any]) -> str:
        try:
            if self.rows_loader is not None:
                rows = self.rows_loader()
                return _with_source(_report_from_rows(rows, arguments), "statements folder")
            db = self.db_path if self.db_path is not None else _default_ledger_db()
            if db is not None and Path(db).is_file():
                text, source = report_from_ledger(Path(db), arguments)
                return _with_source(text, source)
            if self.folder_loader is not None:
                rows = self.folder_loader()
            else:
                from roots import load_roots

                rows = load_rows_from_datastuff(load_roots())
            return _with_source(_report_from_rows(rows, arguments), "statements folder")
        except ValueError as exc:
            return "query_spend error: {0}".format(exc)
        except Exception as exc:
            return "query_spend error: {0}".format(exc)


def _default_ledger_db() -> Optional[Path]:
    from ledger import default_db_path

    return default_db_path()
