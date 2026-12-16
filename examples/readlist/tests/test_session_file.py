from __future__ import annotations

import stat
from typing import TYPE_CHECKING

from readlist.session_file import FileSessionStorage, default_session_path

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_keeps_items_in_a_private_file(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "session.json"
    storage = FileSessionStorage(path)

    storage.set_item("a", "1")
    storage.set_item("b", "2")

    assert FileSessionStorage(path).get_item("a") == "1"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_removes_the_file_with_its_last_item(tmp_path: Path) -> None:
    path = tmp_path / "session.json"
    storage = FileSessionStorage(path)
    storage.set_item("a", "1")
    storage.set_item("b", "2")

    storage.remove_item("a")
    assert storage.get_item("a") is None
    assert path.exists()

    storage.remove_item("b")
    assert not path.exists()
    assert storage.get_item("b") is None


def test_gives_each_project_its_own_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("READLIST_HOME", str(tmp_path))

    local = default_session_path("http://127.0.0.1:54321")
    hosted = default_session_path("https://abc.supabase.co")

    assert local.parent == tmp_path
    assert local != hosted
