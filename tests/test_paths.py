"""Checkout builds keep state beside the source. The packaged app does not."""

from pathlib import Path

import paths


def test_checkout_keeps_writable_files_next_to_the_source() -> None:
    root = Path(paths.__file__).resolve().parent
    assert paths.is_frozen() is False
    assert paths.bundle_root() == root
    assert paths.state_root() == root
    assert paths.CHATS_DIR == root / ".chats"
    assert paths.STATE_DIR == root / ".gagoo"
    assert paths.ROOTS_PATH == root / "roots.json"
    assert paths.VERSION_PATH == root / "VERSION"


def test_frozen_app_writes_under_application_support(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(paths, "is_frozen", lambda: True)
    monkeypatch.setattr(paths.Path, "home", lambda: tmp_path)
    found = paths.state_root()
    assert found == tmp_path / "Library" / "Application Support" / "Gagoo"
    assert found.is_dir()
