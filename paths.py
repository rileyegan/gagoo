"""Canonical paths and defaults for gagoo."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
VERSION_PATH = REPO_ROOT / "VERSION"
CHANGELOG_PATH = REPO_ROOT / "CHANGELOG.md"
INDEX_DIR = REPO_ROOT / ".index"
INDEX_FILE = INDEX_DIR / "chunks.json"
CHATS_DIR = REPO_ROOT / ".chats"
ROOTS_PATH = REPO_ROOT / "roots.json"
HOME_ROOT_ID = "gagoo"
ROOTS_EXAMPLE_PATH = REPO_ROOT / "roots.example.json"
MCP_PATH = REPO_ROOT / "mcp.json"
MCP_EXAMPLE_PATH = REPO_ROOT / "mcp.example.json"
RULES_DIR_REL = "rules"
INSTRUCTIONS_PATH = REPO_ROOT / RULES_DIR_REL / "instructions.gak"
STANDING_RULES_MAX_CHARS = 100000

DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_EMBED_MODEL = "nomic-embed-text"
OLLAMA_HOST = "http://127.0.0.1:11434"
MAX_TOOL_ROUNDS = 12

# Text-ish files worth indexing. Large dumps (csv) stay out on purpose.
INDEX_SUFFIXES = {".md", ".py", ".txt", ".mdc", ".toml", ".yml", ".yaml", ".gak"}
INDEX_NAMES = {"requirements.txt", "requirements-dev.txt"}
SKIP_SUFFIXES = {
    ".csv",
    ".xlsx",
    ".xls",
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".zip",
    ".gguf",
    ".bin",
    ".pyc",
}
MAX_INDEX_FILE_BYTES = 512 * 1024
MAX_EDITOR_FILE_BYTES = MAX_INDEX_FILE_BYTES
CHUNK_CHARS = 800
CHUNK_OVERLAP = 80


def is_gak_rule_file(rel_path: str) -> bool:
    """True only for ``rules/<name>.gak`` at the git root (not nested, not elsewhere)."""
    posix = rel_path.replace("\\", "/")
    parts = posix.split("/")
    return (
        len(parts) == 2
        and parts[0] == RULES_DIR_REL
        and parts[1].endswith(".gak")
        and parts[1] != ".gak"
    )
