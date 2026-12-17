from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from taskboard.__main__ import main
from taskboard.board import NewTask
from taskboard.session_file import default_session_path

if TYPE_CHECKING:
    from pathlib import Path

    from taskboard.settings import Settings
    from taskboard.supabase_schema import ProjectsRow

    from .conftest import User


async def test_a_login_lasts_across_commands(
    settings: Settings,
    alice: User,
    project: ProjectsRow,
    session_home: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    task = await alice.board.add_task(
        project.id, NewTask(title="Write docs", assignee_id=alice.board.user_id)
    )
    monkeypatch.setenv("TASKBOARD_PASSWORD", alice.password)

    main(["login", alice.email])
    assert default_session_path(settings.supabase_url).exists()
    main(["tasks"])
    main(["log", str(task.id), "90", "--note", "First draft"])
    main(["time"])
    main(["logout"])

    output = capsys.readouterr().out
    assert f"#{task.id} Write docs (todo)" in output
    assert f"#{task.id}: 1.5 hours" in output
    assert not default_session_path(settings.supabase_url).exists()
    with pytest.raises(SystemExit, match="Not signed in"):
        main(["time"])


def test_a_wrong_password_fails(
    settings: Settings,
    alice: User,
    session_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("TASKBOARD_PASSWORD", "wrong-password")

    with pytest.raises(SystemExit) as exit_info:
        main(["login", alice.email])
    assert exit_info.value.code == 1
