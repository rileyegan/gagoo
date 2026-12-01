"""Scheduled datastuff ledger jobs.

Each refresh is a subprocess of datastuff's interpreter. gagoo does not import
those scripts, does not edit card-benefits.json, and does not pass
--mark-checked. Benefit-page files are never read. Notices use exit codes,
counts, and names that already appear on the card list.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from ledger import (
    CARD_REVIEW_LIST,
    Ledger,
    datastuff_root,
    default_benefits_path,
    default_db_path,
    known_card_names,
    load_benefits,
)
from life import HomeStore
from paths import STATE_DIR

HOMEBREW_PYTHON = Path("/opt/homebrew/bin/python3")
INBOX_QUIET_SECONDS = 45
REFRESH_TIMEOUT_SECONDS = 900
JOBS = ("ledger-weekly", "ledger-inbox", "card-facts-review", "statement-reminders")

_COUNT_RE = re.compile(r"(\d+) transactions, (\d+) scored purchases")
_CHANGED_RE = re.compile(r"attention:\s*(.+?):\s*benefits page changed\b")
_YES_RE = re.compile(r"\byes\b", re.IGNORECASE)

NotifyFn = Callable[[str, str], None]
SleepFn = Callable[[float], None]


class JobResult:
    def __init__(self, exit_code: int, level: str, summary: str, notified: bool = True) -> None:
        self.exit_code = exit_code
        self.level = level
        self.summary = summary
        self.notified = notified


def user_said_yes(text: str) -> bool:
    return _YES_RE.search(text or "") is not None


def settings_path(state_dir: Optional[Path] = None) -> Path:
    root = Path(state_dir) if state_dir is not None else STATE_DIR
    return root / "settings.json"


def read_settings(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_datastuff_python(
    root: Optional[Path] = None,
    state_dir: Optional[Path] = None,
    homebrew: Optional[Path] = None,
) -> str:
    """Interpreter for datastuff scripts.

    Order: `.gagoo/settings.json` key datastuff_python, then Homebrew Python
    when that file exists, then datastuff's `.venv`, then `python3`.
    """
    configured = str(read_settings(settings_path(state_dir)).get("datastuff_python") or "").strip()
    if configured:
        return configured
    brew = Path(homebrew) if homebrew is not None else HOMEBREW_PYTHON
    if brew.is_file():
        return str(brew)
    if root is not None:
        venv = Path(root) / ".venv" / "bin" / "python3"
        if venv.is_file():
            return str(venv)
    return "python3"


def refresh_argv(capture: bool = True) -> List[str]:
    """Argv after the interpreter. Never includes --mark-checked."""
    argv = ["scripts/refresh-ledger.py"]
    if capture:
        argv.append("--capture-benefits")
    return argv


def intake_argv(root: Path, python: str) -> List[str]:
    script = Path(root) / "scripts" / "statement-intake-tui.py"
    return [python, str(script)]


def plan_runs(arrivals: Sequence[float], window: float) -> List[float]:
    """One run time per quiet gap. A burst inside `window` seconds is one run."""
    runs: List[float] = []
    quiet_until: Optional[float] = None
    pending = False
    for raw in sorted(arrivals):
        try:
            stamp = float(raw)
        except (TypeError, ValueError):
            continue
        if quiet_until is None or stamp > quiet_until:
            if pending and quiet_until is not None:
                runs.append(quiet_until)
            pending = True
            quiet_until = stamp + window
        else:
            quiet_until = stamp + window
    if pending and quiet_until is not None:
        runs.append(quiet_until)
    return runs


def _state_file(state_dir: Path) -> Path:
    return state_dir / "automations.json"


def _log_file(state_dir: Path) -> Path:
    return state_dir / "automations.log"


def _notices_file(state_dir: Path) -> Path:
    return state_dir / "notices.json"


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)


def _update_state(state_dir: Path, mutate: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
    path = _state_file(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(".lock")
    handle = open(str(lock_path), "a+")
    try:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        except (ImportError, OSError):
            pass
        data = _read_json(path)
        mutate(data)
        _write_json(path, data)
        return data
    finally:
        try:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        except (ImportError, OSError):
            pass
        handle.close()


def _record_job(state_dir: Path, name: str, result: JobResult) -> None:
    def mutate(data: Dict[str, Any]) -> None:
        jobs = data.setdefault("jobs", {})
        previous = jobs.get(name) if isinstance(jobs.get(name), dict) else {}
        if result.summary.startswith("Debounced.") and previous and not str(previous.get("summary") or "").startswith("Debounced."):
            return
        jobs[name] = {
            "at": _now_text(),
            "exit_code": result.exit_code,
            "level": result.level,
            "summary": result.summary,
        }

    _update_state(state_dir, mutate)


def _log(state_dir: Path, name: str, result: JobResult) -> None:
    path = _log_file(state_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = "{0} {1} {2} exit={3} {4}\n".format(
        _now_text(), name, result.level, result.exit_code, result.summary
    )
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)


def _now_text() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def append_notice(state_dir: Path, level: str, summary: str) -> None:
    path = _notices_file(state_dir)
    data = _read_json(path)
    notices = data.get("notices")
    if not isinstance(notices, list):
        notices = []
    notices.append({"at": _now_text(), "level": level, "summary": summary})
    data["notices"] = notices[-20:]
    _write_json(path, data)


def macos_notify(title: str, body: str) -> None:
    if sys.platform != "darwin":
        return
    script = "display notification {0} with title {1}".format(
        json.dumps(body), json.dumps(title)
    )
    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return


def push_notice(
    state_dir: Path,
    level: str,
    summary: str,
    notify: Optional[NotifyFn] = None,
) -> None:
    append_notice(state_dir, level, summary)
    title = "gagoo ledger attention" if level == "attention" else "gagoo ledger"
    sender = notify if notify is not None else macos_notify
    sender(title, summary)


def _counts(stdout: str) -> Optional[tuple]:
    match = _COUNT_RE.search(stdout or "")
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))


def _changed_known_cards(stdout: str, cards: Sequence[str]) -> List[str]:
    allowed = set(cards)
    found: List[str] = []
    for match in _CHANGED_RE.finditer(stdout or ""):
        name = match.group(1).strip()
        if name in allowed and name not in found:
            found.append(name)
    return found


def build_refresh_summary(
    exit_code: int,
    stdout: str,
    facts: Dict[str, Any],
    known_cards: Sequence[str],
) -> JobResult:
    """Summary from counts and known names. stdout is not copied through."""
    level = "attention" if exit_code != 0 else "ok"
    parts: List[str] = []
    if exit_code != 0:
        parts.append("Ledger refresh needs attention.")
    else:
        parts.append("Ledger refresh finished.")
    parts.append("Exit code {0}.".format(exit_code))
    counted = _counts(stdout)
    if counted is not None:
        parts.append("{0} transactions, {1} scored purchases.".format(counted[0], counted[1]))
    stale = [item["card"] for item in facts.get("stale_cards") or [] if item.get("card")]
    overdue = [item["card"] for item in facts.get("overdue") or [] if item.get("card")]
    if stale:
        parts.append("Stale cards: {0}.".format(", ".join(stale)))
    if overdue:
        parts.append("Overdue accounts: {0}.".format(", ".join(overdue)))
    changed = _changed_known_cards(stdout, known_cards)
    for card in changed:
        parts.append("Review the screenshot for {0}.".format(card))
    return JobResult(exit_code if exit_code != 0 else 0, level, " ".join(parts))


def run_refresh_subprocess(
    python: str,
    root: Path,
    capture: bool,
    timeout: int,
) -> tuple:
    argv = [python] + refresh_argv(capture=capture)
    try:
        proc = subprocess.run(
            argv,
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 1, "", ""
    except OSError:
        return 1, "", ""
    return proc.returncode, proc.stdout or "", proc.stderr or ""


def checklist_add_once(home: HomeStore, list_name: str, text: str) -> bool:
    key = (list_name or "").strip()
    body = (text or "").strip()
    if not key or not body:
        return False
    try:
        items = list((home.store.read().get("lists") or {}).get(key) or [])
    except Exception:
        items = []
    for item in items:
        if isinstance(item, dict) and not item.get("done") and str(item.get("text") or "") == body:
            return False
    home.add(key, body)
    return True


def review_item_text(card: str, url: str) -> str:
    if url:
        return "Review {0} benefits {1}".format(card, url)
    return "Review {0} benefits".format(card)


def statement_item_text(issuer: str, product: str) -> str:
    return "download {0} {1} statement".format(issuer, product)


def apply_card_review(ledger: Ledger, home: HomeStore) -> int:
    added = 0
    for item in ledger.status_facts()["stale_cards"]:
        text = review_item_text(item["card"], item.get("url") or "")
        if checklist_add_once(home, CARD_REVIEW_LIST, text):
            added += 1
    return added


def apply_statement_reminders(ledger: Ledger, home: HomeStore) -> int:
    added = 0
    for item in ledger.status_facts()["overdue"]:
        text = statement_item_text(item["issuer"], item["product"])
        if checklist_add_once(home, CARD_REVIEW_LIST, text):
            added += 1
    return added


def _ledger_for(state: Dict[str, Any]) -> Ledger:
    return Ledger(
        db_path=state.get("db_path"),
        benefits_path=state.get("benefits_path"),
        today=state.get("today"),
    )


def _home_for(state_dir: Path) -> HomeStore:
    return HomeStore(state_dir / "home.json")


def inbox_claim(
    state_dir: Path,
    now: float,
    window: float,
    sleep: SleepFn,
) -> bool:
    """True when this caller is the one that should run after the quiet window."""
    holder = {"gen": 0}

    def mutate(data: Dict[str, Any]) -> None:
        inbox = data.setdefault("inbox", {})
        gen = int(inbox.get("generation") or 0) + 1
        inbox["generation"] = gen
        arrivals = [float(item) for item in (inbox.get("arrivals") or [])]
        arrivals.append(float(now))
        arrivals = [item for item in arrivals if float(now) - item < 86400]
        inbox["arrivals"] = arrivals
        holder["gen"] = gen

    _update_state(state_dir, mutate)
    data = _read_json(_state_file(state_dir))
    arrivals = (data.get("inbox") or {}).get("arrivals") or []
    runs = plan_runs(arrivals, window)
    target = runs[-1] if runs else float(now)
    delay = max(0.0, float(target) - float(now))
    if delay:
        sleep(delay)
    data = _read_json(_state_file(state_dir))
    current = int((data.get("inbox") or {}).get("generation") or 0)
    if current != holder["gen"]:
        return False

    def clear(data: Dict[str, Any]) -> None:
        inbox = data.setdefault("inbox", {})
        inbox["arrivals"] = []

    _update_state(state_dir, clear)
    return True


def _finish(
    state_dir: Path,
    name: str,
    result: JobResult,
    notify: Optional[NotifyFn],
    quiet: bool = False,
) -> JobResult:
    _record_job(state_dir, name, result)
    _log(state_dir, name, result)
    if result.notified and not quiet:
        push_notice(state_dir, result.level, result.summary, notify=notify)
    return result


def run_automation(
    name: str,
    state_dir: Optional[Path] = None,
    datastuff: Optional[Path] = None,
    python: Optional[str] = None,
    now: Optional[float] = None,
    sleep: Optional[SleepFn] = None,
    notify: Optional[NotifyFn] = None,
    window: float = INBOX_QUIET_SECONDS,
    timeout: int = REFRESH_TIMEOUT_SECONDS,
    immediate: bool = False,
    db_path: Optional[Path] = None,
    benefits_path: Optional[Path] = None,
    today: Optional[Any] = None,
) -> JobResult:
    root_state = Path(state_dir) if state_dir is not None else STATE_DIR
    root_state.mkdir(parents=True, exist_ok=True)
    job = (name or "").strip()
    if job not in JOBS:
        result = JobResult(2, "attention", "Unknown automation: {0}.".format(job or "(blank)"))
        return _finish(root_state, job or "unknown", result, notify)

    if job == "ledger-inbox" and not immediate:
        stamp = float(now if now is not None else datetime.now().timestamp())
        sleeper = sleep if sleep is not None else _real_sleep
        if not inbox_claim(root_state, stamp, window, sleeper):
            result = JobResult(
                0,
                "ok",
                "Debounced. One refresh will run after the drop settles.",
                notified=False,
            )
            return _finish(root_state, job, result, notify, quiet=True)

    context = {
        "db_path": db_path if db_path is not None else default_db_path(),
        "benefits_path": benefits_path if benefits_path is not None else default_benefits_path(),
        "today": today,
    }
    if job in ("ledger-weekly", "ledger-inbox"):
        return _run_refresh(job, root_state, datastuff, python, timeout, notify, context)
    ledger = _ledger_for(context)
    home = _home_for(root_state)
    if job == "card-facts-review":
        added = apply_card_review(ledger, home)
        stale = [item["card"] for item in ledger.status_facts()["stale_cards"]]
        summary = "Stale cards: {0}. Checklist items added: {1}.".format(len(stale), added)
        if stale:
            summary = "{0} {1}.".format(summary, ", ".join(stale))
        result = JobResult(0, "ok", summary)
        return _finish(root_state, job, result, notify)
    added = apply_statement_reminders(ledger, home) if ledger.resolved_db() and Path(ledger.resolved_db()).is_file() else 0
    overdue = [item["card"] for item in ledger.status_facts()["overdue"]]
    summary = "Overdue accounts: {0}. Checklist items added: {1}.".format(len(overdue), added)
    if overdue:
        summary = "{0} {1}.".format(summary, ", ".join(overdue))
    result = JobResult(0, "ok", summary)
    return _finish(root_state, job, result, notify)


def _real_sleep(seconds: float) -> None:
    import time

    time.sleep(seconds)


def _run_refresh(
    job: str,
    state_dir: Path,
    datastuff: Optional[Path],
    python: Optional[str],
    timeout: int,
    notify: Optional[NotifyFn],
    context: Dict[str, Any],
) -> JobResult:
    root = Path(datastuff) if datastuff is not None else datastuff_root()
    if root is None or not (root / "scripts" / "refresh-ledger.py").is_file():
        result = JobResult(1, "attention", "Ledger refresh needs attention. Exit code 1. datastuff refresh script is missing.")
        return _finish(state_dir, job, result, notify)
    interpreter = python or resolve_datastuff_python(root, state_dir)
    code, stdout, _stderr = run_refresh_subprocess(interpreter, root, True, timeout)
    benefits = load_benefits(context.get("benefits_path"))
    cards = known_card_names(benefits)
    ledger = _ledger_for(context)
    facts = ledger.status_facts() if ledger.resolved_db() and Path(ledger.resolved_db()).is_file() else {
        "stale_cards": [],
        "overdue": [],
    }
    # A timed-out or failed rebuild still updates checklists from the database
    # that is already on disk. The script's own stdout is not stored.
    if facts["stale_cards"] or facts["overdue"] or (ledger.resolved_db() and Path(ledger.resolved_db()).is_file()):
        home = _home_for(state_dir)
        apply_card_review(ledger, home)
        apply_statement_reminders(ledger, home)
    result = build_refresh_summary(code, stdout, facts, cards)
    return _finish(state_dir, job, result, notify)


def launch_statement_intake(
    datastuff: Optional[Path] = None,
    python: Optional[str] = None,
    state_dir: Optional[Path] = None,
    exec_fn: Optional[Callable[[str, List[str]], None]] = None,
) -> int:
    root = Path(datastuff) if datastuff is not None else datastuff_root()
    if root is None:
        print("datastuff checkout is missing.", file=sys.stderr)
        return 1
    interpreter = python or resolve_datastuff_python(root, state_dir)
    script = root / "scripts" / "statement-intake-tui.py"
    if not script.is_file():
        print("statement intake app is missing.", file=sys.stderr)
        return 1
    argv = intake_argv(root, interpreter)
    launcher = exec_fn if exec_fn is not None else os.execv
    launcher(interpreter, argv)
    return 0
