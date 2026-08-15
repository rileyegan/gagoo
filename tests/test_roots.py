from __future__ import annotations

import json
from pathlib import Path

import pytest

from roots import RootsError, load_roots


def test_missing_roots_file(tmp_path: Path):
    with pytest.raises(RootsError, match="No roots.json"):
        load_roots(tmp_path / "roots.json")


def test_rejects_non_git_directory(tmp_path: Path):
    plain = tmp_path / "plain"
    plain.mkdir()
    cfg = tmp_path / "roots.json"
    cfg.write_text(
        json.dumps({"roots": [{"id": "plain", "path": str(plain)}]}),
        encoding="utf-8",
    )
    with pytest.raises(RootsError, match="not a git checkout"):
        load_roots(cfg)


def test_rejects_missing_directory(tmp_path: Path):
    cfg = tmp_path / "roots.json"
    cfg.write_text(
        json.dumps({"roots": [{"id": "ghost", "path": str(tmp_path / "nope")}]}),
        encoding="utf-8",
    )
    with pytest.raises(RootsError, match="does not exist"):
        load_roots(cfg)


def test_loads_git_root(roots_file: Path, mini_repo: Path):
    roots = load_roots(roots_file)
    assert len(roots) == 1
    assert roots[0]["id"] == "mini"
    assert Path(roots[0]["path"]) == mini_repo.resolve()
