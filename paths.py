"""Canonical paths and defaults for gagoo."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent
INDEX_DIR = REPO_ROOT / ".index"
INDEX_FILE = INDEX_DIR / "chunks.json"
ROOTS_PATH = REPO_ROOT / "roots.json"
ROOTS_EXAMPLE_PATH = REPO_ROOT / "roots.example.json"
MCP_PATH = REPO_ROOT / "mcp.json"
MCP_EXAMPLE_PATH = REPO_ROOT / "mcp.example.json"

DEFAULT_MODEL = "qwen2.5:7b"
DEFAULT_EMBED_MODEL = "nomic-embed-text"
OLLAMA_HOST = "http://127.0.0.1:11434"
MAX_TOOL_ROUNDS = 8

# Text-ish files worth indexing. Large dumps (csv) stay out on purpose.
INDEX_SUFFIXES = {".md", ".py", ".txt", ".mdc", ".toml", ".yml", ".yaml"}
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
CHUNK_CHARS = 800
CHUNK_OVERLAP = 80
