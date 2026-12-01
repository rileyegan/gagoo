"""A team file: which seats exist, and which skills each seat may use."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, List

from catalog import Skill, valid_name

KNOWN_FLAGS = {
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
    "web",
    "repo",
    "documents",
    "edits",
}


class TeamError(RuntimeError):
    """A team file does not match the catalog."""


class Worker:
    def __init__(self, ident: str, brief: str, skills: List[str]) -> None:
        self.id = ident
        self.brief = brief
        self.skills = list(skills)


class Team:
    def __init__(
        self,
        ident: str,
        ask: str,
        workers: List[Worker],
        flags: List[str],
    ) -> None:
        self.id = ident
        self.ask = ask
        self.workers = list(workers)
        self.flags = list(flags)

    def skill_ids(self) -> List[str]:
        found: List[str] = []
        for worker in self.workers:
            found.extend(worker.skills)
        return found


def load_team(path: Path, catalog: Dict[str, Skill]) -> Team:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TeamError("Could not read {0}.".format(path.name)) from exc
    if not isinstance(data, dict):
        raise TeamError("{0} must be an object.".format(path.name))
    ident = str(data.get("id") or "")
    if ident != path.stem or not valid_name(ident):
        raise TeamError("{0}: id must match the file name.".format(path.name))
    ask = str(data.get("ask") or "").strip()
    if not ask:
        raise TeamError("{0}: ask is empty.".format(ident))
    raw_workers = data.get("workers")
    if not isinstance(raw_workers, list) or not raw_workers:
        raise TeamError("{0}: workers must be a non-empty list.".format(ident))
    workers: List[Worker] = []
    seen_agents = set()
    seen_skills = set()
    for item in raw_workers:
        if not isinstance(item, dict):
            raise TeamError("{0}: a worker must be an object.".format(ident))
        agent = str(item.get("id") or "")
        if not valid_name(agent) or agent in seen_agents:
            raise TeamError("{0}: worker id {1!r} is missing or repeated.".format(ident, agent))
        seen_agents.add(agent)
        brief = str(item.get("brief") or "").strip()
        if not brief or len(brief) > 400:
            raise TeamError("{0}: {1} needs a brief of 1-400 characters.".format(ident, agent))
        raw_skills = item.get("skills")
        if not isinstance(raw_skills, list) or not raw_skills:
            raise TeamError("{0}: {1} needs skills.".format(ident, agent))
        cleaned: List[str] = []
        for skill_id in raw_skills:
            sid = str(skill_id)
            if sid not in catalog:
                raise TeamError("{0}: unknown skill {1}.".format(ident, sid))
            if sid in seen_skills:
                raise TeamError("{0}: skill {1} is on more than one worker.".format(ident, sid))
            seen_skills.add(sid)
            cleaned.append(sid)
        workers.append(Worker(agent, brief, cleaned))
    raw_flags = data.get("flags") or []
    if not isinstance(raw_flags, list):
        raise TeamError("{0}: flags must be a list.".format(ident))
    flags: List[str] = []
    for key in raw_flags:
        name = str(key)
        if name not in KNOWN_FLAGS:
            raise TeamError("{0}: unknown flag {1}.".format(ident, name))
        flags.append(name)
    return Team(ident, ask, workers, flags)


def apply_team_flags(team: Team, flags: object) -> None:
    for key in team.flags:
        if key == "assistant" and hasattr(flags, "enable_assistant"):
            flags.enable_assistant()
        elif hasattr(flags, key):
            setattr(flags, key, True)
