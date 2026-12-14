"""Scheduled ledger jobs. They run with gagoo's Python, not datastuff's.

Datastuff still owns the statement scripts. This module shells out to them,
keeps page text out of summaries, and never edits card-benefits.json.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tarfile
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from ledger import ledger_paths, status_data
from life import HomeStore
from paths import (
    AUTOMATIONS_LOG,
    AUTOMATIONS_STATE,
    LEDGER_LOCK,
    SETTINGS_PATH,
    STATE_DIR,
)
from serve import append_notification

Runner = Callable[[Sequence[str], int], Any]

JOBS = (
    "ledger-weekly",
    "ledger-inbox",
    "card-facts-review",
    "statement-reminders",
)
REFRESH_JOBS = ("ledger-weekly", "ledger-inbox")
LEDGER_BRANCH = "riley-november-26-2026"
DEBOUNCE_SECONDS = 45
TIMEOUTS = {"ledger-weekly": 1200, "ledger-inbox": 600}
PACKAGE_CHECK = "import pypdf, textual"
PLAYWRIGHT_CHECK = "import playwright"

REFRESH_LEDGER_TOOL = {
    "type": "function",
    "function": {
        "name": "refresh_ledger",
        "description": (
            "File inbox statements and rebuild the ledger by running gagoo's "
            "ledger-inbox job. Refuses unless confirm is yes from the user "
            "in this chat turn. Does not edit card facts and does not "
            "screenshot issuer pages. Pass job ledger-weekly only when the "
            "user asked for benefit screenshots; that job contacts issuer sites."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "confirm": {
                    "type": "string",
                    "description": "Must be yes, and only after the user said yes in this turn.",
                },
                "job": {
                    "type": "string",
                    "description": "ledger-inbox (default) or ledger-weekly",
                },
            },
            "required": ["confirm"],
        },
    },
}


def resolve_python(settings: Optional[Dict[str, Any]], executable: str = "") -> str:
    """Gagoo's interpreter, unless settings name another one."""
    custom = str((settings or {}).get("ledgerPython") or "").strip()
    if custom:
        return custom
    return executable or sys.executable


def load_settings(path: Optional[Path] = None) -> Dict[str, Any]:
    target = Path(path) if path is not None else SETTINGS_PATH
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def packages_ok(proc: Any) -> bool:
    return int(getattr(proc, "returncode", 1)) == 0


def default_runner(argv: Sequence[str], timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        list(argv),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def capture_change_counts(text: str) -> List[Dict[str, Any]]:
    """Count changed benefit lines per card. The line text is discarded."""
    current = ""
    counts: Dict[str, int] = {}
    order: List[str] = []
    for line in text.splitlines():
        if line.startswith("### "):
            current = line[4:].strip()
            if current and current not in counts:
                counts[current] = 0
                order.append(current)
            continue
        if current and (line.startswith("- Added:") or line.startswith("- Removed:")):
            counts[current] = counts.get(current, 0) + 1
    return [{"card": name, "lines": counts[name]} for name in order if counts.get(name)]


def _safe_extract(tar: tarfile.TarFile, dest: Path) -> None:
    root = dest.resolve()
    for member in tar.getmembers():
        if member.issym() or member.islnk():
            continue
        target = (root / member.name).resolve()
        if target != root and root not in target.parents:
            continue
        tar.extract(member, path=str(root))


def materialize_scripts(datastuff: Path, cache: Path) -> None:
    """Copy ledger scripts from the datastuff branch without checking it out."""
    proc = subprocess.run(
        ["git", "-C", str(datastuff), "archive", LEDGER_BRANCH, "scripts"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("ledger scripts are not on this datastuff checkout")
    cache.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=BytesIO(proc.stdout), mode="r:") as tar:
        _safe_extract(tar, cache)


def locate_script(
    datastuff: Path,
    name: str,
    cache: Path,
    archive_fn: Optional[Callable[[Path, Path], None]] = None,
) -> Path:
    direct = datastuff / "scripts" / name
    if direct.is_file():
        return direct
    writer = archive_fn or materialize_scripts
    writer(datastuff, cache)
    found = cache / "scripts" / name
    if not found.is_file():
        raise RuntimeError("ledger scripts are not on this datastuff checkout")
    return found


def refresh_argv(
    python: str,
    script: Path,
    job: str,
    datastuff: Path,
    benefits: Path,
    report: Path,
    captures: Path,
) -> List[str]:
    argv = [
        python,
        str(script),
        "--inbox",
        str(datastuff / "statements" / "inbox"),
        "--root",
        str(datastuff / "statements" / "financial-statements"),
        "--db",
        str(datastuff / "statements-amended" / "ledger.sqlite"),
        "--benefits",
        str(benefits),
        "--report",
        str(report),
        "--captures-dir",
        str(captures),
    ]
    if job == "ledger-weekly":
        argv.append("--capture-benefits")
    return argv


def _read_state(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {"jobs": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"jobs": {}}
    if not isinstance(data, dict):
        return {"jobs": {}}
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        data["jobs"] = {}
    return data


def _write_state(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _log(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line.rstrip() + "\n")


def _try_lock(path: Path, job: str, alive: Callable[[int], bool]) -> Optional[str]:
    """Return a skip reason, or None after this process holds the lock."""
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            data = {}
        pid = int(data.get("pid") or 0) if isinstance(data, dict) else 0
        if alive(pid):
            return "already running"
        try:
            path.unlink()
        except OSError:
            return "already running"
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(str(path), flags, 0o644)
    except FileExistsError:
        return "already running"
    payload = json.dumps({"pid": os.getpid(), "job": job}).encode("utf-8")
    os.write(fd, payload)
    os.close(fd)
    return None


def _unlock(path: Path) -> None:
    try:
        path.unlink()
    except OSError:
        pass


def _datastuff_root(explicit: Optional[Path]) -> Optional[Path]:
    if explicit is not None:
        return Path(explicit)
    from spend import datastuff_root_from_roots

    try:
        from roots import load_roots

        return datastuff_root_from_roots(load_roots())
    except Exception:
        return datastuff_root_from_roots([])


def _post_serve(summary: str, level: str, token: str, port: int) -> bool:
    import urllib.error
    import urllib.request

    body = json.dumps({"summary": summary, "level": level}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:{0}/api/notify".format(port),
        data=body,
        headers={
            "Authorization": "Bearer {0}".format(token),
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        # The address is fixed to http://127.0.0.1 above; only the port number varies.
        # nosemgrep: python.lang.security.audit.dynamic-urllib-use-detected.dynamic-urllib-use-detected
        with urllib.request.urlopen(req, timeout=3) as resp:
            return 200 <= int(getattr(resp, "status", 0) or 0) < 300
    except (OSError, urllib.error.URLError, ValueError):
        return False


def _osascript(summary: str) -> None:
    script = "display notification {0} with title {1}".format(
        json.dumps(summary), json.dumps("gagoo")
    )
    try:
        subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return


def push_summary(
    summary: str,
    level: str,
    state_dir: Path,
    hook: Optional[Callable[[str, str], None]] = None,
    port: int = 8765,
) -> None:
    """Store a short summary for the phone and show a macOS banner."""
    note_path = state_dir / "notifications.json"
    if hook is not None:
        append_notification(note_path, summary, level)
        hook(summary, level)
        return
    token_path = state_dir / "serve-token"
    token = ""
    if token_path.is_file():
        token = token_path.read_text(encoding="utf-8").strip()
    posted = False
    if token:
        posted = _post_serve(summary, level, token, port)
    if not posted:
        append_notification(note_path, summary, level)
    _osascript(summary)


def checklist_from_status(home: HomeStore, data: Dict[str, Any]) -> Dict[str, int]:
    added_cards = 0
    added_statements = 0
    for card in data.get("stale_cards") or []:
        name = str(card.get("card") or "").strip()
        if not name:
            continue
        url = str(card.get("url") or "").strip()
        text = "Review {0}".format(name)
        if url:
            text = "{0} ({1})".format(text, url)
        before = home.open_texts("card review")
        home.add_if_absent("card review", text)
        if text not in before:
            added_cards += 1
    for account in data.get("overdue") or []:
        issuer = str(account.get("issuer") or "").strip()
        product = str(account.get("product") or "").strip()
        if not issuer or not product:
            continue
        text = "download {0} {1} statement".format(issuer, product)
        before = home.open_texts("statements")
        home.add_if_absent("statements", text)
        if text not in before:
            added_statements += 1
    return {"cards": added_cards, "statements": added_statements}


def _summary(
    job: str,
    exit_code: Optional[int],
    status: Dict[str, Any],
    changes: List[Dict[str, Any]],
    checks: Dict[str, int],
    playwright_missing: bool,
    blocked: str = "",
) -> str:
    if blocked:
        return blocked
    parts = ["{0} exit {1}.".format(job, exit_code if exit_code is not None else "none")]
    if exit_code not in (0, None):
        parts.insert(0, "attention:")
    parts.append(
        "{0} account(s), {1} overdue, {2} stale card(s).".format(
            status.get("account_count") or 0,
            status.get("overdue_count") or 0,
            status.get("stale_count") or 0,
        )
    )
    stale_names = [str(card.get("card") or "") for card in status.get("stale_cards") or []]
    stale_names = [name for name in stale_names if name]
    if stale_names:
        parts.append("Stale: {0}.".format(", ".join(stale_names)))
    overdue_names = []
    for account in status.get("overdue") or []:
        label = "{0} {1}".format(account.get("issuer") or "", account.get("product") or "").strip()
        if label:
            overdue_names.append(label)
    if overdue_names:
        parts.append("Overdue: {0}.".format(", ".join(overdue_names)))
    for change in changes:
        parts.append(
            "{0} lines changed on {1} page; review the screenshot".format(
                int(change.get("lines") or 0),
                change.get("card") or "card",
            )
        )
    if playwright_missing:
        parts.append("Benefit screenshots need playwright in gagoo's Python.")
    parts.append(
        "Checklist added {0} card review(s) and {1} statement reminder(s).".format(
            checks.get("cards") or 0,
            checks.get("statements") or 0,
        )
    )
    return " ".join(parts)


def _level(exit_code: Optional[int], status: Dict[str, Any], changes: List[Dict[str, Any]], blocked: str) -> str:
    if blocked or exit_code not in (0, None):
        return "attention"
    if status.get("stale_count") or status.get("overdue_count") or changes:
        return "attention"
    return "ok"


def run_automation(
    name: str,
    *,
    state_dir: Optional[Path] = None,
    datastuff: Optional[Path] = None,
    script: Optional[Path] = None,
    runner: Optional[Runner] = None,
    now: Optional[Callable[[], datetime]] = None,
    notify: Optional[Callable[[str, str], None]] = None,
    home: Optional[HomeStore] = None,
    db_path: Optional[Path] = None,
    benefits_path: Optional[Path] = None,
    report_path: Optional[Path] = None,
    settings: Optional[Dict[str, Any]] = None,
    executable: str = "",
    alive: Optional[Callable[[int], bool]] = None,
    debounce_seconds: int = DEBOUNCE_SECONDS,
    archive_fn: Optional[Callable[[Path, Path], None]] = None,
) -> Dict[str, Any]:
    clock = now or datetime.now
    started = clock()
    state_root = Path(state_dir) if state_dir is not None else STATE_DIR
    state_root.mkdir(parents=True, exist_ok=True)
    log_path = state_root / AUTOMATIONS_LOG.name
    state_path = state_root / AUTOMATIONS_STATE.name
    lock_path = state_root / LEDGER_LOCK.name
    root = _datastuff_root(datastuff)
    paths = ledger_paths(root)
    if db_path is not None:
        paths["db"] = Path(db_path)
    if benefits_path is not None:
        paths["benefits"] = Path(benefits_path)
    if report_path is not None:
        paths["report"] = Path(report_path)
    home_store = home if home is not None else HomeStore(state_root / "home.json")
    alive_fn = alive or pid_alive
    run = runner or default_runner
    result: Dict[str, Any] = {
        "job": name,
        "status": "blocked",
        "exit_code": None,
        "summary": "",
        "python": "",
        "argv": [],
        "started": started.strftime("%Y-%m-%dT%H:%M:%S"),
        "started_epoch": int(started.timestamp()),
    }

    def finish(status: str, summary: str, exit_code: Optional[int] = None, notify_user: bool = True) -> Dict[str, Any]:
        result["status"] = status
        result["summary"] = " ".join(summary.split())
        result["exit_code"] = exit_code
        data = _read_state(state_path)
        previous = data["jobs"].get(name) or {}
        ran_epoch = int(previous.get("ran_epoch") or 0)
        if status != "skipped":
            ran_epoch = result["started_epoch"]
        data["jobs"][name] = {
            "status": result["status"],
            "exit_code": exit_code,
            "summary": result["summary"],
            "python": result["python"],
            "argv": result["argv"],
            "started": result["started"],
            "started_epoch": result["started_epoch"],
            "ran_epoch": ran_epoch,
        }
        _write_state(state_path, data)
        _log(
            log_path,
            "{0} {1} status={2} exit={3}".format(
                result["started"], name, status, exit_code if exit_code is not None else "-"
            ),
        )
        if notify_user:
            level = "attention" if status in ("attention", "blocked") else "ok"
            push_summary(result["summary"], level, state_root, hook=notify)
        return result

    if name not in JOBS:
        return finish("blocked", "Unknown automation.", notify_user=True)

    if root is None and name in REFRESH_JOBS and script is None:
        return finish("blocked", "No datastuff root in roots.json.")

    if name in REFRESH_JOBS:
        state = _read_state(state_path)
        previous = state.get("jobs", {}).get(name) or {}
        if name == "ledger-inbox":
            then = int(previous.get("ran_epoch") or 0)
            if then and result["started_epoch"] - then < debounce_seconds:
                return finish("skipped", "ledger-inbox debounced.", notify_user=False)
        reason = _try_lock(lock_path, name, alive_fn)
        if reason:
            return finish("skipped", "{0} skipped: {1}.".format(name, reason), notify_user=False)
        try:
            py = resolve_python(settings if settings is not None else load_settings(state_root / SETTINGS_PATH.name), executable)
            result["python"] = py
            check = run([py, "-c", PACKAGE_CHECK], 30)
            if not packages_ok(check):
                return finish(
                    "blocked",
                    "gagoo Python is missing packages (pypdf, textual).",
                    exit_code=1,
                )
            playwright_missing = False
            if name == "ledger-weekly":
                playwright = run([py, "-c", PLAYWRIGHT_CHECK], 30)
                playwright_missing = not packages_ok(playwright)
            try:
                script_path = Path(script) if script is not None else locate_script(
                    root if root is not None else Path("."),
                    "refresh-ledger.py",
                    state_root / "ledger-scripts",
                    archive_fn=archive_fn,
                )
            except RuntimeError as exc:
                return finish("blocked", str(exc), exit_code=1)
            if root is None:
                return finish("blocked", "No datastuff root in roots.json.", exit_code=1)
            benefits = paths.get("benefits") or (root / "scripts" / "card-benefits.json")
            report = paths.get("report") or (root / "statements-amended" / "refresh-report.md")
            captures = paths.get("captures") or (root / "statements-amended" / "benefit-captures")
            inbox = root / "statements" / "inbox"
            inbox.mkdir(parents=True, exist_ok=True)
            (root / "statements-amended").mkdir(parents=True, exist_ok=True)
            argv = refresh_argv(py, script_path, name, root, benefits, report, captures)
            result["argv"] = argv
            exit_code = 1
            try:
                proc = run(argv, TIMEOUTS.get(name, 600))
                exit_code = int(getattr(proc, "returncode", 1))
            except subprocess.TimeoutExpired:
                exit_code = 124
            changes: List[Dict[str, Any]] = []
            if name == "ledger-weekly" and report.is_file():
                try:
                    report_text = report.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    report_text = ""
                if len(report_text) > 256 * 1024:
                    report_text = report_text[: 256 * 1024]
                changes = capture_change_counts(report_text)
            current = status_data(paths.get("db"), benefits, today=started.date())
            checks = checklist_from_status(home_store, current)
            summary = _summary(
                name,
                exit_code,
                current,
                changes,
                checks,
                playwright_missing,
            )
            status_name = _level(exit_code, current, changes, "")
            return finish(status_name, summary, exit_code=exit_code)
        finally:
            _unlock(lock_path)

    benefits = paths.get("benefits")
    current = status_data(paths.get("db"), benefits, today=started.date())
    if name == "card-facts-review":
        checks = checklist_from_status(
            home_store,
            {
                "stale_cards": current.get("stale_cards") or [],
                "overdue": [],
            },
        )
        summary = _summary(name, 0, current, [], checks, False)
        return finish(_level(0, current, [], ""), summary, exit_code=0)
    checks = checklist_from_status(
        home_store,
        {"stale_cards": [], "overdue": current.get("overdue") or []},
    )
    summary = _summary(name, 0, current, [], checks, False)
    return finish(_level(0, current, [], ""), summary, exit_code=0)


def run_refresh_from_chat(arguments: Optional[Dict[str, Any]], home: Optional[HomeStore] = None) -> str:
    args = arguments or {}
    confirm = str(args.get("confirm") or "").strip().lower()
    if confirm != "yes":
        return "refresh_ledger: say yes in this chat to run it."
    job = str(args.get("job") or "ledger-inbox").strip() or "ledger-inbox"
    if job not in REFRESH_JOBS:
        return "refresh_ledger: job must be ledger-inbox or ledger-weekly."
    result = run_automation(job, home=home)
    return result.get("summary") or result.get("status") or "refresh_ledger finished."


def automation_main(name: str) -> int:
    result = run_automation(name)
    print(result.get("summary") or result.get("status") or "")
    if result.get("status") in ("ok", "skipped"):
        return 0
    return 1


def intake_main() -> int:
    root = _datastuff_root(None)
    if root is None:
        print("No datastuff root in roots.json.")
        return 1
    py = resolve_python(load_settings(), sys.executable)
    check = default_runner([py, "-c", PACKAGE_CHECK], 30)
    if not packages_ok(check):
        print("gagoo Python is missing packages (pypdf, textual).")
        return 1
    try:
        script = locate_script(root, "statement-intake-tui.py", STATE_DIR / "ledger-scripts")
    except RuntimeError as exc:
        print(str(exc))
        return 1
    proc = subprocess.run([py, str(script)], check=False)
    return int(proc.returncode)
