"""Agent Skills catalog. Index is name plus description. Bodies stay on disk.

Layout matches the public Agent Skills spec (agentskills.io): one directory
per skill, ``SKILL.md`` frontmatter, ``name`` equal to the directory, and
``allowed-tools`` as a space-separated list.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Tuple

BODY_MAX = 2000
DESCRIPTION_MAX = 1024
NAME_MAX = 64

_NAME = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_TOOL = re.compile(r"^[a-z][a-z0-9_]*$")


class SkillError(RuntimeError):
    """A skill file does not match the catalog rules."""


class Skill:
    def __init__(
        self,
        name: str,
        description: str,
        body: str,
        tools: List[str],
        metadata: Dict[str, str],
        startup: bool,
    ) -> None:
        self.name = name
        self.description = description
        self.body = body
        self.tools = list(tools)
        self.metadata = dict(metadata)
        self.startup = startup

    def index_line(self, desc_chars: int = 180) -> str:
        text = self.description
        if len(text) > desc_chars:
            text = text[: desc_chars - 1] + "…"
        return "{0}: {1}".format(self.name, text)


def valid_name(name: str) -> bool:
    if not name or len(name) > NAME_MAX or "--" in name:
        return False
    return _NAME.match(name) is not None


def split_frontmatter(text: str) -> Tuple[str, str]:
    if not text.startswith("---"):
        raise SkillError("SKILL.md needs frontmatter")
    rest = text[3:]
    if rest.startswith("\n"):
        rest = rest[1:]
    end = rest.find("\n---")
    if end < 0:
        raise SkillError("SKILL.md frontmatter is not closed")
    raw = rest[:end]
    body = rest[end + 4 :]
    if body.startswith("\n"):
        body = body[1:]
    return raw, body.strip()


def _read_meta(raw: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    meta: Dict[str, str] = {}
    nested: Dict[str, str] = {}
    in_metadata = False
    for line in raw.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        if line[0] in (" ", "\t"):
            if not in_metadata or ":" not in line:
                raise SkillError("Frontmatter indent is only valid under metadata")
            key, value = line.strip().split(":", 1)
            nested[key.strip()] = value.strip().strip('"').strip("'")
            continue
        if ":" not in line:
            raise SkillError("Frontmatter line has no key")
        key, value = line.split(":", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        in_metadata = key == "metadata" and value == ""
        if key != "metadata":
            meta[key] = value
    return meta, nested


def parse_skill_text(text: str, directory_name: str) -> Skill:
    raw, body = split_frontmatter(text)
    meta, nested = _read_meta(raw)
    name = meta.get("name") or ""
    if name != directory_name:
        raise SkillError(
            "{0}: name is {1!r}. It must match the directory.".format(
                directory_name, name
            )
        )
    if not valid_name(name):
        raise SkillError("{0}: name does not match the Agent Skills rules.".format(name))
    description = (meta.get("description") or "").strip()
    if not description or len(description) > DESCRIPTION_MAX:
        raise SkillError(
            "{0}: description must be 1-{1} characters.".format(name, DESCRIPTION_MAX)
        )
    if not body:
        raise SkillError("{0}: body is empty.".format(name))
    if len(body) > BODY_MAX:
        raise SkillError(
            "{0}: body is {1} characters. The cap is {2}.".format(
                name, len(body), BODY_MAX
            )
        )
    tools: List[str] = []
    for token in (meta.get("allowed-tools") or "").split():
        if _TOOL.match(token) is None:
            raise SkillError("{0}: tool {1!r} is not a tool name.".format(name, token))
        tools.append(token)
    startup = (nested.get("startup") or "").lower() == "true"
    return Skill(name, description, body, tools, nested, startup)


def load_catalog(repo_root: Path) -> Dict[str, Skill]:
    root = Path(repo_root) / "skills"
    if not root.is_dir():
        raise SkillError("No skills directory.")
    found: Dict[str, Skill] = {}
    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.name.startswith("."):
            continue
        path = child / "SKILL.md"
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SkillError("Could not read {0}/SKILL.md.".format(child.name)) from exc
        found[child.name] = parse_skill_text(text, child.name)
    if not found:
        raise SkillError("No skills in the catalog.")
    return found
