"""Route one ask to one seat, then write the episode after the reply.

The chronologist is this module's episode writer: it records TRACE and EP
lines from the tool loop and does not call the model. The historian runs
only after every third new episode, replaces the fact list, and does not
edit skill files. Processed episode ids are remembered so each episode is
folded once (a ledger, not a second copy of the chat).
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from acts import clip, ep_line, pack_facts, parse_facts, parse_route, trace_line
from agent_loop import run_agent_loop
from catalog import Skill, load_catalog
from paths import REPO_ROOT
from rules import STARTUP_WEB_PROMPT
from teams import Team, TeamError, load_team
from tools import enabled_tools

ChatFn = Callable[..., Dict[str, Any]]
DispatchFn = Callable[[str, Dict[str, Any]], str]

ROUTER_MAX = 2000
HISTORIAN_EVERY = 3
HISTORIAN_MAX = 2500
ASK_CLIP = 240
NOTE_CLIP = 120
OUTCOME_CLIP = 400

SAFETY = (
    "You are gagoo. The model runs on this machine. "
    "Use only the tools in this request. "
    "Do not invent paths, amounts, or dates. "
    "Do not claim you read gitignored files. "
    "Do not print http or https URLs."
)


class Turn:
    def __init__(self, reply: str, agent: str, tools: List[str]) -> None:
        self.reply = reply
        self.agent = agent
        self.tools = list(tools)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def recent_block(history: Sequence[Dict[str, Any]], limit: int = 4, each: int = 200) -> str:
    rows: List[str] = []
    for item in list(history)[-limit:]:
        role = item.get("role")
        if role not in ("user", "assistant"):
            continue
        rows.append("{0}: {1}".format(role, clip(str(item.get("content") or ""), each)))
    return "\n".join(rows)


def build_router_system(
    team: Team,
    catalog: Dict[str, Skill],
    facts: str,
    history: Sequence[Dict[str, Any]],
) -> str:
    header = "Route one ask.\nReply with one line: ROUTE <agent> <skill>"
    agent_lines = ["Agents:"]
    for worker in team.workers:
        agent_lines.append("{0} — {1}".format(worker.id, clip(worker.brief, 200)))
        for sid in worker.skills:
            agent_lines.append("  {0}".format(catalog[sid].index_line()))
    base = header + "\n" + "\n".join(agent_lines)
    if len(base) > ROUTER_MAX:
        return base[:ROUTER_MAX]
    blocks = [base]
    room = ROUTER_MAX - len(base)
    if facts:
        fact_block = "Facts:\n" + facts
        if len(fact_block) + 1 <= room:
            blocks.append(fact_block)
            room -= len(fact_block) + 1
    recent = recent_block(history)
    if recent:
        recent_block_text = "Recent:\n" + recent
        if len(recent_block_text) + 1 <= room:
            blocks.append(recent_block_text)
    return "\n".join(blocks)


def build_worker_system(
    brief: str,
    skill_ids: Sequence[str],
    catalog: Dict[str, Skill],
    facts: str,
) -> str:
    lines = [
        "DO {0}".format(" ".join(skill_ids)),
        "Seat: {0}".format(brief),
        SAFETY,
    ]
    if facts:
        lines.append("Facts:")
        lines.append(facts)
    for sid in skill_ids:
        lines.append("### {0}".format(sid))
        lines.append(catalog[sid].body)
    return "\n".join(lines)


def build_historian_system(
    catalog: Dict[str, Skill],
    facts: str,
    episodes: Sequence[Dict[str, Any]],
) -> str:
    lines = ["Write FACT lines."]
    skill = catalog.get("seat-acts")
    if skill is not None:
        lines.append(skill.body)
    if facts:
        lines.append("Facts:")
        lines.append(facts)
    lines.append("Episodes:")
    head = "\n".join(lines)
    chunks: List[str] = []
    for episode in episodes:
        parts = [episode.get("act") or ""]
        parts.extend(episode.get("traces") or [])
        parts.append(episode.get("ask") or "")
        parts.append(episode.get("outcome") or "")
        chunks.append("\n".join(part for part in parts if part))
    body = "\n\n".join(chunks)
    text = head + "\n" + body
    if len(text) <= HISTORIAN_MAX:
        return text
    room = HISTORIAN_MAX - len(head) - 1
    if room < 1:
        return head[:HISTORIAN_MAX]
    return head + "\n" + body[-room:]


def schemas_for(flags: Any, names: Sequence[str]) -> List[Dict[str, Any]]:
    by_name: Dict[str, Dict[str, Any]] = {}
    for tool in enabled_tools(flags=flags):
        fn = (tool.get("function") or {}).get("name")
        if fn and fn not in by_name:
            by_name[fn] = tool
    picked: List[Dict[str, Any]] = []
    seen = set()
    for name in names:
        if name in seen or name not in by_name:
            continue
        seen.add(name)
        picked.append(by_name[name])
    return picked


class Crew:
    def __init__(self, team: Team, catalog: Dict[str, Skill], state_dir: Path) -> None:
        self.team = team
        self.catalog = catalog
        self.state_dir = Path(state_dir)
        self.episodes_dir = self.state_dir / "episodes"
        self.facts_path = self.state_dir / "facts.txt"
        self.ledger_path = self.state_dir / "ledger.json"

    def startup_assignment(self) -> Optional[Tuple[str, List[str]]]:
        for worker in self.team.workers:
            for skill_id in worker.skills:
                skill = self.catalog.get(skill_id)
                if skill is not None and skill.startup:
                    return worker.id, [skill_id]
        return None

    def complete(
        self,
        ask: str,
        history: Sequence[Dict[str, Any]],
        chat_fn: ChatFn,
        dispatch: DispatchFn,
        flags: Any,
    ) -> Turn:
        facts = self._read_facts()
        startup = None
        if ask.strip() == STARTUP_WEB_PROMPT.strip():
            startup = self.startup_assignment()
        if startup is not None:
            agent_id, skill_ids = startup
        elif self._needs_router():
            agent_id, skill_ids = self._route(ask, history, facts, chat_fn)
        else:
            worker = self.team.workers[0]
            agent_id, skill_ids = worker.id, [worker.skills[0]]
        worker = self._worker(agent_id)
        system = build_worker_system(worker.brief, skill_ids, self.catalog, facts)
        messages: List[Dict[str, Any]] = [{"role": "system", "content": system}]
        for item in list(history)[-4:]:
            if item.get("role") in ("user", "assistant"):
                messages.append(
                    {
                        "role": item["role"],
                        "content": clip(str(item.get("content") or ""), 800),
                    }
                )
        messages.append({"role": "user", "content": ask})
        allowed, schemas = self._tools(skill_ids, flags)
        trace: List[Dict[str, Any]] = []

        def wrapped(name: str, arguments: Dict[str, Any]) -> str:
            if name not in allowed:
                result = "Tool refused: {0} is not on this seat.".format(name)
                trace.append({"name": name, "ok": False, "note": clip(result, NOTE_CLIP)})
                return result
            raw = dispatch(name, arguments or {})
            text = raw if isinstance(raw, str) else str(raw)
            ok = not (
                text.startswith("Tool error")
                or text.startswith("Tool refused")
                or text.startswith("Unknown tool")
            )
            trace.append({"name": name, "ok": ok, "note": clip(text, NOTE_CLIP)})
            return text

        reply = run_agent_loop(chat_fn, messages, schemas or None, wrapped)
        self._write_episode(ask, agent_id, skill_ids, trace, reply)
        try:
            self._historian(chat_fn)
        except Exception:
            pass
        names: List[str] = []
        for tool in schemas:
            fn = (tool.get("function") or {}).get("name")
            if fn:
                names.append(fn)
        return Turn(reply, agent_id, names)

    def _needs_router(self) -> bool:
        return len(self.team.workers) > 1 or len(self.team.skill_ids()) > 1

    def _worker(self, agent_id: str):
        for worker in self.team.workers:
            if worker.id == agent_id:
                return worker
        return self.team.workers[0]

    def _assignment_ok(self, agent_id: str, skill_ids: Sequence[str]) -> bool:
        if not skill_ids:
            return False
        for worker in self.team.workers:
            if worker.id != agent_id:
                continue
            return all(sid in worker.skills for sid in skill_ids)
        return False

    def _route(
        self,
        ask: str,
        history: Sequence[Dict[str, Any]],
        facts: str,
        chat_fn: ChatFn,
    ) -> Tuple[str, List[str]]:
        system = build_router_system(self.team, self.catalog, facts, history)
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": ask},
        ]
        for _attempt in range(2):
            message = chat_fn(messages, None)
            parsed = parse_route(str(message.get("content") or ""))
            if parsed is not None and self._assignment_ok(parsed[0], parsed[1]):
                return parsed[0], list(parsed[1])
            messages = [
                {"role": "system", "content": system},
                {
                    "role": "user",
                    "content": ask + "\nReply with one line: ROUTE <agent> <skill>",
                },
            ]
        worker = self.team.workers[0]
        return worker.id, [worker.skills[0]]

    def _tools(
        self,
        skill_ids: Sequence[str],
        flags: Any,
    ) -> Tuple[set, List[Dict[str, Any]]]:
        wanted: List[str] = []
        for sid in skill_ids:
            wanted.extend(self.catalog[sid].tools)
        schemas = schemas_for(flags, wanted)
        present = {(tool.get("function") or {}).get("name") for tool in schemas}
        for tool in list(getattr(flags, "mcp_ollama_tools", None) or []):
            name = (tool.get("function") or {}).get("name")
            if name and name not in present:
                schemas.append(tool)
                present.add(name)
        allowed = {name for name in present if name}
        return allowed, schemas

    def _new_id(self) -> str:
        for _try in range(4):
            ident = "ep_" + uuid.uuid4().hex[:8]
            if not (self.episodes_dir / (ident + ".json")).exists():
                return ident
        return "ep_" + uuid.uuid4().hex

    def _write_episode(
        self,
        ask: str,
        agent: str,
        skills: Sequence[str],
        trace: List[Dict[str, Any]],
        reply: str,
    ) -> None:
        self.episodes_dir.mkdir(parents=True, exist_ok=True)
        ident = self._new_id()
        payload = {
            "id": ident,
            "at": _now(),
            "team": self.team.id,
            "agent": agent,
            "skills": list(skills),
            "ask": clip(ask, ASK_CLIP),
            "act": ep_line(agent, skills, trace),
            "traces": [
                trace_line(item["name"], bool(item["ok"]), item["note"]) for item in trace
            ],
            "tools": trace,
            "outcome": clip(reply, OUTCOME_CLIP),
        }
        path = self.episodes_dir / (ident + ".json")
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def _load_episodes(self) -> List[Dict[str, Any]]:
        if not self.episodes_dir.is_dir():
            return []
        found: List[Dict[str, Any]] = []
        for path in self.episodes_dir.glob("ep_*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(data, dict) and data.get("id"):
                found.append(data)
        found.sort(key=lambda item: (item.get("at") or "", item.get("id") or ""))
        return found

    def _processed(self) -> set:
        if not self.ledger_path.is_file():
            return set()
        try:
            data = json.loads(self.ledger_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return set()
        ids = data.get("processed") if isinstance(data, dict) else None
        if not isinstance(ids, list):
            return set()
        return {str(item) for item in ids}

    def _mark(self, ids: Sequence[str]) -> None:
        current = self._processed()
        current.update(ids)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(
            json.dumps({"processed": sorted(current)}, indent=2) + "\n",
            encoding="utf-8",
        )

    def _read_facts(self) -> str:
        if not self.facts_path.is_file():
            return ""
        try:
            text = self.facts_path.read_text(encoding="utf-8")
        except OSError:
            return ""
        return pack_facts(parse_facts(text))

    def _historian(self, chat_fn: ChatFn) -> None:
        done = self._processed()
        pending = [ep for ep in self._load_episodes() if ep.get("id") not in done]
        if len(pending) < HISTORIAN_EVERY:
            return
        batch = pending[:HISTORIAN_EVERY]
        facts = self._read_facts()
        system = build_historian_system(self.catalog, facts, batch)
        message = chat_fn(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": "Fold these episodes into FACT lines."},
            ],
            None,
        )
        packed = pack_facts(parse_facts(str(message.get("content") or "")))
        if packed:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            self.facts_path.write_text(packed + "\n", encoding="utf-8")
        self._mark([str(ep["id"]) for ep in batch])


def open_crew(name: str, state_dir: Path, repo_root: Optional[Path] = None) -> Crew:
    root = REPO_ROOT if repo_root is None else Path(repo_root)
    catalog = load_catalog(root)
    path = root / "teams" / "{0}.json".format(name)
    if not path.is_file():
        raise TeamError("No team {0}. Expected teams/{0}.json.".format(name))
    return Crew(load_team(path, catalog), catalog, state_dir)
