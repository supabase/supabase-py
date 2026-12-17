"""The time one signed in user logs on their tasks, on the sync client.

The entries live in `tracking.time_entries`, a schema of its own, so the
generated names carry a `Tracking` prefix. Row level security limits each
user to their own entries, so no query here filters by user.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING, Literal

from .supabase_schema import (
    Functions,
    TasksRow,
    TrackingTimeEntries,
    TrackingTimeEntriesRow,
)

if TYPE_CHECKING:
    import datetime

    from supabase import Client


class Timesheet:
    """What a signed in user can do with their time entries."""

    def __init__(self, client: Client) -> None:
        """Act through `client`, which must hold the session of the user."""
        self._client = client

    def open_tasks(self) -> list[TasksRow]:
        """The open tasks assigned to the user, to log time on."""
        return self._client.rpc(Functions.my_tasks(read_only=True)).execute()

    def log(
        self,
        task_id: int,
        minutes: int,
        *,
        note: str | None = None,
        logged_on: datetime.date | Literal["now"] = "now",
    ) -> TrackingTimeEntriesRow:
        """Log `minutes` on the task, on the database's today unless
        `logged_on` says otherwise."""
        return (
            self._client.insert(TrackingTimeEntries)
            .values(
                {
                    "task_id": task_id,
                    "minutes": minutes,
                    "note": note,
                    "logged_on": logged_on,
                }
            )
            .returning()
            .single()
            .execute()
        )

    def entries(
        self, *, since: datetime.date | None = None
    ) -> list[TrackingTimeEntriesRow]:
        """The entries of the user, the newest first."""
        query = self._client.select(TrackingTimeEntries)
        if since is not None:
            query = query.where(TrackingTimeEntries.logged_on >= since)
        return query.order(TrackingTimeEntries.logged_on.desc()).execute()

    def minutes_per_task(self, *, since: datetime.date | None = None) -> Counter[int]:
        """How many minutes the user logged on each task, summed by the
        database."""
        query = self._client.select(
            TrackingTimeEntries.task_id, TrackingTimeEntries.minutes.sum()
        )
        if since is not None:
            query = query.where(TrackingTimeEntries.logged_on >= since)
        return Counter(dict(query.execute()))

    def remove(self, entry_id: int) -> None:
        self._client.delete(TrackingTimeEntries).where(
            TrackingTimeEntries.id == entry_id
        ).execute()
