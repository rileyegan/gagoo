"""Git-tracked workspace trees for the IDE. Not the agent index."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from indexer import (
    IndexError_,
    git_ls_files,
    resolve_in_root,
    _posix_rel,
)
from paths import (
    HOME_ROOT_ID,
    MAX_EDITOR_FILE_BYTES,
    REPO_ROOT,
    ROOTS_PATH,
    SKIP_SUFFIXES,
)
from roots import root_by_id

_ID_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


class WorkspaceError(ValueError):
    """Clone, open, or workspace config failed."""


def _posix(rel: str) -> str:
    return _posix_rel(rel)


def _read_raw_roots(path: Path) -> List[Dict[str, str]]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    raw = data.get("roots") if isinstance(data, dict) else None
    if not isinstance(raw, list):
        return []
    out: List[Dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        repo_id = item.get("id")
        repo_path = item.get("path")
        if not repo_id or not isinstance(repo_id, str):
            continue
        if not repo_path or not isinstance(repo_path, str):
            continue
        out.append({"id": repo_id, "path": repo_path})
    return out


def load_allowlist(path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Valid git checkouts from roots.json, or [] if the file is missing."""
    config_path = Path(path) if path is not None else ROOTS_PATH
    out: List[Dict[str, str]] = []
    seen_ids = set()
    for item in _read_raw_roots(config_path):
        if item["id"] in seen_ids:
            continue
        resolved = Path(item["path"]).expanduser()
        if not resolved.is_dir() or not (resolved / ".git").exists():
            continue
        seen_ids.add(item["id"])
        out.append({"id": item["id"], "path": str(resolved.resolve())})
    return out


def workspace_roots(
    roots: Optional[List[Dict[str, str]]] = None,
    repo_root: Optional[Path] = None,
) -> List[Dict[str, str]]:
    """This checkout first, then allowlisted roots, deduped by resolved path."""
    home = (repo_root or REPO_ROOT).resolve()
    home_id = home.name if home.name and home.name != "." else HOME_ROOT_ID
    out: List[Dict[str, str]] = [{"id": home_id, "path": str(home)}]
    seen = {str(home)}
    for root in roots or []:
        path = str(Path(root["path"]).expanduser().resolve())
        if path in seen:
            continue
        seen.add(path)
        out.append({"id": root["id"], "path": path})
    return out


def list_tracked_paths(root_path: Path) -> List[str]:
    """Every git-tracked relative path, not only indexable suffixes."""
    return sorted(_posix(p) for p in git_ls_files(Path(root_path)))


def nested_tree(paths: List[str]) -> Dict[str, object]:
    """Turn relative paths into ``{"dirs": {name: node}, "files": [name, ...]}``."""
    node: Dict[str, object] = {"dirs": {}, "files": []}
    for rel in paths:
        parts = [p for p in rel.split("/") if p]
        if not parts:
            continue
        cursor = node
        for i, part in enumerate(parts):
            last = i == len(parts) - 1
            if last:
                files = cursor["files"]
                assert isinstance(files, list)
                if part not in files:
                    files.append(part)
                continue
            dirs = cursor["dirs"]
            assert isinstance(dirs, dict)
            child = dirs.get(part)
            if child is None:
                child = {"dirs": {}, "files": []}
                dirs[part] = child
            cursor = child
    return node


def _tracked_rel(root_path: Path, repo_id: str, rel_path: str) -> Tuple[Path, str]:
    candidate = resolve_in_root(Path(root_path), rel_path)
    tracked = git_ls_files(Path(root_path))
    rel = _posix(str(candidate.relative_to(Path(root_path).resolve())))
    if rel not in tracked and rel_path.replace("\\", "/") not in tracked:
        raise IndexError_(
            "File is not git-tracked in {0} (ignored or untracked): {1}".format(
                repo_id, rel_path
            )
        )
    return candidate, rel


def read_workspace_file(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str
) -> str:
    root = root_by_id(roots, repo_id)
    candidate, _rel = _tracked_rel(Path(root["path"]), repo_id, rel_path)
    if not candidate.is_file():
        raise IndexError_("Not a file: {0}".format(rel_path))
    kind, notice = file_open_kind(candidate)
    if kind != "text":
        raise IndexError_(notice)
    return candidate.read_text(encoding="utf-8", errors="replace")


def write_workspace_file(
    roots: List[Dict[str, str]], repo_id: str, rel_path: str, text: str
) -> None:
    root = root_by_id(roots, repo_id)
    candidate, _rel = _tracked_rel(Path(root["path"]), repo_id, rel_path)
    if not candidate.is_file():
        raise IndexError_("Not a file: {0}".format(rel_path))
    kind, notice = file_open_kind(candidate)
    if kind != "text":
        raise IndexError_(notice)
    candidate.write_text(text, encoding="utf-8")


def file_open_kind(path: Path) -> Tuple[str, str]:
    """``text`` or a reason the editor should show a notice instead of bytes."""
    suffix = path.suffix.lower()
    if suffix in SKIP_SUFFIXES:
        return "binary", "Not a text file."
    try:
        size = path.stat().st_size
    except OSError:
        return "missing", "Not a file: {0}".format(path.name)
    if size > MAX_EDITOR_FILE_BYTES:
        return "large", "Too large to open."
    try:
        data = path.read_bytes()
    except OSError:
        return "missing", "Not a file: {0}".format(path.name)
    if b"\0" in data[:8192]:
        return "binary", "Not a text file."
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "binary", "Not a text file."
    return "text", ""


def clone_name_from_url(url: str) -> str:
    text = (url or "").strip().rstrip("/")
    if text.endswith(".git"):
        text = text[: -len(".git")]
    if not text:
        raise WorkspaceError("Git URL is required.")
    if ":" in text and "://" not in text:
        after = text.rsplit(":", 1)[-1]
        name = after.rsplit("/", 1)[-1]
    else:
        name = text.rsplit("/", 1)[-1]
    name = name.strip()
    if not name or name in (".", ".."):
        raise WorkspaceError("Could not derive a folder name from that URL.")
    return name


def _is_inside(path: Path, container: Path) -> bool:
    try:
        path.resolve().relative_to(container.resolve())
        return True
    except ValueError:
        return False


def _safe_id(name: str) -> str:
    cleaned = _ID_SAFE.sub("-", name).strip("-.")
    return cleaned or "repo"


def _unique_id(base: str, taken: set) -> str:
    if base not in taken:
        return base
    n = 2
    while True:
        candidate = "{0}-{1}".format(base, n)
        if candidate not in taken:
            return candidate
        n += 1


def _taken_ids(roots_path: Path, repo_root: Path) -> set:
    taken = {repo_root.name, HOME_ROOT_ID}
    for root in _read_raw_roots(roots_path):
        taken.add(root["id"])
    return taken


def _taken_paths(roots_path: Path, repo_root: Path) -> set:
    seen = {str(repo_root.resolve())}
    for root in _read_raw_roots(roots_path):
        try:
            seen.add(str(Path(root["path"]).expanduser().resolve()))
        except OSError:
            seen.add(root["path"])
    return seen


def _write_allowlist(roots_path: Path, roots: List[Dict[str, str]]) -> None:
    payload = {"roots": [{"id": r["id"], "path": r["path"]} for r in roots]}
    roots_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def add_existing_root(
    path: Path,
    roots_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
    repo_id: Optional[str] = None,
) -> Dict[str, str]:
    """Append a local git checkout to roots.json. Does not copy files."""
    dest = Path(path).expanduser().resolve()
    home = (repo_root or REPO_ROOT).resolve()
    config = Path(roots_path) if roots_path is not None else ROOTS_PATH
    if not dest.is_dir():
        raise WorkspaceError("Path does not exist or is not a directory.")
    if not (dest / ".git").exists():
        raise WorkspaceError("Not a git checkout (no .git): {0}".format(dest))
    if dest == home:
        raise WorkspaceError("That checkout is already the gagoo workspace.")
    if str(dest) in _taken_paths(config, home):
        raise WorkspaceError("Already in the workspace: {0}".format(dest))
    taken = _taken_ids(config, home)
    base = _safe_id(repo_id or dest.name)
    entry = {"id": _unique_id(base, taken), "path": str(dest)}
    current = _read_raw_roots(config)
    current.append(entry)
    _write_allowlist(config, current)
    return entry


def clone_repo(
    url: str,
    dest_parent: Path,
    roots_path: Optional[Path] = None,
    repo_root: Optional[Path] = None,
) -> Dict[str, str]:
    """git clone into dest_parent/name, then add that checkout to roots.json."""
    home = (repo_root or REPO_ROOT).resolve()
    config = Path(roots_path) if roots_path is not None else ROOTS_PATH
    name = clone_name_from_url(url)
    parent = Path(dest_parent).expanduser().resolve()
    if not parent.is_dir():
        raise WorkspaceError("Clone into folder does not exist: {0}".format(parent))
    dest = parent / name
    if _is_inside(dest, home) or _is_inside(parent, home):
        raise WorkspaceError(
            "The clone is not copied into the gagoo repo. Pick a folder outside it."
        )
    if dest.exists():
        raise WorkspaceError("Destination already exists: {0}".format(dest))
    try:
        proc = subprocess.run(
            ["git", "clone", "--", url, str(dest)],
            capture_output=True,
            timeout=120,
        )
    except subprocess.TimeoutExpired as exc:
        raise WorkspaceError("git clone timed out.") from exc
    except OSError as exc:
        raise WorkspaceError("git clone failed: {0}".format(exc)) from exc
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise WorkspaceError(err or "git clone failed.")
    return add_existing_root(dest, roots_path=config, repo_root=home, repo_id=name)
