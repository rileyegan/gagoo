from __future__ import annotations

from transcripts import load_messages, save_messages


def test_transcript_round_trip(tmp_path):
    messages = [
        {"role": "system", "content": "old-system"},
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]
    save_messages("phone-1", messages, directory=tmp_path)
    loaded = load_messages("phone-1", "new-system", directory=tmp_path)
    assert loaded[0]["content"] == "new-system"
    assert loaded[1]["content"] == "hi"
    assert loaded[2]["content"] == "hello"


def test_missing_session_starts_with_system(tmp_path):
    loaded = load_messages("none", "sys", directory=tmp_path)
    assert loaded == [{"role": "system", "content": "sys"}]
