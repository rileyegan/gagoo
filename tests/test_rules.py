from __future__ import annotations

import pytest

from indexer import is_indexable
from paths import is_gak_rule_file
from rules import StandingRulesError, compose_system_prompt, load_standing_rules
from session import SYSTEM_PROMPT


def _always(body: str, web_search: bool = False) -> str:
    web = "webSearch: true\n" if web_search else ""
    return "---\nalwaysApply: true\n{0}---\n\n{1}\n".format(web, body)


def test_only_rules_dir_gak_counts():
    assert is_gak_rule_file("rules/voice.gak")
    assert not is_gak_rule_file("loose.gak")
    assert not is_gak_rule_file("nested/rules/voice.gak")
    assert not is_gak_rule_file("rules/sub/voice.gak")
    assert not is_gak_rule_file("rules/voice.md")
    assert not is_gak_rule_file("rules/voice.gag")
    assert not is_gak_rule_file(".cursor/rules/cursor.mdc")


def test_index_only_rules_gak():
    assert is_indexable("rules/voice.gak")
    assert not is_indexable("loose.gak")
    assert not is_indexable("rules/voice.gag")
    assert is_indexable("note.md")


def test_loads_always_apply_gak_not_mdc_or_optional(roots_file, mini_repo, tmp_path):
    gagoo = tmp_path / "gagoo"
    (gagoo / "rules").mkdir(parents=True)
    (gagoo / "rules" / "instructions.gak").write_text(_always("# Local gagoo voice\nBe brief."))
    (gagoo / "loose.gak").write_text("should-not-load")
    standing = load_standing_rules(
        [{"id": "mini", "path": str(mini_repo)}],
        gagoo_root=gagoo,
    )
    rels = [item.rel_path for item in standing.files]
    bodies = "\n".join(item.body for item in standing.files)
    assert "rules/instructions.gak" in rels
    assert any(item.rel_path == "rules/voice.gak" for item in standing.files)
    assert "pineapple-protocol-9" in bodies
    assert "Be brief." in bodies
    assert "optional-gak-not-injected" not in bodies
    assert "loose-gak-must-not-load" not in bodies
    assert "must never be injected" not in bodies
    assert not any(item.rel_path.endswith(".mdc") for item in standing.files)
    assert standing.web_search is False
    assert standing.run_at_start is False


def test_compose_includes_always_apply_only(roots_file, mini_repo, tmp_path):
    gagoo = tmp_path / "gagoo"
    gagoo.mkdir()
    standing = load_standing_rules(
        [{"id": "mini", "path": str(mini_repo)}],
        gagoo_root=gagoo,
    )
    prompt = compose_system_prompt(SYSTEM_PROMPT, standing)
    assert "pineapple-protocol-9" in prompt
    assert "alwaysApply: true" in prompt
    assert "optional-gak-not-injected" not in prompt
    assert "must never be injected" not in prompt


def test_always_apply_over_cap_raises(mini_repo, tmp_path):
    gagoo = tmp_path / "gagoo"
    (gagoo / "rules").mkdir(parents=True)
    (gagoo / "rules" / "big.gak").write_text(_always("x" * 50))
    with pytest.raises(StandingRulesError, match="prompt cap"):
        load_standing_rules(
            [{"id": "mini", "path": str(mini_repo)}],
            gagoo_root=gagoo,
            max_chars=20,
        )


def test_invalid_always_apply_raises(tmp_path):
    gagoo = tmp_path / "gagoo"
    (gagoo / "rules").mkdir(parents=True)
    (gagoo / "rules" / "bad.gak").write_text("---\nalwaysApply: yes\n---\n\nHi.\n")
    with pytest.raises(StandingRulesError, match="alwaysApply must be true or false"):
        load_standing_rules([], gagoo_root=gagoo)


def test_missing_tracked_rules_file_raises(tmp_path, mini_repo):
    # Point at a git repo whose tracked rules file we delete after commit.
    missing = mini_repo / "rules" / "voice.gak"
    missing.unlink()
    with pytest.raises(StandingRulesError, match="missing"):
        load_standing_rules(
            [{"id": "mini", "path": str(mini_repo)}],
            gagoo_root=tmp_path / "empty_gagoo",
        )


def test_web_search_frontmatter_enables_web_and_startup(tmp_path):
    gagoo = tmp_path / "gagoo"
    (gagoo / "rules").mkdir(parents=True)
    (gagoo / "rules" / "weather.gak").write_text(
        _always("Search the web for Chicago 60647 weather.", web_search=True)
    )
    standing = load_standing_rules([], gagoo_root=gagoo)
    assert standing.web_search is True
    assert standing.run_at_start is True
    assert "Chicago 60647" in standing.files[0].body
    prompt = compose_system_prompt(SYSTEM_PROMPT, standing)
    assert "webSearch: true" in prompt
    assert "web_search and fetch_url tools" in prompt


def test_finance_and_assistant_frontmatter(tmp_path):
    gagoo = tmp_path / "gagoo"
    (gagoo / "rules").mkdir(parents=True)
    (gagoo / "rules" / "life.gak").write_text(
        "---\nalwaysApply: true\nfinance: true\nassistant: true\n---\n\n"
        "Use query_spend for money. Use pantry_out when we are out of eggs.\n"
    )
    standing = load_standing_rules([], gagoo_root=gagoo)
    assert standing.feature("finance") is True
    assert standing.feature("kitchen") is True
    from domains import ToolFlags

    flags = ToolFlags()
    standing.apply_to_flags(flags)
    assert flags.finance is True
    assert flags.memory is True
    assert flags.kitchen is True


def test_session_uses_composed_prompt():
    from session import ChatSession

    class _C:
        model = "dummy"

    class _D:
        pass

    prompt = SYSTEM_PROMPT + "\n\n### rules/instructions.gak\nBe a test.\n"
    session = ChatSession(
        client=_C(),  # type: ignore[arg-type]
        dispatcher=_D(),  # type: ignore[arg-type]
        system_prompt=prompt,
    )
    assert session.messages[0]["role"] == "system"
    assert "Be a test." in session.messages[0]["content"]
