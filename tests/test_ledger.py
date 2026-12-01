"""Ledger tools and automations. No Ollama and no network."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

import pytest

from ledger_jobs import (
    capture_change_counts,
    resolve_python,
    run_automation,
    run_refresh_from_chat,
)
from chat import parse_args
from domains import DomainHub, ToolFlags
from indexer import build_index, index_contains_path_fragment, stub_embed
from ledger import LedgerService, connect_ro
from life import HomeStore
from paths import REPO_ROOT
from roots import load_roots
from serve import ServeApp
from spend import SpendQuery
from tools import enabled_tools, tool_names

from tests.conftest import init_git_repo

SECRET = "SECRET PAGE TEXT copied from the issuer benefits page about 5x dining"
PAN = "4111111111113661"


class _Proc:
    def __init__(self, code: int = 0, out: str = "", err: str = "") -> None:
        self.returncode = code
        self.stdout = out
        self.stderr = err


def _runner(calls, code=0, page="", bad=False):
    def runner(argv, timeout):
        calls.append(list(argv))
        text = " ".join(str(part) for part in argv)
        if "-c" in argv:
            if bad and "pypdf" in text:
                return _Proc(1, "", "ModuleNotFoundError: pypdf")
            return _Proc(0)
        return _Proc(code, page, "")

    return runner


def _clock():
    return datetime(2026, 11, 27, 8, 0, 0)


def build_ledger(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.executescript(
        """
        CREATE TABLE purchases_src (
          transaction_date TEXT,
          household_category TEXT,
          household_subcategory TEXT,
          amalgamated_merchant TEXT,
          spend REAL,
          description TEXT
        );
        CREATE VIEW purchases AS
        SELECT transaction_date, household_category, household_subcategory,
               amalgamated_merchant, spend, description
        FROM purchases_src;
        CREATE VIEW monthly_by_category AS
        SELECT substr(transaction_date, 1, 7) AS year_month,
               household_category, household_subcategory,
               ROUND(SUM(spend), 2) AS spend, COUNT(*) AS purchases
        FROM purchases
        GROUP BY 1, 2, 3;
        CREATE VIEW category_best_card AS
        SELECT household_category, household_subcategory,
               ROUND(SUM(spend), 2) AS category_spend,
               'Chase Freedom' AS best_card,
               2.5 AS best_cents_per_dollar,
               'Amex Gold' AS runner_up,
               1.0 AS runner_up_cents_per_dollar
        FROM purchases
        GROUP BY household_category, household_subcategory;
        CREATE VIEW merchant_best_card AS
        SELECT amalgamated_merchant, ROUND(SUM(spend), 2) AS spend,
               'Chase Freedom' AS best_card, 2.5 AS best_cents_per_dollar,
               'Amex Gold' AS runner_up, 1.0 AS runner_up_cents_per_dollar
        FROM purchases
        GROUP BY amalgamated_merchant;
        CREATE VIEW missed_value_by_category AS
        SELECT household_category, household_subcategory,
               ROUND(SUM(spend), 2) AS spend,
               ROUND(SUM(spend) * 0.1, 2) AS missed_value,
               COUNT(*) AS purchases_on_wrong_card
        FROM purchases
        GROUP BY 1, 2;
        CREATE VIEW missed_value_monthly AS
        SELECT substr(transaction_date, 1, 7) AS year_month,
               ROUND(SUM(spend), 2) AS spend,
               1.0 AS actual_value, 2.0 AS best_value,
               ROUND(SUM(spend) * 0.1, 2) AS missed_value
        FROM purchases
        GROUP BY 1;
        CREATE TABLE point_src (
          card TEXT, reward_currency TEXT, cents_per_point REAL, source TEXT
        );
        CREATE VIEW card_point_values AS
        SELECT card, reward_currency, cents_per_point, source FROM point_src;
        CREATE VIEW card_net_value_yearly AS
        SELECT 'Chase Freedom' AS card, '2026' AS year,
               80.0 AS rewards_earned, 10.0 AS credits_offered,
               95.0 AS annual_fees_paid, -5.0 AS net_value;
        CREATE TABLE household_members (member_id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE card_products (
          product_id INTEGER PRIMARY KEY, issuer TEXT, product_name TEXT
        );
        CREATE TABLE accounts (
          account_id INTEGER PRIMARY KEY,
          member_id INTEGER,
          product_id INTEGER,
          last4 TEXT,
          last_statement TEXT,
          replaced_by_account_id INTEGER
        );
        """
    )
    conn.execute(
        "INSERT INTO purchases_src VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-01-10", "Dining", "Restaurants", "Local Cafe", 24.5, SECRET),
    )
    conn.execute(
        "INSERT INTO purchases_src VALUES (?, ?, ?, ?, ?, ?)",
        ("2026-01-20", "Groceries", "Supermarkets", "Supermarket", 80, SECRET),
    )
    conn.execute(
        "INSERT INTO point_src VALUES (?, ?, ?, ?)",
        ("Chase Freedom", "Ultimate Rewards", 1.0, SECRET),
    )
    conn.execute("INSERT INTO household_members VALUES (1, 'Riley')")
    conn.execute("INSERT INTO card_products VALUES (1, 'Chase', 'Freedom')")
    conn.execute(
        "INSERT INTO accounts VALUES (1, 1, 1, ?, '2026-01-01', NULL)",
        (PAN,),
    )
    conn.commit()
    conn.close()


def benefits_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "checked_on": "2020-01-01",
                "products": [
                    {
                        "issuer": "Chase",
                        "product_name": "Freedom",
                        "benefits_checked_on": "2020-01-01",
                        "benefits_source_url": "https://example.com/freedom",
                        "benefits": [SECRET],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )


def test_readonly_open_rejects_writes(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    build_ledger(db)
    conn = connect_ro(db)
    try:
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("CREATE TABLE nope (id INTEGER)")
        with pytest.raises(sqlite3.OperationalError):
            conn.execute("INSERT INTO purchases_src VALUES ('2026-01-01', 'A', 'B', 'C', 1, 'x')")
    finally:
        conn.close()


def test_tools_return_aggregates_only(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    benefits = tmp_path / "card-benefits.json"
    build_ledger(db)
    benefits_file(benefits)
    hub = DomainHub(
        state_dir=tmp_path / "state",
        ledger=LedgerService(db_path=db, benefits_path=benefits, today=date(2026, 11, 27)),
        spend=SpendQuery(db_path=db),
    )
    flags = ToolFlags(repo=False, finance=True)
    names = tool_names(enabled_tools(flags=flags))
    for tool in ("best_card", "missed_value", "card_values", "ledger_status", "query_spend"):
        assert tool in names
    chunks = [
        hub.dispatch("best_card", {"category": "dining"}),
        hub.dispatch("best_card", {"merchant": "cafe"}),
        hub.dispatch("missed_value", {"period": "2026-01"}),
        hub.dispatch("card_values", {"year": "2026"}),
        hub.dispatch("ledger_status", {}),
        hub.dispatch(
            "query_spend",
            {"start": "2026-01-01", "end": "2026-01-31", "rollup": "category"},
        ),
        hub.dispatch(
            "query_spend",
            {"start": "2026-01-01", "end": "2026-01-15", "rollup": "merchant"},
        ),
    ]
    blob = "\n".join(chunks)
    assert SECRET not in blob
    assert PAN not in blob
    assert "3661" in blob
    assert "Chase Freedom" in blob
    assert "104.50" in blob or "104.5" in blob
    assert "monthly_by_category" in blob
    assert "ledger.sqlite (purchases)" in blob
    assert "card_point_values" in blob
    assert "assumption" in blob
    assert hub.dispatch("refresh_ledger", {}) .startswith("refresh_ledger: say yes")


def test_query_spend_falls_back_when_database_missing(tmp_path: Path, monkeypatch):
    from spend import format_spend_report

    def fake_rows(_roots):
        return [
            {
                "Transaction Date": "01/15/2026",
                "Description": SECRET,
                "Amount": "-10.00",
                "Type": "Sale",
                "_household_category": "Dining",
                "_amalgamated": "Cafe",
            }
        ]

    monkeypatch.setattr("roots.load_roots", lambda: [])
    monkeypatch.setattr("spend.load_rows_from_datastuff", fake_rows)
    text = SpendQuery(db_path=tmp_path / "missing.sqlite").run(
        {"start": "2026-01-01", "end": "2026-01-31", "rollup": "merchant"}
    )
    assert "Source: statement files (ledger.sqlite missing)." in text
    assert SECRET not in text
    assert "Cafe" in text
    assert "10.00" in format_spend_report(fake_rows([]), start="2026-01-01", end="2026-01-31")


def test_python_resolution_and_missing_packages(tmp_path: Path):
    assert resolve_python({"ledgerPython": "/opt/gagoo/python"}, "/usr/bin/python3") == "/opt/gagoo/python"
    assert resolve_python({}, "/usr/bin/python3") == "/usr/bin/python3"
    calls = []
    notes = []
    result = run_automation(
        "ledger-inbox",
        state_dir=tmp_path / "state",
        datastuff=tmp_path / "datastuff",
        settings={"ledgerPython": str(tmp_path / "bad-python")},
        executable="/usr/bin/python3",
        runner=_runner(calls, bad=True),
        now=_clock,
        notify=lambda summary, level: notes.append((summary, level)),
        home=HomeStore(tmp_path / "home.json"),
    )
    assert result["python"].endswith("bad-python")
    assert result["status"] == "blocked"
    assert "missing packages" in result["summary"]
    assert notes and notes[0][1] == "attention"
    assert all("-c" in call for call in calls)


def _job_kwargs(tmp_path: Path, calls, code=0, page=""):
    db = tmp_path / "ledger.sqlite"
    benefits = tmp_path / "card-benefits.json"
    report = tmp_path / "refresh-report.md"
    build_ledger(db)
    benefits_file(benefits)
    report.write_text(
        "### Chase Freedom\n\n- Added: {0}\n- Removed: older 3x line\n".format(SECRET),
        encoding="utf-8",
    )
    captures = tmp_path / "benefit-captures"
    captures.mkdir()
    (captures / "chase.txt").write_text(SECRET, encoding="utf-8")
    script = tmp_path / "refresh-ledger.py"
    script.write_text("raise SystemExit(0)\n", encoding="utf-8")
    return {
        "state_dir": tmp_path / "state",
        "datastuff": tmp_path / "datastuff",
        "script": script,
        "db_path": db,
        "benefits_path": benefits,
        "report_path": report,
        "settings": {},
        "executable": "/usr/bin/python3",
        "runner": _runner(calls, code=code, page=page),
        "now": _clock,
        "home": HomeStore(tmp_path / "home.json"),
    }


def test_inbox_never_captures_benefits_and_weekly_does(tmp_path: Path):
    inbox_calls = []
    notes = []
    inbox = run_automation(
        "ledger-inbox",
        notify=lambda summary, level: notes.append((summary, level)),
        **_job_kwargs(tmp_path / "in", inbox_calls, page=SECRET),
    )
    script_calls = [call for call in inbox_calls if "-c" not in call]
    assert script_calls
    assert "--capture-benefits" not in script_calls[0]
    assert "--mark-checked" not in script_calls[0]
    assert "lines changed" not in inbox["summary"]
    assert SECRET not in inbox["summary"]
    weekly_calls = []
    weekly = run_automation(
        "ledger-weekly",
        notify=lambda summary, level: notes.append((summary, level)),
        **_job_kwargs(tmp_path / "week", weekly_calls, page=SECRET),
    )
    script_calls = [call for call in weekly_calls if "-c" not in call]
    assert "--capture-benefits" in script_calls[0]
    assert "--mark-checked" not in script_calls[0]
    assert "2 lines changed on Chase Freedom page; review the screenshot" in weekly["summary"]
    assert SECRET not in weekly["summary"]
    stored = (tmp_path / "week" / "state" / "automations.json").read_text(encoding="utf-8")
    log = (tmp_path / "week" / "state" / "automations.log").read_text(encoding="utf-8")
    notes_file = (tmp_path / "week" / "state" / "notifications.json").read_text(encoding="utf-8")
    assert SECRET not in stored
    assert SECRET not in log
    assert SECRET not in notes_file


def test_debounce_and_skip_while_running(tmp_path: Path):
    base = tmp_path / "job"
    calls = []
    notes = []
    kwargs = _job_kwargs(base, calls)
    kwargs["notify"] = lambda summary, level: notes.append((summary, level))
    first = run_automation("ledger-inbox", **kwargs)
    assert first["status"] in ("ok", "attention")
    second = run_automation("ledger-inbox", **kwargs)
    assert second["status"] == "skipped"
    assert "debounced" in second["summary"]
    script_calls = [call for call in calls if "-c" not in call]
    assert len(script_calls) == 1
    assert notes
    running = tmp_path / "running"
    running_calls = []
    running_notes = []
    lock = running / "state" / "ledger-refresh.lock"
    kwargs = _job_kwargs(running, running_calls)
    kwargs["notify"] = lambda summary, level: running_notes.append((summary, level))
    lock.parent.mkdir(parents=True)
    lock.write_text(json.dumps({"pid": os.getpid(), "job": "ledger-inbox"}), encoding="utf-8")
    skipped = run_automation("ledger-inbox", **kwargs)
    assert skipped["status"] == "skipped"
    assert "already running" in skipped["summary"]
    assert running_calls == []
    assert running_notes == []


def test_checklist_dedup(tmp_path: Path):
    db = tmp_path / "ledger.sqlite"
    benefits = tmp_path / "card-benefits.json"
    build_ledger(db)
    benefits_file(benefits)
    home = HomeStore(tmp_path / "home.json")
    kwargs = {
        "state_dir": tmp_path / "state",
        "datastuff": tmp_path / "datastuff",
        "db_path": db,
        "benefits_path": benefits,
        "settings": {},
        "now": _clock,
        "home": home,
        "notify": lambda summary, level: None,
    }
    run_automation("card-facts-review", **kwargs)
    run_automation("card-facts-review", **kwargs)
    listed = home.list_items("card review")
    assert listed.count("Review Chase Freedom (https://example.com/freedom)") == 1
    run_automation("statement-reminders", **kwargs)
    run_automation("statement-reminders", **kwargs)
    statements = home.list_items("statements")
    assert statements.count("download Chase Freedom statement") == 1
    assert SECRET not in listed
    assert SECRET not in statements
    assert PAN not in statements


def test_failed_refresh_is_attention(tmp_path: Path):
    calls = []
    notes = []
    result = run_automation(
        "ledger-inbox",
        notify=lambda summary, level: notes.append((summary, level)),
        **_job_kwargs(tmp_path, calls, code=1, page=SECRET),
    )
    assert result["exit_code"] == 1
    assert result["status"] == "attention"
    assert notes[0][1] == "attention"
    assert "attention" in notes[0][0]
    assert SECRET not in notes[0][0]
    assert SECRET not in result["summary"]


def test_capture_counts_drop_page_text():
    counted = capture_change_counts("### Chase Freedom\n- Added: {0}\n".format(SECRET))
    assert counted == [{"card": "Chase Freedom", "lines": 1}]
    assert SECRET not in json.dumps(counted)


def test_launchd_examples_use_placeholder():
    weekly = (REPO_ROOT / "contrib/launchd/com.gagoo.ledger-weekly.plist.example").read_text(encoding="utf-8")
    inbox = (REPO_ROOT / "contrib/launchd/com.gagoo.ledger-inbox.plist.example").read_text(encoding="utf-8")
    assert "/Users/YOUR_USER/" in weekly
    assert "/Users/YOUR_USER/" in inbox
    assert "Weekday" in weekly
    assert "<integer>1</integer>" in weekly
    assert "ledger-weekly" in weekly
    assert "WatchPaths" in inbox
    assert "ledger-inbox" in inbox
    assert "--capture-benefits" not in inbox
    assert "rileyegan" not in weekly
    assert "rileyegan" not in inbox


def test_index_skips_ledger_state(tmp_path: Path):
    repo = tmp_path / "repo"
    (repo / "rules").mkdir(parents=True)
    (repo / "note.md").write_text("visible-ledger-note\n", encoding="utf-8")
    (repo / ".gitignore").write_text(
        "statements/\nstatements-amended/\n.gagoo/\nroots.json\nrules/ledger.gak\n",
        encoding="utf-8",
    )
    (repo / "statements").mkdir()
    (repo / "statements" / "secret.csv").write_text(SECRET, encoding="utf-8")
    (repo / "statements-amended").mkdir()
    (repo / "statements-amended" / "ledger.sqlite").write_text(SECRET, encoding="utf-8")
    (repo / "statements-amended" / "refresh-report.md").write_text(SECRET, encoding="utf-8")
    (repo / ".gagoo").mkdir()
    (repo / ".gagoo" / "automations.json").write_text(SECRET, encoding="utf-8")
    (repo / "roots.json").write_text(SECRET, encoding="utf-8")
    (repo / "rules" / "ledger.gak").write_text(SECRET, encoding="utf-8")
    init_git_repo(repo)
    roots_file = tmp_path / "roots.json"
    roots_file.write_text(
        json.dumps({"roots": [{"id": "mini", "path": str(repo)}]}),
        encoding="utf-8",
    )
    index = build_index(load_roots(roots_file), stub_embed, "stub")
    blob = " ".join(chunk["text"] for chunk in index["chunks"])
    assert "visible-ledger-note" in blob
    assert SECRET not in blob
    assert not index_contains_path_fragment(index, "statements")
    assert not index_contains_path_fragment(index, "statements-amended")
    assert not index_contains_path_fragment(index, ".gagoo")
    assert not index_contains_path_fragment(index, "roots.json")
    assert not index_contains_path_fragment(index, "ledger.gak")
    ignored = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8")
    for line in ("statements/", "statements-amended/", ".gagoo/", "roots.json", "rules/ledger.gak"):
        assert line in ignored


def test_serve_notification_and_cli_flag(tmp_path: Path):
    app = ServeApp("token", lambda _sid, _text: "ok", "<p></p>", tmp_path / "notes.json")
    status, _ctype, body = app.handle(
        "POST",
        "/api/notify",
        {"Authorization": "Bearer token"},
        json.dumps({"summary": "attention: ledger-inbox exit 1.", "level": "attention"}).encode("utf-8"),
    )
    assert status == 200
    status, _ctype, body = app.handle(
        "GET",
        "/api/notifications",
        {"Authorization": "Bearer token"},
        b"",
    )
    assert status == 200
    assert b"attention: ledger-inbox exit 1." in body
    assert parse_args(["--run-automation", "ledger-inbox"]).run_automation == "ledger-inbox"
    assert run_refresh_from_chat({"confirm": "no"}).startswith("refresh_ledger: say yes")
