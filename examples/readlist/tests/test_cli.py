from __future__ import annotations

import re
import secrets
from typing import TYPE_CHECKING

import pytest

from readlist.__main__ import main

if TYPE_CHECKING:
    from pathlib import Path

    from .conftest import Project


@pytest.fixture
def cli(project: Project, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("READLIST_HOME", str(tmp_path))
    monkeypatch.setenv("READLIST_PASSWORD", secrets.token_urlsafe(16))


@pytest.mark.usefixtures("cli")
def test_a_session_lasts_across_commands(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    email = f"cli_{secrets.token_hex(4)}@example.com"

    main(["signup", email])
    assert len(list(tmp_path.glob("session-*.json"))) == 1
    main(["add", "https://peps.python.org/pep-0008/", "PEP 8", "--tag", "style"])
    added = re.search(r"Added #(\d+)", capsys.readouterr().out)
    assert added is not None
    item_id = added.group(1)
    main(["done", item_id, "--rating", "3"])
    main(["list"])
    main(["whoami"])
    output = capsys.readouterr().out
    assert f"[x] #{item_id} PEP 8 ***  (style)" in output
    assert email in output

    main(["logout"])
    assert list(tmp_path.glob("session-*.json")) == []
    with pytest.raises(SystemExit, match="Not signed in"):
        main(["list"])

    main(["login", email])
    main(["list", "--tag", "style"])
    assert "PEP 8" in capsys.readouterr().out


@pytest.mark.usefixtures("cli")
def test_errors_exit_with_a_message(capsys: pytest.CaptureFixture[str]) -> None:
    main(["signup", f"cli_{secrets.token_hex(4)}@example.com"])

    with pytest.raises(SystemExit) as raised:
        main(["rm", "999999"])

    assert raised.value.code == 1
    assert "No item #999999" in capsys.readouterr().err


@pytest.mark.usefixtures("cli")
def test_a_wrong_password_is_an_auth_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    email = f"cli_{secrets.token_hex(4)}@example.com"
    main(["signup", email])
    main(["logout"])
    monkeypatch.setenv("READLIST_PASSWORD", "not-the-password")

    with pytest.raises(SystemExit):
        main(["login", email])

    assert "readlist:" in capsys.readouterr().err
