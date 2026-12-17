from __future__ import annotations

import datetime
from typing import TYPE_CHECKING

import pytest
from supabase import PostgrestAPIError, PostgrestErrorCode

from taskboard.__main__ import connect
from taskboard.board import NewTask
from taskboard.timesheet import Timesheet

if TYPE_CHECKING:
    from pathlib import Path

    from supabase import Client

    from taskboard.settings import Settings
    from taskboard.supabase_schema import ProjectsRow

    from .conftest import User

TODAY = datetime.datetime.now(datetime.UTC).date()


async def test_time_adds_up_per_task(
    alice: User, alice_sync: Client, project: ProjectsRow
) -> None:
    design = await alice.board.add_task(
        project.id, NewTask(title="Design", assignee_id=alice.board.user_id)
    )
    build = await alice.board.add_task(project.id, NewTask(title="Build"))
    timesheet = Timesheet(alice_sync)

    timesheet.log(design.id, 90, note="Sketches")
    timesheet.log(design.id, 30)
    old = timesheet.log(build.id, 45, logged_on=TODAY - datetime.timedelta(days=30))

    assert design.id in [task.id for task in timesheet.open_tasks()]
    assert timesheet.minutes_per_task(since=TODAY) == {design.id: 120}
    assert timesheet.minutes_per_task()[build.id] == 45
    timesheet.remove(old.id)
    assert build.id not in timesheet.minutes_per_task()


async def test_only_members_log_time(
    settings: Settings,
    alice: User,
    bob: User,
    alice_sync: Client,
    project: ProjectsRow,
    session_home: Path,
) -> None:
    task = await alice.board.add_task(project.id, NewTask(title="Private"))
    Timesheet(alice_sync).log(task.id, 10)

    with connect(settings) as client:
        client.auth.sign_in_with_password(email=bob.email, password=bob.password)
        timesheet = Timesheet(client)
        with pytest.raises(PostgrestAPIError) as error:
            timesheet.log(task.id, 10)
        assert error.value.code == PostgrestErrorCode.INSUFFICIENT_PRIVILEGE
        assert timesheet.entries() == []
