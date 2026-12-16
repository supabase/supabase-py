from __future__ import annotations

import asyncio
import datetime
import decimal
from typing import TYPE_CHECKING, cast

import pytest
from pydantic import ValidationError
from realtime import RealtimePostgresChangesListenEvent
from supabase import PostgrestAPIError, PostgrestErrorCode, StorageAPIError

from taskboard.board import NewTask, SlugTakenError
from taskboard.live import TaskChange, task_changes
from taskboard.supabase_schema import (
    MemberRole,
    Projects,
    ProjectsSettings,
    ProjectsSettingsNotifications,
    Tasks,
    TaskStatus,
)

if TYPE_CHECKING:
    from taskboard.supabase_schema import ProjectsRow, TasksInsert

    from .conftest import User

TODAY = datetime.datetime.now(datetime.UTC).date()


async def test_a_slug_is_unique(alice: User, bob: User, project: ProjectsRow) -> None:
    with pytest.raises(SlugTakenError):
        await bob.board.create_project("Copy", project.slug)


async def test_tasks_filter_by_label(alice: User, project: ProjectsRow) -> None:
    await alice.board.add_task(
        project.id, NewTask("Footer", priority=3, labels=("web",))
    )
    await alice.board.add_task(
        project.id, NewTask("Hero", priority=1, labels=("design", "web"))
    )
    await alice.board.add_task(project.id, NewTask("Invoices"))

    labelled = await alice.board.labelled(project.id, "web")

    assert [task.title for task in labelled] == ["Hero", "Footer"]


async def test_the_owner_is_a_member(alice: User, project: ProjectsRow) -> None:
    members = await alice.board.members(project.id)

    assert [(m.person.username, m.role) for m in members] == [
        (alice.username, MemberRole.OWNER)
    ]
    assert project.owner_id == alice.board.user_id
    assert project.settings == ProjectsSettings()


async def test_a_stranger_sees_nothing(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    task = await alice.board.add_task(project.id, NewTask("Secret"))

    assert project.id not in [p.id for p in await bob.board.projects()]
    assert await bob.board.task(task.id) is None
    board = await bob.board.board(project.id)
    assert all(not cards for cards in board.values())


async def test_roles_decide_who_may_write(
    alice: User, bob: User, carol: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username, MemberRole.EDITOR)
    with pytest.raises(PostgrestAPIError) as error:
        await bob.board.invite(project.id, carol.username, MemberRole.VIEWER)
    assert error.value.code == PostgrestErrorCode.INSUFFICIENT_PRIVILEGE
    await alice.board.invite(project.id, carol.username, MemberRole.VIEWER)

    task = await bob.board.add_task(project.id, NewTask("By an editor"))
    assert task.created_by == bob.board.user_id
    assert (await carol.board.task(task.id)) is not None
    with pytest.raises(PostgrestAPIError) as error:
        await carol.board.add_task(project.id, NewTask("By a viewer"))
    assert error.value.code == PostgrestErrorCode.INSUFFICIENT_PRIVILEGE


async def test_only_the_owner_deletes_a_project(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username, MemberRole.EDITOR)
    task = await alice.board.add_task(project.id, NewTask("Keep the file"))
    attachment = await alice.board.attach(task.id, "a.txt", b"kept", "text/plain")

    with pytest.raises(PermissionError):
        await bob.board.delete_project(project.id)

    assert await alice.board.download(attachment.id) == b"kept"


async def test_inviting_an_unknown_user_fails(
    alice: User, project: ProjectsRow
) -> None:
    with pytest.raises(PostgrestAPIError) as error:
        await alice.board.invite(project.id, "nobody_by_that_name")

    assert error.value.code == PostgrestErrorCode.NO_DATA_FOUND


async def test_a_task_keeps_its_completion_time(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    task = await alice.board.add_task(
        project.id,
        NewTask(
            "Ship it",
            description="Release the new version.",
            priority=0,
            labels=("release", "web"),
            due_on=TODAY,
            estimate_hours=decimal.Decimal("2.25"),
            assignee_id=bob.board.user_id,
        ),
    )
    assert task.status is TaskStatus.TODO
    assert task.labels == ["release", "web"]
    assert task.estimate_hours == decimal.Decimal("2.25")
    assert task.completed_at is None

    done = await alice.board.move(task.id, TaskStatus.DONE)
    assert done.completed_at is not None
    assert done.updated_at > task.updated_at

    reopened = await alice.board.move(task.id, TaskStatus.IN_REVIEW)
    assert reopened.completed_at is None


async def test_a_blocked_task_says_why(alice: User, project: ProjectsRow) -> None:
    task = await alice.board.add_task(project.id, NewTask("Waiting"))

    blocked = await alice.board.block(task.id, "Needs the API keys")
    assert (blocked.status, blocked.blocked_reason) == (
        TaskStatus.BLOCKED,
        "Needs the API keys",
    )
    board = await alice.board.board(project.id)
    assert [card.id for card in board[TaskStatus.BLOCKED]] == [task.id]
    assert board[TaskStatus.BLOCKED][0].is_overdue is False

    unblocked = await alice.board.unblock(task.id)
    assert (unblocked.status, unblocked.blocked_reason) == (
        TaskStatus.IN_PROGRESS,
        None,
    )


async def test_the_board_groups_cards_by_status(
    alice: User, project: ProjectsRow
) -> None:
    ids = await alice.board.add_tasks(project.id, ["One", "Two", "Three"])
    await alice.board.move(ids[1], TaskStatus.IN_PROGRESS)
    await alice.board.update_task(ids[2], {"priority": 0, "due_on": TODAY})

    board = await alice.board.board(project.id)

    assert list(board) == list(TaskStatus)
    assert [card.title for card in board[TaskStatus.TODO]] == ["Three", "One"]
    assert [card.id for card in board[TaskStatus.IN_PROGRESS]] == [ids[1]]


async def test_a_task_comes_with_its_discussion(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username)
    task = await alice.board.add_task(
        project.id, NewTask("Discuss", assignee_id=bob.board.user_id)
    )
    await bob.board.comment(task.id, "First")
    await alice.board.comment(task.id, "Second")
    attachment = await bob.board.attach(
        task.id, "notes/plan.txt", b"the plan", "text/plain"
    )

    detail = await alice.board.task(task.id)

    assert detail is not None
    assert detail.creator.username == alice.username
    assert detail.assignee is not None
    assert detail.assignee.username == bob.username
    assert [(c.author.username, c.body) for c in detail.comments] == [
        (bob.username, "First"),
        (alice.username, "Second"),
    ]
    assert [a.file_name for a in detail.attachments] == ["plan.txt"]
    assert attachment.object_path.startswith(f"{project.id}/{task.id}/")
    assert await alice.board.download(attachment.id) == b"the plan"
    assert "token=" in await alice.board.share_link(attachment.id)


async def test_files_are_private_to_members(
    alice: User, carol: User, project: ProjectsRow
) -> None:
    task = await alice.board.add_task(project.id, NewTask("Private file"))
    attachment = await alice.board.attach(task.id, "a.txt", b"secret", "text/plain")

    with pytest.raises(StorageAPIError):
        await carol.client.storage.from_("task-attachments").download(
            attachment.object_path
        )
    with pytest.raises(StorageAPIError):
        await carol.client.storage.from_("task-attachments").upload(
            f"{project.id}/{task.id}/intruder.txt", b"x"
        )


async def test_deleting_a_task_removes_its_files(
    alice: User, project: ProjectsRow
) -> None:
    task = await alice.board.add_task(project.id, NewTask("Short lived"))
    attachment = await alice.board.attach(task.id, "a.txt", b"gone", "text/plain")

    await alice.board.delete_task(task.id)

    with pytest.raises(StorageAPIError):
        await alice.client.storage.from_("task-attachments").download(
            attachment.object_path
        )


async def test_search_and_filters(alice: User, bob: User, project: ProjectsRow) -> None:
    await alice.board.invite(project.id, bob.username)
    late = await alice.board.add_task(
        project.id,
        NewTask(
            "Fix the login form",
            due_on=TODAY - datetime.timedelta(days=1),
            estimate_hours=decimal.Decimal(3),
            assignee_id=bob.board.user_id,
        ),
    )
    done = await alice.board.add_task(
        project.id,
        NewTask(
            "Form validation",
            description="The login form",
            estimate_hours=decimal.Decimal(1),
        ),
    )
    await alice.board.move(done.id, TaskStatus.DONE)
    await alice.board.add_task(project.id, NewTask("Unrelated"))

    found = await alice.board.search("login form", project_id=project.id)
    assert [task.id for task in found] == [late.id, done.id]
    open_only = await alice.board.search(
        "login form", project_id=project.id, open_only=True
    )
    assert [task.id for task in open_only] == [late.id]
    assert [task.id for task in await alice.board.overdue(project.id)] == [late.id]
    assert await alice.board.open_task_count(project.id) == 2
    assert late.id in [task.id for task in await bob.board.my_tasks()]

    counts = {row.status: row for row in await alice.board.status_counts(project.id)}
    assert counts[TaskStatus.TODO].task_count == 2
    assert counts[TaskStatus.TODO].estimate_hours == decimal.Decimal(3)
    assert counts[TaskStatus.DONE].task_count == 1


async def test_project_settings_follow_their_schema(
    alice: User, project: ProjectsRow
) -> None:
    settings = ProjectsSettings(
        wip_limit=2,
        notifications=ProjectsSettingsNotifications(email=False, digest="daily"),
    )
    created = await alice.board.create_project(
        "Configured", f"{project.slug}-cfg", settings=settings
    )
    try:
        assert await alice.board.project_settings(created.id) == settings
        with pytest.raises(PostgrestAPIError) as error:
            await (
                alice.client.update(Projects)
                .values({"settings": {"wip_limit": 0}})
                .where(Projects.id == created.id)
                .execute()
            )
        assert error.value.code == PostgrestErrorCode.CHECK_VIOLATION
    finally:
        await alice.board.delete_project(created.id)


async def test_writes_are_validated_before_they_are_sent(
    alice: User, project: ProjectsRow
) -> None:
    row = cast(
        "TasksInsert",
        {"project_id": project.id, "title": "x", "priority": "urgent"},
    )

    with pytest.raises(ValidationError):
        await alice.client.insert(Tasks).values(row).execute()


async def test_an_edge_function_writes_the_digest(
    alice: User, project: ProjectsRow
) -> None:
    ids = await alice.board.add_tasks(project.id, ["Open", "Closed"])
    await alice.board.move(ids[1], TaskStatus.DONE)

    digest = await alice.board.digest(project.id)

    assert digest.subject == f"{project.slug}: 1 open of 2"
    assert digest.body == "- Open (todo)"


async def test_archived_projects_leave_the_list(
    alice: User, project: ProjectsRow
) -> None:
    archived = await alice.board.archive_project(project.id)

    assert archived.archived_at is not None
    assert project.id not in [p.id for p in await alice.board.projects()]
    assert project.id in [
        p.id for p in await alice.board.projects(include_archived=True)
    ]


async def test_members_see_changes_live(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username)
    task = await alice.board.add_task(project.id, NewTask("Watch me"))

    async with task_changes(alice.client, project.id) as changes:

        async def next_change_of_task(
            event: RealtimePostgresChangesListenEvent,
        ) -> TaskChange:
            async for change in changes:
                if change.task_id == task.id and change.event is event:
                    return change
            raise AssertionError("The subscription ended")

        await bob.board.move(task.id, TaskStatus.IN_REVIEW)
        updated = await asyncio.wait_for(
            next_change_of_task(RealtimePostgresChangesListenEvent.UPDATE), 10
        )
        assert updated.task is not None
        assert updated.task.status is TaskStatus.IN_REVIEW

        await bob.board.delete_task(task.id)
        deleted = await asyncio.wait_for(
            next_change_of_task(RealtimePostgresChangesListenEvent.DELETE), 10
        )
        assert deleted.task is None
