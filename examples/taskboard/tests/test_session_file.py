from __future__ import annotations

from typing import TYPE_CHECKING

from taskboard.session_file import FileSessionStorage, default_session_path

if TYPE_CHECKING:
    from pathlib import Path


def test_items_survive_a_new_storage(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "session.json"
    FileSessionStorage(path).set_item("key", "value")

    assert FileSessionStorage(path).get_item("key") == "value"
    assert path.stat().st_mode & 0o777 == 0o600


def test_removing_the_last_item_deletes_the_file(tmp_path: Path) -> None:
    storage = FileSessionStorage(tmp_path / "session.json")
    storage.set_item("one", "1")
    storage.set_item("two", "2")

    storage.remove_item("one")
    assert storage.get_item("one") is None
    assert storage.get_item("two") == "2"
    storage.remove_item("two")
    assert not storage.path.exists()


def test_each_project_gets_its_own_file(session_home: Path) -> None:
    local = default_session_path("http://127.0.0.1:23321")
    hosted = default_session_path("https://example.supabase.co")

    assert local.parent == session_home
    assert local != hosted
