"""Local edit tools. Fixtures only. No network and no Ollama."""

from __future__ import annotations

import difflib
import subprocess
from pathlib import Path

import pytest

from crew import open_crew
from domains import ToolFlags
from edits import (
    apply_patch,
    create_file,
    diagnostics,
    git_diff,
    git_status,
    run_shell,
)
from indexer import IndexError_
from roots import load_roots
from teams import apply_team_flags
from tools import ToolDispatcher, enabled_tools, tool_names

SECRET = "ACCOUNT-999-SHOULD-NOT-INDEX"


def _commit(repo: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=str(repo), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "edit"],
        cwd=str(repo),
        check=True,
        capture_output=True,
    )


def test_edit_tools_need_the_edits_flag():
    assert "run_shell" not in tool_names(enabled_tools(repo=True, web=False))
    flags = ToolFlags(repo=False, edits=True)
    names = tool_names(enabled_tools(flags=flags))
    assert "apply_patch" in names
    assert "git_status" in names
    assert "git_diff" in names
    assert "diagnostics" in names
    assert "create_file" in names
    assert "read_docx" not in names
    assert "web_search" not in names
    assert flags.copy().edits is True


def test_local_edits_seat_does_not_receive_document_tools(tmp_path: Path):
    crew = open_crew("general", tmp_path / "state")
    flags = ToolFlags(repo=True)
    apply_team_flags(crew.team, flags)
    seen = {}

    def chat(messages, tools):
        system = messages[0]["content"]
        if system.startswith("Route one ask."):
            seen["router"] = system
            return {"role": "assistant", "content": "ROUTE repo local-edits"}
        seen["system"] = system
        seen["tools"] = tools
        return {"role": "assistant", "content": "ok"}

    crew.complete("edit the file", [], chat, lambda name, args: "", flags)
    assert "unified diff" in seen["system"]
    assert "table cells" not in seen["system"]
    assert "unified diff" not in seen["router"]
    names = [(tool.get("function") or {}).get("name") for tool in seen["tools"]]
    assert names == [
        "create_file",
        "apply_patch",
        "git_status",
        "git_diff",
        "diagnostics",
        "run_shell",
    ]


def test_create_file_refuses_ignored_and_office_paths(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    assert create_file(roots, "mini", "created.txt", "created-locally") == "Created created.txt."
    assert create_file(roots, "mini", "nested/note.txt", "nested-token") == "Created nested/note.txt."
    assert (mini_repo / "nested" / "note.txt").read_text(encoding="utf-8") == "nested-token"
    status = git_status(roots, "mini")
    assert "created.txt" in status
    assert "secret.csv" not in status
    assert SECRET not in status
    with pytest.raises(IndexError_, match="already exists"):
        create_file(roots, "mini", "created.txt", "again")
    with pytest.raises(IndexError_, match="not git-tracked"):
        create_file(roots, "mini", "statements/nope.txt", "nope")
    assert not (mini_repo / "statements" / "nope.txt").exists()
    with pytest.raises(IndexError_, match="filename"):
        create_file(roots, "mini", ".env", "nope")
    with pytest.raises(IndexError_, match="document tool"):
        create_file(roots, "mini", "report.docx", "nope")
    with pytest.raises(IndexError_, match="traversal"):
        create_file(roots, "mini", "../outside.txt", "nope")


def test_apply_patch_and_diff_skip_gitignored(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    path = mini_repo / "note.md"
    old = path.read_text(encoding="utf-8")
    new = old.replace("tracked note", "patched note")
    diff = "".join(
        difflib.unified_diff(
            old.splitlines(keepends=True),
            new.splitlines(keepends=True),
            fromfile="a/note.md",
            tofile="b/note.md",
        )
    )
    assert apply_patch(roots, "mini", diff).startswith("Applied")
    assert "patched note" in path.read_text(encoding="utf-8")
    assert "patched note" in git_diff(roots, "mini", "note.md")
    before = (mini_repo / "statements" / "secret.csv").read_bytes()
    with pytest.raises(IndexError_, match="not git-tracked"):
        apply_patch(
            roots,
            "mini",
            "--- a/statements/secret.csv\n+++ b/statements/secret.csv\n@@ -1 +1 @@\n-x\n+y\n",
        )
    assert (mini_repo / "statements" / "secret.csv").read_bytes() == before
    with pytest.raises(IndexError_, match="not git-tracked"):
        git_diff(roots, "mini", "statements/secret.csv")


def test_patch_can_add_a_file_and_refuses_a_delete(roots_file):
    roots = load_roots(roots_file)
    added = (
        "diff --git a/added.txt b/added.txt\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/added.txt\n"
        "@@ -0,0 +1 @@\n"
        "+added-by-patch\n"
    )
    assert "added.txt" in apply_patch(roots, "mini", added)
    with pytest.raises(IndexError_, match="delete"):
        apply_patch(
            roots,
            "mini",
            "diff --git a/note.md b/note.md\n"
            "deleted file mode 100644\n"
            "--- a/note.md\n"
            "+++ /dev/null\n"
            "@@ -1 +0,0 @@\n"
            "-pipeline-widget-42 is the tracked note used in gagoo tests.\n",
        )


def test_diagnostics_reports_python_syntax(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    (mini_repo / "bad.py").write_text("def broken(:\n    return 1\n", encoding="utf-8")
    (mini_repo / "ok.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    _commit(mini_repo)
    bad = diagnostics(roots, "mini", "bad.py")
    assert bad.startswith("bad.py:")
    assert "no syntax errors" not in bad
    assert diagnostics(roots, "mini", "ok.py").endswith("no syntax errors")
    assert "bad.py:" in diagnostics(roots, "mini")
    assert "No local checker" in diagnostics(roots, "mini", "note.md")
    with pytest.raises(IndexError_, match="not git-tracked"):
        diagnostics(roots, "mini", "statements/secret.csv")


def test_shell_stays_local_and_skips_secrets(roots_file, mini_repo: Path):
    roots = load_roots(roots_file)
    listed = run_shell(roots, "mini", "pwd")
    assert listed.startswith("exit 0")
    assert Path.home().name not in listed
    shown = run_shell(roots, "mini", "cat note.md")
    assert "pipeline-widget-42" in shown
    headed = run_shell(roots, "mini", "head -n 1 note.md")
    assert "pipeline-widget-42" in headed
    assert SECRET not in shown
    with pytest.raises(IndexError_, match="not git-tracked"):
        run_shell(roots, "mini", "cat statements/secret.csv")
    with pytest.raises(IndexError_, match="not git-tracked"):
        run_shell(roots, "mini", "git show HEAD:statements/secret.csv")
    with pytest.raises(IndexError_, match="not git-tracked"):
        run_shell(roots, "mini", "ls statements")
    with pytest.raises(IndexError_, match="Network"):
        run_shell(roots, "mini", "curl https://example.com")
    with pytest.raises(IndexError_, match="Inline"):
        run_shell(roots, "mini", "python3 -c print")
    with pytest.raises(IndexError_, match="refused"):
        run_shell(roots, "mini", "git push")
    with pytest.raises(IndexError_, match="Shell operators"):
        run_shell(roots, "mini", "cat note.md; cat statements/secret.csv")
    status = run_shell(roots, "mini", "git status --porcelain")
    assert status.startswith("exit 0")
    assert SECRET not in status
    dispatcher = ToolDispatcher(embed_fn=lambda text: [1.0], roots_loader=lambda: roots)
    refused = dispatcher.dispatch(
        "run_shell",
        {"repo": "mini", "command": "cat statements/secret.csv"},
    )
    assert refused.startswith("Tool error")
    assert SECRET not in refused
