"""Live updates of a board through Supabase Realtime."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from realtime import (
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
    TableChangesMessage,
)

from .supabase_schema import Tasks, TasksRow

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from realtime import ChannelMessage
    from supabase import AsyncClient


@dataclass(frozen=True)
class TaskChange:
    """A task that was created, changed or deleted."""

    event: RealtimePostgresChangesListenEvent
    task: TasksRow | None
    """The task after the change, or `None` when it was deleted."""
    task_id: int


@asynccontextmanager
async def task_changes(
    client: AsyncClient, project_id: int
) -> AsyncGenerator[AsyncIterator[TaskChange]]:
    """Subscribe to the changes of the tasks of a project, wait until the
    database streams them, and give the changes as they are committed.

    Row level security applies to inserts and updates, so only members receive
    them, and a change to a row that is gone by the time Realtime reads it is
    dropped. Realtime cannot filter deletes or check them against row level
    security, so every deleted task id comes through, of any project.

    Raises:
        RealtimeChannelJoinError: When Realtime could not subscribe to the database.
    """
    options = (
        RealtimeChannelOptions()
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT,
            Tasks,
            filter=Tasks.project_id == project_id,
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.UPDATE,
            Tasks,
            filter=Tasks.project_id == project_id,
        )
        .postgres_changes(RealtimePostgresChangesListenEvent.DELETE, Tasks)
        .wait_for_postgres_changes()
    )
    async with client.realtime.channel(
        f"project-{project_id}-tasks", options
    ) as channel:
        yield _decoded(channel.messages())


async def _decoded(
    messages: AsyncIterator[ChannelMessage | TableChangesMessage[TasksRow]],
) -> AsyncGenerator[TaskChange]:
    async for message in messages:
        if not isinstance(message, TableChangesMessage):
            continue
        change = message.payload
        if change.record is not None:
            task = change.record.to_row()
            yield TaskChange(change.event, task, task.id)
        elif change.old_record is not None:
            yield TaskChange(change.event, None, change.old_record[Tasks.id])
