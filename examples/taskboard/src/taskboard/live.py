"""Live updates of a board through Supabase Realtime.

Each project has a private channel, `project:<id>`, that only its members may
join. It carries the changes of the project's tasks and the presence of the
members who view the board.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel
from realtime import (
    PresenceSync,
    RealtimeChannelOptions,
    RealtimePostgresChangesListenEvent,
)

from .supabase_schema import Tasks, TasksRow

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, AsyncIterator

    from realtime import RealtimeChannel, TableChangesMessage
    from supabase import AsyncClient


@dataclass(frozen=True)
class TaskChange:
    """A task that was created, changed or deleted."""

    event: RealtimePostgresChangesListenEvent
    task: TasksRow | None
    """The task after the change, or `None` when it was deleted."""
    task_id: int


class Viewer(BaseModel):
    """A member who has the board open."""

    user_id: uuid.UUID
    username: str


class LiveBoard:
    """The changes and the viewers of one project's board."""

    def __init__(self, channel: RealtimeChannel[TableChangesMessage[TasksRow]]) -> None:
        self._channel = channel
        self.changes: AsyncIterator[TaskChange] = _decoded(
            channel.postgres_changes(Tasks)
        )
        """The changes of the tasks, as they are committed."""

    def viewers(self) -> list[Viewer]:
        """Who views the board now, once per user."""
        return [
            Viewer.model_validate(presences[0].model_extra)
            for presences in self._channel.presence_state().values()
        ]

    async def viewer_updates(self) -> AsyncGenerator[list[Viewer]]:
        """The viewers now, then again whenever someone opens or leaves the
        board."""
        events = self._channel.presence_events()
        yield self.viewers()
        async for event in events:
            if isinstance(event, PresenceSync):
                yield self.viewers()


@asynccontextmanager
async def live_board(
    client: AsyncClient, project_id: int, viewer: Viewer
) -> AsyncGenerator[LiveBoard]:
    """Join the channel of a project as `viewer`, once the database streams the
    changes of its tasks.

    Row level security applies to inserts and updates, so only members receive
    them, and a change to a row that is gone by the time Realtime reads it is
    dropped. Realtime cannot filter deletes or check them against row level
    security, so every deleted task id comes through, of any project. After a
    reconnect, the viewer is no longer present.

    Raises:
        RealtimeAuthorizationError: When the user is not a member of the
            project.
        RealtimeChannelJoinError: When Realtime could not subscribe to the
            database.
    """
    in_project = Tasks.project_id == project_id
    options = (
        RealtimeChannelOptions()
        .private()
        .presence(key=str(viewer.user_id), enabled=True)
        .postgres_changes(
            RealtimePostgresChangesListenEvent.INSERT, Tasks, filter=in_project
        )
        .postgres_changes(
            RealtimePostgresChangesListenEvent.UPDATE, Tasks, filter=in_project
        )
        .postgres_changes(RealtimePostgresChangesListenEvent.DELETE, Tasks)
        .wait_for_postgres_changes()
    )
    async with client.realtime.channel(f"project:{project_id}", options) as channel:
        board = LiveBoard(channel)
        await channel.track(viewer.model_dump(mode="json"))
        yield board


async def _decoded(
    messages: AsyncIterator[TableChangesMessage[TasksRow]],
) -> AsyncGenerator[TaskChange]:
    async for message in messages:
        change = message.payload
        if change.record is not None:
            task = change.record.to_row()
            yield TaskChange(change.event, task, task.id)
        elif change.old_record is not None:
            yield TaskChange(change.event, None, change.old_record[Tasks.id])
