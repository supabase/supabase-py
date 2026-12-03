from __future__ import annotations

import datetime
import decimal
from typing import TYPE_CHECKING

from taskboard.admin import report
from taskboard.board import NewTask

if TYPE_CHECKING:
    from supabase import Client

    from taskboard.supabase_schema import ProjectsRow

    from .conftest import User


async def test_the_report_sees_every_project(
    admin: Client, alice: User, project: ProjectsRow
) -> None:
    yesterday = datetime.datetime.now(datetime.UTC).date() - datetime.timedelta(days=1)
    await alice.board.add_task(
        project.id, NewTask("Late", due_on=yesterday, estimate_hours=decimal.Decimal(4))
    )

    result = report(admin, now=datetime.datetime.now(datetime.UTC))

    row = next(p for p in result.projects if p.id == project.id)
    assert (row.open_count, row.overdue_count, row.remaining_hours) == (1, 1, 4)
    assert project.slug in result.render()
    assert row not in result.stale
