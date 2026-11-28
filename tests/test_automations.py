"""Ledger automations: debounce, checklists, and notices without page text."""

from __future__ import annotations

import json
import sys
import threading
from datetime import date
from pathlib import Path

from automations import (
    plan_runs,
    refresh_argv,
    resolve_datastuff_python,
    run_automation,
)
from domains import DomainHub
from ledger import Ledger
from tests.test_ledger import PAGE, benefits_file, make_ledger

FAKE_SCRIPT = """\
import sys
from pathlib import Path
Path("argv.txt").write_text("\\n".join(sys.argv))
print("BANK PAGE SENTENCE unique-should-not-leak")
print("Rebuilt db: 4 transactions, 3 scored purchases")
print("  attention: Chase Sapphire Preferred: benefits page changed; review and update card-benefits.json")
print("  attention: BANK PAGE SENTENCE unique-should-not-leak: benefits page changed")
report = Path("statements-amended")
report.mkdir(parents=True, exist_ok=True)
(report / "refresh-report.md").write_text("BANK PAGE SENTENCE unique-should-not-leak\\n")
captures = report / "benefit-captures"
captures.mkdir(parents=True, exist_ok=True)
(captures / "page.txt").write_text("BANK PAGE SENTENCE unique-should-not-leak\\n")
raise SystemExit(1 if Path("fail.flag").is_file() else 0)
"""


def _datastuff(tmp_path: Path, fail: bool = False) -> Path:
    root = tmp_path / "datastuff"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "refresh-ledger.py").write_text(FAKE_SCRIPT, encoding="utf-8")
    benefits_file(scripts / "card-benefits.json")
    db = root / "statements-amended" / "ledger.sqlite"
    db.parent.mkdir(parents=True)
    make_ledger(db)
    if fail:
        (root / "fail.flag").write_text("1", encoding="utf-8")
    return root


def _notices(state: Path) -> list:
    path = state / "notices.json"
    if not path.is_file():
        return []
    return json.loads(path.read_text(encoding="utf-8")).get("notices") or []


def test_plan_runs_collapses_a_burst():
    arrivals = [float(i) for i in range(20)]
    assert plan_runs(arrivals, 45) == [19 + 45]
    assert plan_runs([0, 100], 45) == [45, 145]


def test_refresh_argv_never_marks_checked():
    argv = refresh_argv(capture=True)
    assert argv == ["scripts/refresh-ledger.py", "--capture-benefits"]
    assert "--mark-checked" not in argv


def test_failed_refresh_attention_omits_page_text(tmp_path: Path):
    root = _datastuff(tmp_path, fail=True)
    state = tmp_path / "state"
    result = run_automation(
        "ledger-weekly",
        state_dir=state,
        datastuff=root,
        python=sys.executable,
        db_path=root / "statements-amended" / "ledger.sqlite",
        benefits_path=root / "scripts" / "card-benefits.json",
        today=date(2026, 11, 26),
        notify=lambda title, body: None,
    )
    assert result.exit_code == 1
    assert result.level == "attention"
    assert "needs attention" in result.summary
    assert "4 transactions, 3 scored purchases" in result.summary
    assert "Chase Sapphire Preferred" in result.summary
    assert "Review the screenshot for Chase Sapphire Preferred." in result.summary
    assert PAGE not in result.summary
    blob = (state / "automations.log").read_text(encoding="utf-8")
    blob += (state / "automations.json").read_text(encoding="utf-8")
    blob += (state / "notices.json").read_text(encoding="utf-8")
    assert PAGE not in blob
    assert (root / "statements-amended" / "refresh-report.md").is_file()
    argv = (root / "argv.txt").read_text(encoding="utf-8")
    assert "--capture-benefits" in argv
    assert "--mark-checked" not in argv
    notices = _notices(state)
    assert notices[0]["level"] == "attention"
    home = json.loads((state / "home.json").read_text(encoding="utf-8"))
    texts = [item["text"] for item in home["lists"]["card review"]]
    assert "Review Chase Sapphire Preferred benefits https://example.com/sapphire" in texts
    assert "download Chase Sapphire Preferred statement" in texts
    assert texts.count("Review Chase Sapphire Preferred benefits https://example.com/sapphire") == 1


def test_checklist_dedup(tmp_path: Path):
    root = _datastuff(tmp_path)
    state = tmp_path / "state"
    db = root / "statements-amended" / "ledger.sqlite"
    benefits = root / "scripts" / "card-benefits.json"
    first = run_automation(
        "card-facts-review",
        state_dir=state,
        db_path=db,
        benefits_path=benefits,
        today=date(2026, 11, 26),
        notify=lambda title, body: None,
    )
    second = run_automation(
        "card-facts-review",
        state_dir=state,
        db_path=db,
        benefits_path=benefits,
        today=date(2026, 11, 26),
        notify=lambda title, body: None,
    )
    assert "Checklist items added: 1" in first.summary
    assert "Checklist items added: 0" in second.summary
    home = json.loads((state / "home.json").read_text(encoding="utf-8"))
    texts = [item["text"] for item in home["lists"]["card review"]]
    assert len(texts) == 1
    reminders = run_automation(
        "statement-reminders",
        state_dir=state,
        db_path=db,
        benefits_path=benefits,
        today=date(2026, 11, 26),
        notify=lambda title, body: None,
    )
    again = run_automation(
        "statement-reminders",
        state_dir=state,
        db_path=db,
        benefits_path=benefits,
        today=date(2026, 11, 26),
        notify=lambda title, body: None,
    )
    assert "Checklist items added: 1" in reminders.summary
    assert "Checklist items added: 0" in again.summary


def test_inbox_burst_runs_once(tmp_path: Path):
    root = tmp_path / "datastuff"
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    script = scripts / "refresh-ledger.py"
    script.write_text(
        "from pathlib import Path\n"
        "path = Path('runs.txt')\n"
        "path.write_text(path.read_text() + 'x' if path.is_file() else 'x')\n",
        encoding="utf-8",
    )
    state = tmp_path / "state"
    barrier = threading.Barrier(20)
    errors = []

    def sleep(_seconds: float) -> None:
        barrier.wait(timeout=5)

    def worker(index: int) -> None:
        try:
            run_automation(
                "ledger-inbox",
                state_dir=state,
                datastuff=root,
                python=sys.executable,
                now=float(index),
                sleep=sleep,
                window=45,
                db_path=tmp_path / "missing-ledger.sqlite",
                benefits_path=tmp_path / "missing-benefits.json",
                notify=lambda title, body: None,
            )
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert (root / "runs.txt").read_text(encoding="utf-8") == "x"
    notices = _notices(state)
    assert len(notices) == 1
    assert PAGE not in notices[0]["summary"]


def test_refresh_tool_requires_yes(tmp_path: Path, monkeypatch):
    called = {}

    def fake_run(*_args, **_kwargs):
        called["ran"] = True
        from automations import JobResult

        return JobResult(0, "ok", "Ledger refresh finished. Exit code 0.")

    monkeypatch.setattr("automations.run_automation", fake_run)
    hub = DomainHub(state_dir=tmp_path, ledger=Ledger(today=date(2026, 11, 26)))
    hub.user_text = "please refresh the ledger"
    refused = hub.dispatch("refresh_ledger", {})
    assert refused is not None and "say yes" in refused
    assert called == {}
    hub.user_text = "yes, refresh the ledger"
    accepted = hub.dispatch("refresh_ledger", {})
    assert called.get("ran") is True
    assert accepted is not None and "Exit code 0" in accepted
    assert PAGE not in accepted


def test_python_setting_order(tmp_path: Path):
    root = tmp_path / "datastuff"
    root.mkdir()
    brew = tmp_path / "homebrew-python3"
    brew.write_text("#!/bin/sh\n", encoding="utf-8")
    venv = root / ".venv" / "bin" / "python3"
    venv.parent.mkdir(parents=True)
    venv.write_text("#!/bin/sh\n", encoding="utf-8")
    state = tmp_path / "state"
    assert resolve_datastuff_python(root, state, homebrew=brew) == str(brew)
    missing = tmp_path / "no-such-python"
    assert resolve_datastuff_python(root, state, homebrew=missing) == str(venv)
    state.mkdir()
    (state / "settings.json").write_text(
        json.dumps({"datastuff_python": "python3"}),
        encoding="utf-8",
    )
    assert resolve_datastuff_python(root, state, homebrew=brew) == "python3"
