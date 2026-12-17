from __future__ import annotations

import datetime
import decimal
import secrets
from typing import TYPE_CHECKING

from taskboard.admin import StaleProject, archive_stale_projects, report
from taskboard.board import NewTask
from taskboard.supabase_schema import Projects

if TYPE_CHECKING:
    from supabase import Client

    from taskboard.supabase_schema import ProjectsRow

    from .conftest import User

NOW = datetime.datetime.now(datetime.UTC)


async def test_the_report_sees_every_project(
    admin: Client, alice: User, project: ProjectsRow
) -> None:
    yesterday = NOW.date() - datetime.timedelta(days=1)
    await alice.board.add_task(
        project.id,
        NewTask(title="Late", due_on=yesterday, estimate_hours=decimal.Decimal(4)),
    )

    result = report(admin, now=NOW)

    row = next(p for p in result.projects if p.id == project.id)
    assert (row.open_count, row.overdue_count, row.remaining_hours) == (1, 1, 4)
    assert project.slug in result.render()
    assert project.slug not in [stale.slug for stale in result.stale]


async def test_the_report_names_the_owners_of_stale_projects(
    admin: Client, alice: User, project: ProjectsRow
) -> None:
    await alice.board.add_task(project.id, NewTask(title="Forgotten"))

    result = report(admin, now=NOW + datetime.timedelta(days=31))

    assert StaleProject(project.slug, alice.email) in result.stale
    assert f"{project.slug}, owned by {alice.email}" in result.render()


async def test_stale_projects_are_archived(admin: Client, alice: User) -> None:
    stale = (
        admin.insert(Projects)
        .values(
            {
                "name": "Stale",
                "slug": f"stale-{secrets.token_hex(4)}",
                "owner_id": alice.board.user_id,
                "updated_at": NOW - datetime.timedelta(days=100),
            }
        )
        .returning()
        .single()
        .execute()
    )
    try:
        assert stale.slug in archive_stale_projects(admin, days=90)
        assert stale.slug not in archive_stale_projects(admin, days=90)
    finally:
        await alice.board.delete_project(stale.id)
