"""Canonical paths and defaults for gagoo."""

from __future__ import annotations

import sys
from pathlib import Path

APP_SUPPORT_NAME = "Gagoo"


def is_frozen() -> bool:
    """True when this process is the packaged Mac app, not a source checkout."""
    return bool(getattr(sys, "frozen", False))


def bundle_root() -> Path:
    """Read-only files: the source tree, or the packaged app's bundled data."""
    meipass = getattr(sys, "_MEIPASS", "")
    if is_frozen() and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


def state_root() -> Path:
    """Writable chats and config. The app uses Application Support."""
    if is_frozen():
        root = Path.home() / "Library" / "Application Support" / APP_SUPPORT_NAME
        root.mkdir(parents=True, exist_ok=True)
        return root
    return Path(__file__).resolve().parent


REPO_ROOT = bundle_root()
_STATE_ROOT = state_root()
VERSION_PATH = REPO_ROOT / "VERSION"
CHANGELOG_PATH = REPO_ROOT / "CHANGELOG.md"
INDEX_DIR = _STATE_ROOT / ".index"
INDEX_FILE = INDEX_DIR / "chunks.json"
CHATS_DIR = _STATE_ROOT / ".chats"
ROOTS_PATH = _STATE_ROOT / "roots.json"
HOME_ROOT_ID = "gagoo"
ROOTS_EXAMPLE_PATH = REPO_ROOT / "roots.example.json"
MCP_PATH = _STATE_ROOT / "mcp.json"
MCP_EXAMPLE_PATH = REPO_ROOT / "mcp.example.json"
RULES_DIR_REL = "rules"
INSTRUCTIONS_PATH = REPO_ROOT / RULES_DIR_REL / "instructions.gak"
LIFE_GAK_PATH = REPO_ROOT / RULES_DIR_REL / "life.gak"
LIFE_GAK_EXAMPLE_PATH = REPO_ROOT / RULES_DIR_REL / "life.gak.example"
STANDING_RULES_MAX_CHARS = 100000

# Gitignored local assistant state (transcripts, memory, domain stores, serve token).
STATE_DIR = _STATE_ROOT / ".gagoo"
SESSIONS_DIR = STATE_DIR / "sessions"
MEMORY_PATH = STATE_DIR / "memory.json"
KITCHEN_PATH = STATE_DIR / "kitchen.json"
CALENDAR_PATH = STATE_DIR / "calendar.json"
EMAIL_PATH = STATE_DIR / "email.json"
HOME_PATH = STATE_DIR / "home.json"
HEALTH_PATH = STATE_DIR / "health.json"
TRAVEL_PATH = STATE_DIR / "travel.json"
SERVE_TOKEN_PATH = STATE_DIR / "serve-token"
WEB_UI_PATH = REPO_ROOT / "web" / "index.html"
DEFAULT_SERVE_PORT = 8765
DEFAULT_SERVE_BIND = "127.0.0.1"
SESSION_ID_MAX = 64
SESSION_FILE_MAX_BYTES = 2 * 1024 * 1024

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
