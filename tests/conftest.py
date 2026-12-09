"""Shared pytest helpers."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

FIXTURE_MINI = Path(__file__).resolve().parent / "fixtures" / "mini_repo"


def init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "init"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "gagoo-test@example.com"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "Gagoo Test"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "commit.gpgsign", "false"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "fixture"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )


def _write_ignored_secrets(dest: Path) -> None:
    """Files the fixture git repo must ignore. Created here so they exist in CI."""
    (dest / "statements").mkdir(exist_ok=True)
    (dest / "statements" / "secret.csv").write_text(
        "ACCOUNT-999-SHOULD-NOT-INDEX\n", encoding="utf-8"
    )
    amended = dest / "statements-amended"
    amended.mkdir(exist_ok=True)
    (amended / "refresh-report.md").write_text(
        "PAGE-TEXT-SHOULD-NOT-INDEX\n", encoding="utf-8"
    )
    state = dest / ".gagoo"
    state.mkdir(exist_ok=True)
    (state / "state.txt").write_text("GAGOO-STATE-SHOULD-NOT-INDEX\n", encoding="utf-8")
    (dest / "roots.json").write_text(
        '{"id":"ROOTS-JSON-SHOULD-NOT-INDEX"}\n', encoding="utf-8"
    )
    (dest / "rules").mkdir(exist_ok=True)
    (dest / "rules" / "ledger.gak").write_text(
        "LEDGER-GAK-SHOULD-NOT-INDEX\n", encoding="utf-8"
    )


@pytest.fixture
def mini_repo(tmp_path: Path) -> Path:
    dest = tmp_path / "mini"
    shutil.copytree(FIXTURE_MINI, dest)
    _write_ignored_secrets(dest)
    init_git_repo(dest)
    return dest


@pytest.fixture
def roots_file(tmp_path: Path, mini_repo: Path) -> Path:
    path = tmp_path / "roots.json"
    path.write_text(
        json.dumps({"roots": [{"id": "mini", "path": str(mini_repo)}]}),
        encoding="utf-8",
    )
    return path
