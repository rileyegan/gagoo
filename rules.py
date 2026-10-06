"""Standing `.gak` rules: markdown files that live only in ``rules/``.

Cursor `.mdc` is never loaded. A file is ignored unless it is ``rules/*.gak``.
YAML frontmatter ``alwaysApply: true`` means the session must read it before
chat starts and inject it into the system prompt. ``alwaysApply: false`` (or
omitted) means it is not injected; it can still be indexed for search.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from indexer import IndexError_, git_ls_files
from paths import (
    REPO_ROOT,
    RULES_DIR_REL,
    STANDING_RULES_MAX_CHARS,
    is_gak_rule_file,
)

FEATURE_KEYS = (
    "finance",
    "kitchen",
    "assistant",
    "memory",
    "calendar",
    "email",
    "home",
    "health",
    "sports",
    "travel",
)

ASSISTANT_FEATURES = (
    "memory",
    "kitchen",
    "calendar",
    "email",
    "home",
    "health",
    "sports",
    "travel",
)


class StandingRulesError(RuntimeError):
    """An alwaysApply rule could not be read; the session must not start."""


class StandingFile:
    def __init__(
        self,
        repo_id: str,
        rel_path: str,
        body: str,
        always_apply: bool,
        web_search: bool = False,
        run_at_start: bool = False,
        features: Optional[Dict[str, bool]] = None,
    ) -> None:
        self.repo_id = repo_id
        self.rel_path = rel_path
        self.body = body.strip()
        self.always_apply = always_apply
        self.web_search = web_search
        self.run_at_start = run_at_start
        self.features = dict(features or {})

    @property
    def label(self) -> str:
        if self.repo_id == "gagoo":
            return self.rel_path
        return "[{0}] {1}".format(self.repo_id, self.rel_path)


class StandingRules:
    def __init__(self, files: List[StandingFile]) -> None:
        self.files = files

    @property
    def web_search(self) -> bool:
        return any(item.web_search for item in self.files)

    @property
    def run_at_start(self) -> bool:
        return any(item.run_at_start for item in self.files)

    def feature(self, key: str) -> bool:
        if key != "finance" and any(item.features.get("assistant") for item in self.files):
            if key in ASSISTANT_FEATURES:
                return True
        return any(item.features.get(key) for item in self.files)

    def apply_to_flags(self, flags: Any) -> None:
        """Turn on ToolFlags that standing .gak files requested."""
        if self.feature("assistant") and hasattr(flags, "enable_assistant"):
            flags.enable_assistant()
        for key in FEATURE_KEYS:
            if key == "assistant":
                continue
            if self.feature(key) and hasattr(flags, key):
                setattr(flags, key, True)

    def summary(self) -> str:
        if not self.files:
            return "alwaysApply .gak files: none"
        names = ", ".join(item.label for item in self.files)
        extra = []
        if self.web_search:
            extra.append("webSearch on")
        if self.run_at_start:
            extra.append("run at start")
        suffix = " ({0})".format(", ".join(extra)) if extra else ""
        return "alwaysApply .gak ({0}, required before chat){1}: {2}".format(
            len(self.files), suffix, names
        )


STARTUP_WEB_PROMPT = (
    "Carry out your alwaysApply .gak instructions that set webSearch: true. "
    "You must call the web_search tool now. If snippets omit highs, lows, "
    "sunset, or dates, call fetch_url on the National Weather Service or "
    "other forecast URLs those rules name. Then give the full answer those "
    "rules ask for. Do not wait for another user request. Do not invent "
    "numbers or calendar dates. Do not print any URL in the answer."
)


def parse_frontmatter(text: str) -> Tuple[Dict[str, Any], str]:
    """Split optional YAML-ish `---` frontmatter from the markdown body."""
    if not text.startswith("---"):
        return {}, text
    rest = text[3:]
    if rest.startswith("\n"):
        rest = rest[1:]
    marker = "\n---"
    end = rest.find(marker)
    if end < 0:
        return {}, text
    raw = rest[:end]
    body = rest[end + len(marker) :].lstrip("\n")
    meta: Dict[str, Any] = {}
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        low = value.lower()
        if low in ("true", "false"):
            meta[key] = low == "true"
        else:
            meta[key] = value
    return meta, body


def _posix(rel: str) -> str:
    return rel.replace("\\", "/")


def _bool_flag(meta: Dict[str, Any], key: str, label: str, default: bool = False) -> bool:
    if key not in meta:
        return default
    value = meta[key]
    if value is True or value is False:
        return bool(value)
    raise StandingRulesError(
        "{0}: {1} must be true or false, not {2!r}.".format(label, key, value)
    )


def _always_apply_flag(meta: Dict[str, Any], label: str) -> bool:
    return _bool_flag(meta, "alwaysApply", label, default=False)


def gak_rels_on_disk(root: Path) -> List[str]:
    rules_dir = root / RULES_DIR_REL
    if not rules_dir.is_dir():
        return []
    names = []
    for path in sorted(rules_dir.glob("*.gak")):
        if path.is_file():
            names.append("{0}/{1}".format(RULES_DIR_REL, path.name))
    return names


def tracked_gak_rule_rels(root: Path) -> List[str]:
    try:
        tracked = git_ls_files(root)
    except IndexError_:
        return []
    return sorted(p for p in tracked if is_gak_rule_file(_posix(p)))


def _read_raw(root: Path, rel: str, label: str) -> str:
    path = root / rel
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise StandingRulesError(
            "Could not read rules file {0}: {1}".format(label, exc)
        ) from exc


def _parse_rule(repo_id: str, rel: str, raw: str) -> Optional[StandingFile]:
    label = "[{0}] {1}".format(repo_id, rel) if repo_id != "gagoo" else rel
    meta, body = parse_frontmatter(raw)
    always = _always_apply_flag(meta, label)
    if not always:
        return None
    body = body.strip()
    if not body:
        raise StandingRulesError(
            "alwaysApply file has no markdown body: {0}".format(label)
        )
    web = _bool_flag(meta, "webSearch", label, default=False)
    run = _bool_flag(meta, "runAtStart", label, default=False) or web
    features = {}
    for key in FEATURE_KEYS:
        if key in meta:
            features[key] = _bool_flag(meta, key, label, default=False)
    return StandingFile(
        repo_id,
        rel,
        body,
        always_apply=True,
        web_search=web,
        run_at_start=run,
        features=features,
    )


def files_from_root(
    repo_id: str,
    root_path: Path,
    require_tracked: bool,
) -> List[StandingFile]:
    """Load alwaysApply ``rules/*.gak`` files.

    Other roots: git-tracked only. Gagoo's own tree: any ``rules/*.gak`` on disk
    so edits apply before you commit.
    """
    rels = (
        tracked_gak_rule_rels(root_path)
        if require_tracked
        else gak_rels_on_disk(root_path)
    )
    out: List[StandingFile] = []
    for rel in rels:
        posix = _posix(rel)
        if not is_gak_rule_file(posix):
            continue
        label = "[{0}] {1}".format(repo_id, posix) if repo_id != "gagoo" else posix
        path = root_path / posix
        if not path.is_file():
            raise StandingRulesError(
                "Could not read required rules file (missing): {0}".format(label)
            )
        raw = _read_raw(root_path, posix, label)
        parsed = _parse_rule(repo_id, posix, raw)
        if parsed is not None:
            out.append(parsed)
    return out


def load_standing_rules(
    roots: Sequence[Dict[str, str]],
    gagoo_root: Optional[Path] = None,
    max_chars: int = STANDING_RULES_MAX_CHARS,
) -> StandingRules:
    files: List[StandingFile] = []
    home = gagoo_root if gagoo_root is not None else REPO_ROOT
    files.extend(files_from_root("gagoo", home, require_tracked=False))
    for root in roots:
        files.extend(
            files_from_root(root["id"], Path(root["path"]), require_tracked=True)
        )
    used = 0
    for item in files:
        n = len(item.body)
        if used + n > max_chars:
            raise StandingRulesError(
                "alwaysApply .gak files exceed the {0}-character prompt cap. "
                "Shorten files in rules/.".format(max_chars)
            )
        used += n
    return StandingRules(files)


def compose_system_prompt(base: str, standing: StandingRules) -> str:
    if not standing.files:
        return base
    parts = [
        base.rstrip(),
        "",
        "The `.gak` files below live in rules/ and have alwaysApply: true. "
        "They were read before this session started. Follow them. "
        "If a file has webSearch: true, the web_search and fetch_url tools "
        "are already on — you must call them; do not ask the user to enable "
        "a setting. Search snippets often lack numbers; fetch the forecast "
        "URL. Cursor `.mdc` rules are not used. "
        "If a file sets finance, kitchen, assistant, or other domain flags, "
        "those tools are already on — use them; do not claim you lack them.",
        "",
    ]
    for item in standing.files:
        parts.append("### {0}".format(item.label))
        parts.append(item.body)
        parts.append("")
    return "\n".join(parts).rstrip() + "\n"
