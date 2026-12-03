"""Maintenance jobs, run with the secret key and the sync client.

The secret key bypasses row level security, so these jobs see every project.
Never sign a user in on this client.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .supabase_schema import ProjectOverview, ProjectOverviewRow, Projects

if TYPE_CHECKING:
    from supabase import Client


@dataclass(frozen=True)
class Report:
    projects: list[ProjectOverviewRow]
    stale: list[ProjectOverviewRow]

    def render(self) -> str:
        lines = [f"{'project':<24} {'open':>5} {'done':>5} {'late':>5} {'hours':>7}"]
        lines.extend(
            f"{project.slug:<24} {project.open_count or 0:>5} "
            f"{project.done_count or 0:>5} {project.overdue_count or 0:>5} "
            f"{project.remaining_hours or 0:>7.1f}"
            for project in self.projects
        )
        if self.stale:
            names = ", ".join(project.slug for project in self.stale)
            lines.append(f"No activity for 30 days: {names}")
        return "\n".join(lines)


def report(client: Client, *, now: datetime.datetime | None = None) -> Report:
    """Progress of every active project, and the ones nobody touched for 30
    days."""
    now = now or datetime.datetime.now(datetime.UTC)
    projects = (
        client.select(ProjectOverview)
        .where(ProjectOverview.archived_at.is_null())
        .order(ProjectOverview.overdue_count.desc().nulls_last())
        .order(ProjectOverview.slug)
        .execute()
    )
    cutoff = now - datetime.timedelta(days=30)
    stale = [
        project
        for project in projects
        if project.last_activity_at is not None and project.last_activity_at < cutoff
    ]
    return Report(projects, stale)


def archive_stale_projects(client: Client, *, days: int = 90) -> list[str]:
    """Archive the projects that were not updated for `days` days and return
    their slugs."""
    cutoff = datetime.datetime.now(datetime.UTC) - datetime.timedelta(days=days)
    return (
        client.update(Projects)
        .values({"archived_at": "now"})
        .where(Projects.archived_at.is_null() & (Projects.updated_at < cutoff))
        .returning(Projects.slug)
        .scalars()
        .execute()
    )
