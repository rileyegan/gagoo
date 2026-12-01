"""Build and persist weekly household money reports (local, gitignored)."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from accounts import AccountRegistry
from paths import REPORTS_DIR
from spend import (
    SpendQuery,
    build_weekly_money_report,
    format_weekly_money_report,
    load_rows_from_datastuff,
)

LATEST_JSON = "weekly-latest.json"
LATEST_MD = "weekly-latest.md"


class MoneyReportError(RuntimeError):
    """Weekly report could not be built or saved."""


def reports_dir(path: Optional[Path] = None) -> Path:
    root = Path(path) if path is not None else REPORTS_DIR
    root.mkdir(parents=True, exist_ok=True)
    return root


def write_weekly_report(
    payload: Dict[str, Any],
    directory: Optional[Path] = None,
) -> Dict[str, str]:
    """Write dated + latest markdown/json copies. Returns absolute paths."""
    root = reports_dir(directory)
    week_end = str(payload.get("week_end") or "unknown")
    stem = "weekly-{0}".format(week_end)
    markdown = format_weekly_money_report(payload)
    json_text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    paths = {
        "json": str(root / (stem + ".json")),
        "markdown": str(root / (stem + ".md")),
        "latest_json": str(root / LATEST_JSON),
        "latest_markdown": str(root / LATEST_MD),
    }
    for key, target in (
        ("json", paths["json"]),
        ("markdown", paths["markdown"]),
        ("latest_json", paths["latest_json"]),
        ("latest_markdown", paths["latest_markdown"]),
    ):
        body = json_text if key.endswith("json") else markdown
        Path(target).write_text(body, encoding="utf-8")
    return paths


def load_latest_report(directory: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    path = reports_dir(directory) / LATEST_JSON
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def load_latest_markdown(directory: Optional[Path] = None) -> str:
    path = reports_dir(directory) / LATEST_MD
    if not path.is_file():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def run_weekly_money_report(
    *,
    accounts: Optional[AccountRegistry] = None,
    spend: Optional[SpendQuery] = None,
    rows: Optional[Sequence[Dict[str, Any]]] = None,
    directory: Optional[Path] = None,
    top_n: int = 8,
    today: Optional[datetime] = None,
    mark_synced: bool = True,
) -> Dict[str, Any]:
    """Build the weekly report from statement aggregates and linked accounts."""
    registry = accounts if accounts is not None else AccountRegistry()
    account_lines = registry.summary_lines()
    if rows is not None:
        source_rows: List[Dict[str, Any]] = list(rows)
    elif spend is not None and spend.rows_loader is not None:
        source_rows = list(spend.rows_loader())
    else:
        try:
            from roots import load_roots

            source_rows = load_rows_from_datastuff(load_roots())
        except Exception as exc:
            raise MoneyReportError(str(exc)) from exc
    payload = build_weekly_money_report(
        source_rows,
        account_lines=account_lines,
        top_n=top_n,
        today=today,
    )
    paths = write_weekly_report(payload, directory=directory)
    if mark_synced:
        try:
            registry.mark_synced()
        except Exception:
            pass
    return {
        "report": payload,
        "markdown": format_weekly_money_report(payload),
        "paths": paths,
    }
