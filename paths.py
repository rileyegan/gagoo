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
LIFE_GAK_PATH = REPO_ROOT / RULES_DIR_REL / "life.gak"
LIFE_GAK_EXAMPLE_PATH = REPO_ROOT / RULES_DIR_REL / "life.gak.example"
STANDING_RULES_MAX_CHARS = 100000

# Gitignored local assistant state (transcripts, memory, domain stores, serve token).
STATE_DIR = REPO_ROOT / ".gagoo"
SESSIONS_DIR = STATE_DIR / "sessions"
MEMORY_PATH = STATE_DIR / "memory.json"
KITCHEN_PATH = STATE_DIR / "kitchen.json"
CALENDAR_PATH = STATE_DIR / "calendar.json"
EMAIL_PATH = STATE_DIR / "email.json"
HOME_PATH = STATE_DIR / "home.json"
HEALTH_PATH = STATE_DIR / "health.json"
TRAVEL_PATH = STATE_DIR / "travel.json"
ACCOUNTS_PATH = STATE_DIR / "accounts.json"
AUTOMATIONS_PATH = STATE_DIR / "automations.json"
REPORTS_DIR = STATE_DIR / "reports"
SERVE_TOKEN_PATH = STATE_DIR / "serve-token"
SETTINGS_PATH = STATE_DIR / "settings.json"
AUTOMATIONS_LOG = STATE_DIR / "automations.log"
AUTOMATIONS_STATE = STATE_DIR / "automations.json"
NOTIFICATIONS_PATH = STATE_DIR / "notifications.json"
LEDGER_LOCK = STATE_DIR / "ledger-refresh.lock"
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
    ".sqlite",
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
