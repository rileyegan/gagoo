"""Paths inside an allowlisted git checkout.

Reads match read_repo_file: the path has to stay under that root and git has
to be tracking the file. A new file is allowed only when it is not there yet
and gitignore does not match it.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Dict, List, Tuple

from indexer import IndexError_, _posix_rel, git_ls_files, resolve_in_root
from roots import root_by_id

MAX_BYTES = 8 * 1024 * 1024
NOT_TRACKED = "File is not git-tracked in {0} (ignored or untracked): {1}"


def _check_ignore(root: Path, rel: str) -> bool:
    proc = subprocess.run(
        ["git", "-C", str(root), "check-ignore", "-q", "--", rel],
        capture_output=True,
        check=False,
    )
    if proc.returncode == 0:
        return True
    if proc.returncode == 1:
        return False
    err = proc.stderr.decode("utf-8", errors="replace").strip()
    raise IndexError_("git check-ignore failed: {0}".format(err or proc.returncode))


def _ignored(root: Path, rel: str) -> bool:
    if not rel or rel == ".":
        return False
    if _check_ignore(root, rel):
        return True
    if rel.endswith("/"):
        return False
    return _check_ignore(root, rel + "/")


def _reject_dots(rel_path: str) -> str:
    if not rel_path or not isinstance(rel_path, str):
        raise IndexError_("Path is required.")
    posix = rel_path.replace("\\", "/")
    parts = Path(posix).parts
    if ".." in parts:
        raise IndexError_("Path traversal is not allowed.")
    if ".git" in parts:
        raise IndexError_("Path is not allowed.")
    return posix


def locate(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str
) -> Tuple[Path, Path, str]:
    """Resolve a relative path. Raises IndexError_ when it leaves the root."""
    posix = _reject_dots(rel_path)
    root = Path(root_by_id(roots, repo_id)["path"])
    candidate = resolve_in_root(root, posix)
    rel = _posix_rel(str(candidate.relative_to(root.resolve())))
    if not rel or rel == "." or ".git" in Path(rel).parts:
        raise IndexError_("Path is not allowed.")
    return root, candidate, rel


def _too_big(candidate: Path, rel_path: str) -> None:
    try:
        size = candidate.stat().st_size
    except OSError as exc:
        raise IndexError_("Not a file: {0}".format(rel_path)) from exc
    if size > MAX_BYTES:
        raise IndexError_("File is too large: {0}".format(rel_path))


def require_tracked(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str
) -> Tuple[Path, Path, str]:
    """A git-tracked file. Gitignored, untracked, and outside paths are refused."""
    root, candidate, rel = locate(roots, repo_id, rel_path)
    slash = rel_path.replace("\\", "/")
    if _ignored(root, rel) or (slash != rel and _ignored(root, slash)):
        raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
    tracked = git_ls_files(root)
    if rel not in tracked and slash not in tracked:
        raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
    if not candidate.is_file():
        raise IndexError_("Not a file: {0}".format(rel_path))
    _too_big(candidate, rel_path)
    return root, candidate, rel


def _ensure_parent(root: Path, candidate: Path, repo_id: str, rel_path: str) -> None:
    parent = candidate.parent
    root_res = root.resolve()
    try:
        parent.resolve().relative_to(root_res)
    except ValueError as exc:
        raise IndexError_("Path escapes repo root.") from exc
    if parent.exists():
        if not parent.is_dir():
            raise IndexError_("Parent is not a directory: {0}".format(rel_path))
        return
    missing = []
    cursor = parent
    while not cursor.exists():
        try:
            cursor.relative_to(root_res)
        except ValueError as exc:
            raise IndexError_("Path escapes repo root.") from exc
        missing.append(cursor)
        if cursor.parent == cursor:
            raise IndexError_("Parent directory is missing: {0}".format(rel_path))
        cursor = cursor.parent
    for directory in reversed(missing):
        rel = _posix_rel(str(directory.relative_to(root_res)))
        if rel and _ignored(root, rel):
            raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
        directory.mkdir()


def require_new(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str
) -> Tuple[Path, Path, str]:
    """A path that does not exist yet and is not gitignored."""
    root, candidate, rel = locate(roots, repo_id, rel_path)
    slash = rel_path.replace("\\", "/")
    if _ignored(root, rel) or (slash != rel and _ignored(root, slash)):
        raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
    if candidate.exists():
        raise IndexError_("File already exists: {0}".format(rel_path))
    _ensure_parent(root, candidate, repo_id, rel_path)
    return root, candidate, rel


def screen_existing_file(root: Path, repo_id: str, rel_path: str) -> None:
    """Refuse a command argument that is outside, gitignored, or an untracked file."""
    posix = _reject_dots(rel_path)
    candidate = resolve_in_root(root, posix)
    rel = _posix_rel(str(candidate.relative_to(root.resolve())))
    if not rel or rel == ".":
        return
    if ".git" in Path(rel).parts or _ignored(root, rel):
        raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
    if candidate.is_file():
        tracked = git_ls_files(root)
        if rel not in tracked:
            raise IndexError_(NOT_TRACKED.format(repo_id, rel_path))
        _too_big(candidate, rel_path)
