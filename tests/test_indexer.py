from __future__ import annotations

from pathlib import Path

import pytest

from indexer import (
    build_index,
    index_contains_path_fragment,
    read_repo_file,
    search_index,
    stub_embed,
    IndexError_,
)
from roots import load_roots


def test_index_skips_gitignored_statements(roots_file, mini_repo):
    roots = load_roots(roots_file)
    index = build_index(roots, stub_embed, "stub")
    paths = [c["path"] for c in index["chunks"]]
    assert any(p.endswith("note.md") for p in paths)
    assert not index_contains_path_fragment(index, "statements")
    assert not index_contains_path_fragment(index, "statements-amended")
    assert not index_contains_path_fragment(index, "secret.csv")
    assert not index_contains_path_fragment(index, ".gagoo")
    assert not index_contains_path_fragment(index, "roots.json")
    assert not index_contains_path_fragment(index, "ledger.gak")
    blob = " ".join(c["text"] for c in index["chunks"])
    assert "pipeline-widget-42" in blob
    assert "ACCOUNT-999-SHOULD-NOT-INDEX" not in blob
    assert "PAGE-TEXT-SHOULD-NOT-INDEX" not in blob
    assert "GAGOO-STATE-SHOULD-NOT-INDEX" not in blob
    assert "ROOTS-JSON-SHOULD-NOT-INDEX" not in blob
    assert "LEDGER-GAK-SHOULD-NOT-INDEX" not in blob
    assert not index_contains_path_fragment(index, "loose.gak")
    assert "loose-gak-must-not-load" not in blob


def test_search_finds_tracked_note(roots_file):
    roots = load_roots(roots_file)
    index = build_index(roots, stub_embed, "stub")
    hits = search_index(index, "pipeline-widget-42", stub_embed, top_k=8)
    assert hits
    blob = " ".join(h.get("text") or "" for h in hits)
    assert "pipeline-widget-42" in blob


def test_read_tracked_file(roots_file):
    roots = load_roots(roots_file)
    text = read_repo_file(roots, "mini", "note.md")
    assert "pipeline-widget-42" in text


def test_read_rejects_gitignored(roots_file):
    roots = load_roots(roots_file)
    with pytest.raises(IndexError_, match="not git-tracked"):
        read_repo_file(roots, "mini", "statements/secret.csv")


def test_read_rejects_traversal(roots_file, tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text("should not be readable")
    roots = load_roots(roots_file)
    with pytest.raises(IndexError_, match="traversal"):
        read_repo_file(roots, "mini", "../outside.md")
