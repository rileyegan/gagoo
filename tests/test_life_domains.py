from __future__ import annotations

from domains import DomainHub, ToolFlags, domain_tool_schemas
from tools import ToolDispatcher, enabled_tools, tool_names


def test_memory_survives_reload(tmp_path):
    hub = DomainHub(state_dir=tmp_path)
    dispatcher = ToolDispatcher(embed_fn=lambda text: [1.0], hub=hub)
    saved = dispatcher.dispatch(
        "remember", {"fact": "Instacart is essential grocery delivery"}
    )
    assert "remembered" in saved
    other = DomainHub(state_dir=tmp_path)
    listed = other.memory.recall("instacart")
    assert "essential grocery" in listed
    other.memory.forget(query="instacart")
    assert "No saved facts" in other.memory.recall("instacart")


def test_life_domain_tools(tmp_path):
    hub = DomainHub(state_dir=tmp_path, gameday_fn=lambda: "gameday-ok")
    d = ToolDispatcher(embed_fn=lambda text: [1.0], hub=hub)
    assert "added" in d.dispatch("calendar_add", {"title": "Kickoff", "date": "2026-09-16"})
    assert "Kickoff" in d.dispatch("whats_today", {"date": "2026-09-16"})
    assert "saved mail" in d.dispatch(
        "email_save_snippet",
        {"subject": "Order", "body": "2 Eggs\nMilk", "source": "Marianos"},
    )
    assert "Order" in d.dispatch("email_list", {"query": "marianos"})
    assert "added" in d.dispatch("checklist_add", {"list": "home", "text": "Change filter"})
    assert "Change filter" in d.dispatch("checklist_list", {"list": "home"})
    assert "ticked" in d.dispatch("checklist_tick", {"list": "home", "text": "filter"})
    assert "logged" in d.dispatch("habit_log", {"name": "walk", "date": "2026-09-15"})
    assert "saved health" in d.dispatch("health_note", {"text": "dentist next week"})
    assert "walk" in d.dispatch("health_list", {})
    assert "set" in d.dispatch("travel_pref", {"key": "home_airport", "value": "ORD"})
    assert "ORD" in d.dispatch("travel_pref", {})
    assert d.dispatch("sports_gameday", {}) == "gameday-ok"


def test_assistant_flag_adds_domain_tools_not_finance():
    flags = ToolFlags(repo=False)
    flags.enable_assistant()
    names = tool_names(domain_tool_schemas(flags))
    assert "remember" in names
    assert "pantry_out" in names
    assert "import_order" in names
    assert "whats_today" in names
    assert "query_spend" not in names
    flags.finance = True
    assert "query_spend" in tool_names(enabled_tools(flags=flags, repo=False))
