"""Maintenance jobs, run with the secret key and the sync client.

The secret key bypasses row level security, so these jobs see every project,
and `auth_admin` reads the email of every user. Never sign a user in on this
client.
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .supabase_schema import ProjectOverview, ProjectOverviewRow, Projects

if TYPE_CHECKING:
    import uuid

    from supabase import Client


@dataclass(frozen=True)
class StaleProject:
    """A project nobody touched for 30 days, and whom to ask about it."""

    slug: str
    owner_email: str | None


@dataclass(frozen=True)
class Report:
    projects: list[ProjectOverviewRow]
    stale: list[StaleProject]

    def render(self) -> str:
        lines = [f"{'project':<24} {'open':>5} {'done':>5} {'late':>5} {'hours':>7}"]
        lines.extend(
            f"{project.slug:<24} {project.open_count:>5} {project.done_count:>5} "
            f"{project.overdue_count:>5} {project.remaining_hours:>7.1f}"
            for project in self.projects
        )
        if self.stale:
            lines.append("No activity for 30 days:")
            lines.extend(
                f"  {project.slug}, owned by {project.owner_email or 'a user without email'}"
                for project in self.stale
            )
        return "\n".join(lines)


def report(client: Client, *, now: datetime.datetime | None = None) -> Report:
    """Progress of every active project, and the owners of the ones nobody
    touched for 30 days."""
    now = now or datetime.datetime.now(datetime.UTC)
    projects = (
        client.select(ProjectOverview)
        .where(ProjectOverview.archived_at.is_null())
        .order(ProjectOverview.overdue_count.desc().nulls_last())
        .order(ProjectOverview.slug)
        .execute()
    )
    cutoff = now - datetime.timedelta(days=30)
    stale_ids = [
        project.id
        for project in projects
        if project.last_activity_at is not None and project.last_activity_at < cutoff
    ]
    return Report(projects, _with_owner_emails(client, stale_ids))


def _with_owner_emails(client: Client, project_ids: list[int]) -> list[StaleProject]:
    if not project_ids:
        return []
    owners = (
        client.select(Projects.slug, Projects.owner_id)
        .where(Projects.id.in_(project_ids))
        .order(Projects.slug)
        .execute()
    )
    emails: dict[uuid.UUID, str | None] = {
        owner_id: client.auth_admin.get_user_by_id(owner_id).user.email
        for owner_id in {owner_id for _, owner_id in owners}
    }
    return [StaleProject(slug, emails[owner_id]) for slug, owner_id in owners]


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
