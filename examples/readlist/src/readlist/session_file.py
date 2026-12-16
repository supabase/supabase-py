"""Keeps the auth session in a file, so a sign in lasts across commands."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import override

from supabase import SyncSupportedStorage


def default_session_path(supabase_url: str) -> Path:
    """The session file of the project at `supabase_url`.

    It lives in `$READLIST_HOME`, or `~/.config/readlist` by default. Each
    project gets its own file, so a session for the local stack and one for a
    hosted project do not overwrite each other.
    """
    home = os.environ.get("READLIST_HOME")
    folder = Path(home) if home else Path.home() / ".config" / "readlist"
    digest = hashlib.sha256(supabase_url.encode()).hexdigest()[:12]
    return folder / f"session-{digest}.json"


class FileSessionStorage(SyncSupportedStorage):
    """A JSON file that maps storage keys to values, readable only by its owner."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> dict[str, str]:
        try:
            items: dict[str, str] = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        return items

    def _write(self, items: dict[str, str]) -> None:
        if not items:
            self.path.unlink(missing_ok=True)
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump(items, file)

    @override
    def get_item(self, key: str) -> str | None:
        return self._read().get(key)

    @override
    def set_item(self, key: str, value: str) -> None:
        self._write({**self._read(), key: value})

    @override
    def remove_item(self, key: str) -> None:
        items = self._read()
        items.pop(key, None)
        self._write(items)
