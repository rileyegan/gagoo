from __future__ import annotations

import json
from pathlib import Path

import pytest

from indexer import IndexError_
from workspace import (
    WorkspaceError,
    add_existing_root,
    clone_name_from_url,
    clone_repo,
    list_tracked_paths,
    load_allowlist,
    nested_tree,
    read_workspace_file,
    workspace_roots,
    write_workspace_file,
)


def test_workspace_roots_include_home_and_allowlist(roots_file, mini_repo, tmp_path):
    home = tmp_path / "gagoo"
    home.mkdir()
    roots = load_allowlist(roots_file)
    found = workspace_roots(roots, repo_root=home)
    assert found[0]["id"] == "gagoo"
    assert Path(found[0]["path"]) == home.resolve()
    assert found[1]["id"] == "mini"
    assert Path(found[1]["path"]) == mini_repo.resolve()


def test_workspace_roots_dedupe_home(mini_repo, tmp_path):
    roots = [{"id": "also", "path": str(mini_repo)}]
    found = workspace_roots(roots, repo_root=mini_repo)
    assert len(found) == 1
    assert found[0]["id"] == mini_repo.name


def test_list_tracked_includes_note_skips_statements(mini_repo):
    paths = list_tracked_paths(mini_repo)
    assert "note.md" in paths
    assert "rules/voice.gak" in paths
    assert not any(p.startswith("statements/") for p in paths)
    tree = nested_tree(paths)
    assert "note.md" in tree["files"]
    assert "voice.gak" in tree["dirs"]["rules"]["files"]


def test_read_and_write_tracked_note(roots_file):
    roots = load_allowlist(roots_file)
    text = read_workspace_file(roots, "mini", "note.md")
    assert "pipeline-widget-42" in text
    write_workspace_file(roots, "mini", "note.md", text + "\nextra-line\n")
    assert "extra-line" in read_workspace_file(roots, "mini", "note.md")


def test_read_rejects_gitignored(roots_file):
    roots = load_allowlist(roots_file)
    with pytest.raises(IndexError_, match="not git-tracked"):
        read_workspace_file(roots, "mini", "statements/secret.csv")


def test_write_rejects_gitignored(roots_file):
    roots = load_allowlist(roots_file)
    with pytest.raises(IndexError_, match="not git-tracked"):
        write_workspace_file(roots, "mini", "statements/secret.csv", "nope")


def test_read_rejects_traversal(roots_file, tmp_path):
    (tmp_path / "outside.md").write_text("should not be readable")
    roots = load_allowlist(roots_file)
    with pytest.raises(IndexError_, match="traversal"):
        read_workspace_file(roots, "mini", "../outside.md")


def test_clone_name_from_url():
    ssh = "git" + "@" + "github.com:you/datastuff.git"
    assert clone_name_from_url(ssh) == "datastuff"
    assert clone_name_from_url("https://github.com/you/datastuff.git") == "datastuff"
    assert clone_name_from_url("https://github.com/you/datastuff/") == "datastuff"


def test_clone_local_repo_into_tmp(mini_repo, tmp_path):
    home = tmp_path / "gagoo"
    home.mkdir()
    dest_parent = tmp_path / "checkouts"
    dest_parent.mkdir()
    roots_path = tmp_path / "roots.json"
    entry = clone_repo(
        str(mini_repo),
        dest_parent,
        roots_path=roots_path,
        repo_root=home,
    )
    assert entry["id"] == "mini"
    cloned = Path(entry["path"])
    assert cloned.is_dir()
    assert (cloned / ".git").exists()
    assert "note.md" in list_tracked_paths(cloned)
    assert not (home / "mini").exists()
    data = json.loads(roots_path.read_text(encoding="utf-8"))
    assert data["roots"][0]["id"] == "mini"


def test_clone_refuses_dest_inside_gagoo(mini_repo, tmp_path):
    home = tmp_path / "gagoo"
    (home / "vendor").mkdir(parents=True)
    roots_path = tmp_path / "roots.json"
    with pytest.raises(WorkspaceError, match="not copied into the gagoo repo"):
        clone_repo(
            str(mini_repo),
            home / "vendor",
            roots_path=roots_path,
            repo_root=home,
        )


def test_add_existing_root(mini_repo, tmp_path):
    home = tmp_path / "gagoo"
    home.mkdir()
    roots_path = tmp_path / "roots.json"
    entry = add_existing_root(mini_repo, roots_path=roots_path, repo_root=home)
    assert entry["id"] == "mini"
    again = load_allowlist(roots_path)
    assert len(again) == 1
    with pytest.raises(WorkspaceError, match="Already"):
        add_existing_root(mini_repo, roots_path=roots_path, repo_root=home)


def test_add_existing_rejects_non_git(tmp_path):
    home = tmp_path / "gagoo"
    home.mkdir()
    plain = tmp_path / "plain"
    plain.mkdir()
    with pytest.raises(WorkspaceError, match="git checkout"):
        add_existing_root(plain, roots_path=tmp_path / "roots.json", repo_root=home)
