from __future__ import annotations

from pathlib import Path

import pytest

from chats import (
    ChatError,
    create,
    delete,
    list_chats,
    load,
    load_windows,
    save,
    save_windows,
    title_from_messages,
)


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


def test_save_keeps_the_time_the_chat_was_opened(tmp_path: Path):
    store = tmp_path / "chats"
    first = create(store, messages=[{"role": "user", "content": "hello"}])
    opened = first["created_at"]
    first["messages"].append({"role": "assistant", "content": "hi"})
    save(first, store)
    assert load(first["id"], store)["created_at"] == opened


def test_list_empty_dir(tmp_path: Path):
    assert list_chats(tmp_path / "missing") == []


def test_windows_round_trip_is_not_a_chat(tmp_path: Path):
    store = tmp_path / "chats"
    first = create(store, messages=[{"role": "user", "content": "keep me"}])
    save_windows([first["id"], "missing"], first["id"], store)
    state = load_windows(store)
    assert state["open_ids"] == [first["id"], "missing"]
    assert state["active_id"] == first["id"]
    assert [row["id"] for row in list_chats(store)] == [first["id"]]
    save_windows([], "", store)
    assert load_windows(store)["open_ids"] == []


def test_load_windows_missing_or_broken(tmp_path: Path):
    assert load_windows(tmp_path / "missing")["open_ids"] == []
    store = tmp_path / "chats"
    store.mkdir()
    (store / "windows.json").write_text("{", encoding="utf-8")
    assert load_windows(store)["open_ids"] == []
