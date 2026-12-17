from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from realtime import RealtimeAuthorizationError, RealtimePostgresChangesListenEvent
from supabase import RealtimeClientOptions, create_async_client

from taskboard.board import NewTask
from taskboard.live import LiveBoard, TaskChange, Viewer, live_board
from taskboard.supabase_schema import TaskStatus

if TYPE_CHECKING:
    import uuid

    from taskboard.settings import Settings
    from taskboard.supabase_schema import ProjectsRow

    from .conftest import User


def viewer(user: User) -> Viewer:
    return Viewer(user_id=user.board.user_id, username=user.username)


async def next_change(
    live: LiveBoard, task_id: int, event: RealtimePostgresChangesListenEvent
) -> TaskChange:
    async for change in live.changes:
        if change.task_id == task_id and change.event is event:
            return change
    raise AssertionError("The subscription ended")


async def viewers_until(
    live: LiveBoard, user_id: uuid.UUID, *, present: bool
) -> list[Viewer]:
    async for viewers in live.viewer_updates():
        if any(v.user_id == user_id for v in viewers) is present:
            return viewers
    raise AssertionError("The subscription ended")


async def test_members_see_changes_live(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username)
    task = await alice.board.add_task(project.id, NewTask(title="Watch me"))

    async with live_board(alice.client, project.id, viewer(alice)) as live:
        await bob.board.move(task.id, TaskStatus.IN_REVIEW)
        updated = await asyncio.wait_for(
            next_change(live, task.id, RealtimePostgresChangesListenEvent.UPDATE), 10
        )
        assert updated.task is not None
        assert updated.task.status is TaskStatus.IN_REVIEW

        await bob.board.delete_task(task.id)
        deleted = await asyncio.wait_for(
            next_change(live, task.id, RealtimePostgresChangesListenEvent.DELETE), 10
        )
        assert deleted.task is None


async def test_members_see_who_views_the_board(
    alice: User, bob: User, project: ProjectsRow
) -> None:
    await alice.board.invite(project.id, bob.username)

    async with live_board(alice.client, project.id, viewer(alice)) as live:
        async with live_board(bob.client, project.id, viewer(bob)):
            viewers = await asyncio.wait_for(
                viewers_until(live, bob.board.user_id, present=True), 10
            )
            assert sorted(viewers, key=lambda v: v.username) == sorted(
                [viewer(alice), viewer(bob)], key=lambda v: v.username
            )

        viewers = await asyncio.wait_for(
            viewers_until(live, bob.board.user_id, present=False), 10
        )
        assert viewers == [viewer(alice)]


async def test_a_stranger_cannot_join_the_board(
    settings: Settings, carol: User, project: ProjectsRow
) -> None:
    """Realtime answers a rejected join after about 5 seconds, the default
    heartbeat timeout, so the client waits longer for the heartbeat."""
    async with await create_async_client(
        settings.supabase_url,
        settings.publishable_key,
        realtime=RealtimeClientOptions(heartbeat_timeout=15),
    ) as client:
        await client.auth.sign_in_with_password(
            email=carol.email, password=carol.password
        )
        with pytest.raises(RealtimeAuthorizationError):
            async with live_board(client, project.id, viewer(carol)):
                pass
