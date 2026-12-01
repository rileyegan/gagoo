"""Seat routing, speech acts, and the episode ledger. No Ollama."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from acts import pack_facts, parse_facts, parse_route
from catalog import SkillError, load_catalog, parse_skill_text
from crew import (
    ROUTER_MAX,
    build_router_system,
    open_crew,
)
from domains import ToolFlags
from paths import REPO_ROOT
from rules import STARTUP_WEB_PROMPT
from session import ChatSession
from teams import TeamError, apply_team_flags, load_team


def _skill(root: Path, name: str, description: str, body: str, tools: str = "") -> None:
    folder = root / "skills" / name
    folder.mkdir(parents=True)
    folder.joinpath("SKILL.md").write_text(
        "---\n"
        "name: {0}\n"
        "description: {1}\n"
        "allowed-tools: {2}\n"
        "---\n\n"
        "{3}\n".format(name, description, tools, body),
        encoding="utf-8",
    )


def _team(root: Path, name: str, workers: list) -> None:
    folder = root / "teams"
    folder.mkdir(exist_ok=True)
    payload = {"id": name, "ask": "test ask", "workers": workers}
    (folder / "{0}.json".format(name)).write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def test_parse_route_takes_one_line_and_two_skills():
    assert parse_route("hello\n`ROUTE spend query-spend`") == (
        "spend",
        ["query-spend"],
    )
    agent, skills = parse_route("ROUTE spend query-spend pantry-out extra")
    assert agent == "spend"
    assert skills == ["query-spend", "pantry-out"]
    assert parse_route("no verb here") is None


def test_pack_facts_stops_at_the_cap():
    short = pack_facts([("lately", "30d"), ("instacart", "essential")])
    assert short == "FACT lately 30d\nFACT instacart essential"
    huge = pack_facts([("note", "x" * 900)])
    assert huge == ""
    mixed = pack_facts([("lately", "30d"), ("note", "y" * 900)])
    assert mixed == "FACT lately 30d"
    assert parse_facts("ignore\nFACT lately 30d\nFACT Bad key") == [("lately", "30d")]


def test_skill_name_must_match_directory_and_body_is_capped():
    with pytest.raises(SkillError):
        parse_skill_text(
            "---\nname: beta\ndescription: one\n---\n\nbody\n",
            "alpha",
        )
    body = "x" * 2001
    with pytest.raises(SkillError):
        parse_skill_text(
            "---\nname: alpha\ndescription: one\n---\n\n{0}\n".format(body),
            "alpha",
        )


def test_unknown_skill_and_missing_team(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY")
    _team(tmp_path, "demo", [{"id": "solo", "brief": "Does alpha.", "skills": ["missing"]}])
    catalog = load_catalog(tmp_path)
    with pytest.raises(TeamError):
        load_team(tmp_path / "teams" / "demo.json", catalog)
    with pytest.raises(TeamError):
        open_crew("missing", tmp_path / "state", REPO_ROOT)


def test_shipped_catalog_keeps_bodies_out_of_the_index():
    catalog = load_catalog(REPO_ROOT)
    general = load_team(REPO_ROOT / "teams" / "general.json", catalog)
    household = load_team(REPO_ROOT / "teams" / "household.json", catalog)
    assert catalog["chicago-forecast"].startup is True
    assert "web_search" in catalog["chicago-forecast"].tools
    assert "fetch_url" in catalog["chicago-forecast"].tools
    assert "superpowers" in catalog["find-root-cause"].metadata["upstream"]
    assert "superpowers" in catalog["verify-before-done"].metadata["upstream"]
    for team in (general, household):
        assert "seat-acts" not in team.skill_ids()
        system = build_router_system(team, catalog, "", [])
        assert system.startswith("Route one ask.")
        assert len(system) <= ROUTER_MAX
        for sid in team.skill_ids():
            assert catalog[sid].body not in system
            assert sid in system
    flags = ToolFlags(repo=False)
    apply_team_flags(household, flags)
    assert flags.finance is True
    assert flags.kitchen is True
    assert flags.memory is True


def test_one_skill_skips_the_router(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY", "search_repo")
    _team(tmp_path, "solo", [{"id": "solo", "brief": "Only alpha.", "skills": ["alpha"]}])
    crew = open_crew("solo", tmp_path / "state", tmp_path)
    calls = []

    def chat(messages, tools):
        calls.append(messages[0]["content"])
        return {"role": "assistant", "content": "ok"}

    turn = crew.complete("hi", [], chat, lambda name, args: "", ToolFlags(repo=True))
    assert len(calls) == 1
    assert calls[0].startswith("DO alpha")
    assert "ALPHA-BODY" in calls[0]
    assert "Route one ask." not in calls[0]
    assert turn.agent == "solo"
    episodes = list((tmp_path / "state" / "episodes").glob("ep_*.json"))
    assert len(episodes) == 1


def test_bad_route_falls_back_to_the_first_skill(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY")
    _skill(tmp_path, "beta", "beta-desc", "BETA-BODY")
    _team(
        tmp_path,
        "pair",
        [{"id": "repo", "brief": "Both.", "skills": ["alpha", "beta"]}],
    )
    crew = open_crew("pair", tmp_path / "state", tmp_path)
    seen = {"route": 0, "work": ""}

    def chat(messages, tools):
        system = messages[0]["content"]
        if system.startswith("Route one ask."):
            seen["route"] += 1
            return {"role": "assistant", "content": "I would pick something"}
        seen["work"] = system
        return {"role": "assistant", "content": "ok"}

    crew.complete("hi", [], chat, lambda name, args: "", ToolFlags(repo=False))
    assert seen["route"] == 2
    assert "ALPHA-BODY" in seen["work"]
    assert "BETA-BODY" not in seen["work"]


def test_startup_prompt_skips_the_router(tmp_path: Path):
    folder = tmp_path / "skills" / "forecast"
    folder.mkdir(parents=True)
    folder.joinpath("SKILL.md").write_text(
        "---\n"
        "name: forecast\n"
        "description: Use for the standing forecast task.\n"
        "allowed-tools: web_search fetch_url\n"
        "metadata:\n"
        '  startup: "true"\n'
        "---\n\n"
        "FORECAST-BODY\n",
        encoding="utf-8",
    )
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY")
    _team(
        tmp_path,
        "pair",
        [
            {
                "id": "repo",
                "brief": "Files and the forecast.",
                "skills": ["alpha", "forecast"],
            }
        ],
    )
    crew = open_crew("pair", tmp_path / "state", tmp_path)
    systems = []

    def chat(messages, tools):
        systems.append(messages[0]["content"])
        return {"role": "assistant", "content": "sunny"}

    crew.complete(STARTUP_WEB_PROMPT, [], chat, lambda name, args: "", ToolFlags(web=True))
    assert len(systems) == 1
    assert systems[0].startswith("DO forecast")
    assert "FORECAST-BODY" in systems[0]
    assert "ALPHA-BODY" not in systems[0]


def test_household_seat_refuses_another_seats_tool(tmp_path: Path):
    crew = open_crew("household", tmp_path / "state")
    flags = ToolFlags(repo=False, finance=True, kitchen=True, memory=True)
    seen = {"tools": None, "during": None, "router": "", "worker": ""}

    def chat(messages, tools):
        system = messages[0]["content"]
        if system.startswith("Route one ask."):
            seen["router"] = system
            return {"role": "assistant", "content": "ROUTE spend query-spend"}
        seen["worker"] = system
        if seen["during"] is None:
            seen["during"] = list(crew.episodes_dir.glob("ep_*.json"))
        seen["tools"] = tools
        if not any(item.get("role") == "tool" for item in messages):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "function": {"name": "pantry_out", "arguments": {"name": "milk"}},
                    }
                ],
            }
        return {"role": "assistant", "content": "could not update the pantry"}

    def dispatch(name, arguments):
        raise AssertionError(name)

    turn = crew.complete("we are out of milk", [], chat, dispatch, flags)
    assert seen["during"] == []
    assert "call pantry_out with that name" not in seen["router"]
    assert "Do not invent an amount." in seen["worker"]
    assert "call pantry_out with that name" not in seen["worker"]
    names = [(tool.get("function") or {}).get("name") for tool in seen["tools"]]
    assert names == ["query_spend"]
    assert turn.agent == "spend"
    episode = json.loads(next((tmp_path / "state" / "episodes").glob("ep_*.json")).read_text())
    assert episode["act"].startswith("EP spend query-spend pantry_out err")
    assert "call pantry_out with that name" not in json.dumps(episode)
    assert "Tool refused" in episode["traces"][0]


def test_mcp_schema_is_on_the_worker_not_in_the_route_text(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY", "search_repo")
    _team(tmp_path, "solo", [{"id": "solo", "brief": "Only alpha.", "skills": ["alpha"]}])
    crew = open_crew("solo", tmp_path / "state", tmp_path)
    flags = ToolFlags(
        repo=True,
        mcp_ollama_tools=[
            {"type": "function", "function": {"name": "mcp_echo", "parameters": {}}}
        ],
    )
    seen = {}

    def chat(messages, tools):
        seen["system"] = messages[0]["content"]
        seen["tools"] = tools
        return {"role": "assistant", "content": "ok"}

    crew.complete("hi", [], chat, lambda name, args: "", flags)
    names = [(tool.get("function") or {}).get("name") for tool in seen["tools"]]
    assert "search_repo" in names
    assert "mcp_echo" in names
    assert "mcp_echo" not in seen["system"]


def test_historian_folds_three_episodes_and_leaves_skills_alone(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY-SENTINEL", "search_repo")
    _skill(tmp_path, "beta", "beta-desc", "BETA-BODY-SENTINEL")
    _skill(tmp_path, "seat-acts", "Seat lines.", "SEAT-ACTS-BODY")
    _team(
        tmp_path,
        "pair",
        [{"id": "repo", "brief": "Both.", "skills": ["alpha", "beta"]}],
    )
    skill_bytes = (tmp_path / "skills" / "alpha" / "SKILL.md").read_bytes()
    crew = open_crew("pair", tmp_path / "state", tmp_path)
    routes = []
    hists = []
    works = []
    empty = {}

    def chat(messages, tools):
        system = messages[0]["content"]
        if system.startswith("Route one ask."):
            routes.append(system)
            return {"role": "assistant", "content": "ROUTE repo alpha"}
        if system.startswith("Write FACT lines."):
            hists.append(system)
            return {"role": "assistant", "content": "FACT marker set"}
        works.append(system)
        if "work" not in empty:
            empty["work"] = list(crew.episodes_dir.glob("ep_*.json"))
        if not any(item.get("role") == "tool" for item in messages):
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "1",
                        "function": {"name": "search_repo", "arguments": {"query": "x"}},
                    }
                ],
            }
        return {"role": "assistant", "content": "done"}

    def dispatch(name, arguments):
        return "TRACE-SECRET-99"

    for n in range(4):
        crew.complete("ask {0}".format(n), [], chat, dispatch, ToolFlags(repo=True))

    assert empty["work"] == []
    assert "BETA-BODY-SENTINEL" not in works[0]
    assert "ALPHA-BODY-SENTINEL" in works[0]
    assert len(hists) == 1
    assert "TRACE-SECRET-99" in hists[0]
    assert "ALPHA-BODY-SENTINEL" not in hists[0]
    assert "SEAT-ACTS-BODY" in hists[0]
    assert "FACT marker set" in routes[3]
    assert "TRACE-SECRET-99" not in routes[3]
    assert "FACT marker set" in works[-1]
    ledger = json.loads((tmp_path / "state" / "ledger.json").read_text())
    assert len(ledger["processed"]) == 3
    assert skill_bytes == (tmp_path / "skills" / "alpha" / "SKILL.md").read_bytes()
    episode = json.loads(next((tmp_path / "state" / "episodes").glob("ep_*.json")).read_text())
    assert "ALPHA-BODY-SENTINEL" not in json.dumps(episode)


def test_session_keeps_the_visible_thread_and_strips_urls(tmp_path: Path):
    _skill(tmp_path, "alpha", "alpha-desc", "ALPHA-BODY")
    _team(tmp_path, "solo", [{"id": "solo", "brief": "Only alpha.", "skills": ["alpha"]}])
    crew = open_crew("solo", tmp_path / "state", tmp_path)
    seen = []

    class _Client:
        def chat(self, messages, tools=None):
            seen.append([item.get("role") for item in messages])
            return {"role": "assistant", "content": "See https://example.com/a"}

    class _Disp:
        def dispatch(self, name, arguments):
            return ""

    session = ChatSession(
        client=_Client(),
        dispatcher=_Disp(),
        repo_enabled=False,
        crew=crew,
    )
    first = session.ask("one")
    second = session.ask("two")
    assert "http" not in first.lower()
    assert "example.com" in first
    assert second
    assert [item["role"] for item in session.messages] == [
        "system",
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert all("tool" not in roles for roles in seen)
    assert seen[1] == ["system", "user", "assistant", "user"]
    assert "team solo" in session.status_line()
    assert "seat solo" in session.status_line()
