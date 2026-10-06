from __future__ import annotations

from pathlib import Path

import pytest

from chats import ChatError, create, delete, list_chats, load, save, title_from_messages


def test_title_from_first_user_line():
    messages = [
        {"role": "system", "content": "be local"},
        {"role": "user", "content": "What does run-pipe do?"},
        {"role": "assistant", "content": "It is the entry."},
    ]
    assert title_from_messages(messages) == "What does run-pipe do?"
    assert title_from_messages([]) == "New chat"


def test_create_list_load_save_delete(tmp_path: Path):
    store = tmp_path / "chats"
    first = create(
        store,
        model="qwen2.5:7b",
        messages=[{"role": "user", "content": "hello there"}],
    )
    assert first["title"] == "hello there"
    loaded = load(first["id"], store)
    assert loaded["messages"][0]["content"] == "hello there"
    loaded["messages"].append({"role": "assistant", "content": "hi"})
    loaded["title"] = title_from_messages(loaded["messages"])
    save(loaded, store)
    rows = list_chats(store)
    assert len(rows) == 1
    assert rows[0]["id"] == first["id"]
    second = create(store, messages=[{"role": "user", "content": "later"}])
    rows = list_chats(store)
    assert [row["id"] for row in rows][0] == second["id"]
    delete(first["id"], store)
    assert [row["id"] for row in list_chats(store)] == [second["id"]]
    with pytest.raises(ChatError, match="No chat"):
        load(first["id"], store)


def test_list_empty_dir(tmp_path: Path):
    assert list_chats(tmp_path / "missing") == []
