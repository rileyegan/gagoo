"""Load and validate the allowlist of other git checkouts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List, Optional

from paths import ROOTS_PATH


class RootsError(ValueError):
    """Invalid or missing roots config."""


def load_roots(path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Return a list of ``{"id", "path"}`` dicts.

    Each path must exist and contain a ``.git`` directory (or file, for worktrees).
    """
    config_path = Path(path) if path is not None else ROOTS_PATH
    if not config_path.is_file():
        raise RootsError(
            "No roots.json found. Copy roots.example.json to roots.json "
            "and set paths to git checkouts on this machine."
        )
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise RootsError("roots.json is not valid JSON.") from exc

    raw = data.get("roots")
    if not isinstance(raw, list) or not raw:
        raise RootsError("roots.json must contain a non-empty 'roots' list.")

    seen_ids = set()
    out: List[Dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            raise RootsError("Each roots entry must be an object with id and path.")
        repo_id = item.get("id")
        repo_path = item.get("path")
        if not repo_id or not isinstance(repo_id, str):
            raise RootsError("Each root needs a string 'id'.")
        if repo_id in seen_ids:
            raise RootsError("Duplicate root id: {0}".format(repo_id))
        seen_ids.add(repo_id)
        if not repo_path or not isinstance(repo_path, str):
            raise RootsError("Root '{0}' needs a string 'path'.".format(repo_id))
        resolved = Path(repo_path).expanduser().resolve()
        if not resolved.is_dir():
            raise RootsError(
                "Root '{0}' path does not exist or is not a directory: {1}".format(
                    repo_id, resolved
                )
            )
        git_meta = resolved / ".git"
        if not git_meta.exists():
            raise RootsError(
                "Root '{0}' is not a git checkout (no .git): {1}".format(
                    repo_id, resolved
                )
            )
        out.append({"id": repo_id, "path": str(resolved)})
    return out


def root_by_id(roots: List[Dict[str, str]], repo_id: str) -> Dict[str, str]:
    for root in roots:
        if root["id"] == repo_id:
            return root
    raise RootsError("Unknown repo id: {0}".format(repo_id))
