"""Index tracked files in allowlisted git repos and search the local store."""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Set

from paths import (
    CHUNK_CHARS,
    CHUNK_OVERLAP,
    INDEX_FILE,
    INDEX_NAMES,
    INDEX_SUFFIXES,
    MAX_INDEX_FILE_BYTES,
    SKIP_SUFFIXES,
    is_gak_rule_file,
)
from roots import root_by_id

EmbedFn = Callable[[str], List[float]]


class IndexError_(RuntimeError):
    """Indexing or search failed."""


def stub_embed(text: str, dim: int = 32) -> List[float]:
    """Deterministic stand-in so tests do not need nomic-embed-text."""
    vec = [0.0] * dim
    data = text.encode("utf-8", errors="ignore")
    if not data:
        return vec
    for i, byte in enumerate(data):
        vec[i % dim] += byte / 255.0
    return vec


def git_ls_files(root: Path) -> Set[str]:
    proc = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"],
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise IndexError_("git ls-files failed in {0}: {1}".format(root, err))
    parts = proc.stdout.split(b"\0")
    return {p.decode("utf-8", errors="replace") for p in parts if p}


def is_indexable(rel_path: str) -> bool:
    name = Path(rel_path).name
    suffix = Path(rel_path).suffix.lower()
    if suffix in SKIP_SUFFIXES:
        return False
    if suffix == ".gak":
        return is_gak_rule_file(rel_path)
    if name in INDEX_NAMES:
        return True
    return suffix in INDEX_SUFFIXES


def chunk_text(text: str, size: int = CHUNK_CHARS, overlap: int = CHUNK_OVERLAP) -> List[str]:
    text = text.replace("\r\n", "\n")
    if len(text) <= size:
        stripped = text.strip()
        return [stripped] if stripped else []
    chunks: List[str] = []
    start = 0
    length = len(text)
    while start < length:
        end = min(start + size, length)
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _posix_rel(rel: str) -> str:
    return rel.replace("\\", "/")


def resolve_in_root(root: Path, rel: str) -> Path:
    """Return an existing-or-not path under root; reject traversal and absolutes."""
    if not rel or not isinstance(rel, str):
        raise IndexError_("Path is required.")
    candidate_raw = Path(rel)
    if candidate_raw.is_absolute():
        raise IndexError_("Absolute paths are not allowed.")
    parts = candidate_raw.parts
    if ".." in parts:
        raise IndexError_("Path traversal is not allowed.")
    root_res = root.resolve()
    candidate = (root_res / candidate_raw).resolve()
    try:
        candidate.relative_to(root_res)
    except ValueError as exc:
        raise IndexError_("Path escapes repo root.") from exc
    return candidate


def read_repo_file(roots: List[Dict[str, str]], repo_id: str, rel_path: str) -> str:
    root = root_by_id(roots, repo_id)
    root_path = Path(root["path"])
    candidate = resolve_in_root(root_path, rel_path)
    tracked = git_ls_files(root_path)
    rel = _posix_rel(str(candidate.relative_to(root_path.resolve())))
    if rel not in tracked and rel_path.replace("\\", "/") not in tracked:
        raise IndexError_(
            "File is not git-tracked in {0} (ignored or untracked): {1}".format(
                repo_id, rel_path
            )
        )
    if not candidate.is_file():
        raise IndexError_("Not a file: {0}".format(rel_path))
    return candidate.read_text(encoding="utf-8", errors="replace")


def _index_one_root(
    repo_id: str,
    root_path: Path,
    embed_fn: EmbedFn,
) -> List[Dict[str, Any]]:
    tracked = sorted(git_ls_files(root_path))
    chunks: List[Dict[str, Any]] = []
    for rel in tracked:
        if not is_indexable(rel):
            continue
        full = root_path / rel
        if not full.is_file():
            continue
        try:
            size = full.stat().st_size
        except OSError:
            continue
        if size > MAX_INDEX_FILE_BYTES:
            continue
        try:
            text = full.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i, piece in enumerate(chunk_text(text)):
            chunks.append(
                {
                    "repo": repo_id,
                    "path": _posix_rel(rel),
                    "chunk": i,
                    "text": piece,
                    "embedding": embed_fn(piece),
                }
            )
    return chunks


def build_index(
    roots: List[Dict[str, str]],
    embed_fn: EmbedFn,
    embed_model: str,
) -> Dict[str, Any]:
    all_chunks: List[Dict[str, Any]] = []
    for root in roots:
        all_chunks.extend(
            _index_one_root(root["id"], Path(root["path"]), embed_fn)
        )
    return {
        "version": 1,
        "embed_model": embed_model,
        "chunks": all_chunks,
    }


def save_index(index: Dict[str, Any], dest: Optional[Path] = None) -> Path:
    path = dest or INDEX_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(index), encoding="utf-8")
    return path


def load_index(src: Optional[Path] = None) -> Dict[str, Any]:
    path = src or INDEX_FILE
    if not path.is_file():
        raise IndexError_(
            "No search index at {0}. Run: python3 index-repo.py".format(path)
        )
    return json.loads(path.read_text(encoding="utf-8"))


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def search_index(
    index: Dict[str, Any],
    query: str,
    embed_fn: EmbedFn,
    top_k: int = 6,
) -> List[Dict[str, Any]]:
    qvec = embed_fn(query)
    scored: List[Dict[str, Any]] = []
    for chunk in index.get("chunks") or []:
        vec = chunk.get("embedding") or []
        score = cosine(qvec, vec)
        scored.append(
            {
                "repo": chunk.get("repo"),
                "path": chunk.get("path"),
                "chunk": chunk.get("chunk"),
                "text": chunk.get("text"),
                "score": score,
            }
        )
    scored.sort(key=lambda row: row["score"], reverse=True)
    return scored[:top_k]


def format_search_hits(hits: List[Dict[str, Any]]) -> str:
    if not hits:
        return "No matching chunks in the local index."
    blocks = []
    for hit in hits:
        excerpt = (hit.get("text") or "").strip()
        if len(excerpt) > 600:
            excerpt = excerpt[:600] + "…"
        blocks.append(
            "[{repo}] {path} (score {score:.3f})\n{excerpt}".format(
                repo=hit.get("repo"),
                path=hit.get("path"),
                score=float(hit.get("score") or 0.0),
                excerpt=excerpt,
            )
        )
    return "\n\n".join(blocks)


def index_contains_path_fragment(index: Dict[str, Any], fragment: str) -> bool:
    needle = fragment.replace("\\", "/").lower()
    for chunk in index.get("chunks") or []:
        path = str(chunk.get("path") or "").replace("\\", "/").lower()
        blob = "{0}/{1}".format(chunk.get("repo"), path)
        if needle in path or needle in blob:
            return True
    return False
