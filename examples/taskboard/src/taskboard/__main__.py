"""Command line of the taskboard example.

taskboard demo     walk through the board as two users
taskboard report   print the progress of every project (secret key)
taskboard serve    run the HTTP API on http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import decimal
import secrets
import sys
from typing import TYPE_CHECKING

from realtime import RealtimePostgresChangesListenEvent
from supabase import (
    AsyncClient,
    AuthApiError,
    create_async_client,
    create_client,
)
from supabase_auth import SignInWithPassword, SignUpWithPassword

from .admin import report
from .board import Board, NewTask
from .live import TaskChange, task_changes
from .settings import Settings
from .supabase_schema import MemberRole, ProjectsColor, TasksRow, TaskStatus

if TYPE_CHECKING:
    import uuid
    from collections.abc import AsyncIterator, Mapping, Sequence

DEMO_PASSWORD = "taskboard-demo-password"


async def sign_in(client: AsyncClient, username: str) -> uuid.UUID:
    """Sign in as the demo user `username`, signing them up on the first run."""
    email = f"{username}@example.com"
    try:
        response = await client.auth.sign_in_with_password(
            SignInWithPassword.email(email, DEMO_PASSWORD)
        )
    except AuthApiError:
        response = await client.auth.sign_up(
            SignUpWithPassword.email(
                email,
                DEMO_PASSWORD,
                data={"username": username, "display_name": username.title()},
            )
        )
    if response.user is None:
        raise RuntimeError(f"Could not sign in as {username}")
    return response.user.id


async def first_update(changes: AsyncIterator[TaskChange], task_id: int) -> TasksRow:
    """The task `task_id` after its next update. Realtime can also deliver
    changes committed just before the subscription, so the others are
    skipped."""
    async for change in changes:
        if (
            change.event is RealtimePostgresChangesListenEvent.Update
            and change.task is not None
            and change.task_id == task_id
        ):
            return change.task
    raise RuntimeError("The subscription ended")


def print_board(columns: Mapping[TaskStatus, Sequence[object]]) -> None:
    for status, cards in columns.items():
        print(f"  {status.value}: {len(cards)}")


async def demo(settings: Settings, *, keep: bool) -> None:
    async with (
        await create_async_client(
            settings.supabase_url, settings.publishable_key
        ) as alice,
        await create_async_client(
            settings.supabase_url, settings.publishable_key
        ) as bob,
    ):
        alice_board = Board(alice, await sign_in(alice, "alice"))
        bob_board = Board(bob, await sign_in(bob, "bob"))

        suffix = secrets.token_hex(3)
        project = await alice_board.create_project(
            "Website relaunch",
            f"website-{suffix}",
            description="Everything for the new marketing site.",
            color=ProjectsColor.PURPLE,
            settings={
                "wip_limit": 3,
                "default_labels": ["web"],
                "notifications": {"email": True, "digest": "weekly"},
            },
        )
        print(f"Alice created {project.slug} (#{project.id})")
        await alice_board.invite(project.id, "bob", MemberRole.EDITOR)
        for member in await alice_board.members(project.id):
            print(f"  member {member.person.username} as {member.role.value}")

        today = datetime.datetime.now(datetime.UTC).date()
        design = await alice_board.add_task(
            project.id,
            NewTask(
                "Design the landing page",
                description="Hero, pricing table and the signup form.",
                priority=1,
                labels=("design", "web"),
                due_on=today + datetime.timedelta(days=3),
                estimate_hours=decimal.Decimal("6.5"),
                assignee_id=bob_board.user_id,
            ),
        )
        await alice_board.add_task(
            project.id,
            NewTask(
                "Migrate the blog",
                priority=3,
                due_on=today - datetime.timedelta(days=2),
                estimate_hours=decimal.Decimal(12),
            ),
        )
        await alice_board.add_tasks(
            project.id,
            ["Set up analytics", "Write the launch post", "Fix the signup form"],
        )

        async with task_changes(alice, project.id) as changes:
            moved = await bob_board.move(design.id, TaskStatus.IN_PROGRESS)
            await bob_board.comment(design.id, "Started on the hero section.")
            attachment = await bob_board.attach(
                design.id,
                "hero.svg",
                b"<svg xmlns='http://www.w3.org/2000/svg'/>",
                "image/svg+xml",
            )
            print(
                f"Bob moved #{moved.id} to {moved.status.value} "
                f"and attached {attachment.file_name}"
            )
            seen = await asyncio.wait_for(first_update(changes, design.id), timeout=10)
            print(f"Alice saw it live: #{seen.id} is {seen.status.value}")

        detail = await alice_board.task(design.id)
        if detail is not None:
            print(f"#{detail.id} {detail.title}, by {detail.creator.username}")
            for comment in detail.comments:
                print(f"  {comment.author.username}: {comment.body}")
            for file in detail.attachments:
                content = await alice_board.download(file.id)
                print(f"  file {file.file_name}, {len(content)} bytes")

        print("Board:")
        print_board(await alice_board.board(project.id))
        overdue = await alice_board.overdue(project.id)
        print(f"Overdue: {[task.title for task in overdue]}")
        found = await bob_board.search("signup", project_id=project.id)
        print(f"Search 'signup': {[task.title for task in found]}")
        print(
            f"Bob's open tasks: {[task.title for task in await bob_board.my_tasks()]}"
        )
        for row in await alice_board.status_counts(project.id):
            print(f"  {row.status}: {row.task_count} tasks, {row.estimate_hours} hours")

        digest = await alice_board.digest(project.id)
        print(f"Digest: {digest.subject}")

        if keep:
            print(f"Kept {project.slug}. Open Studio to look at it.")
        else:
            await alice_board.delete_project(project.id)
            print(f"Deleted {project.slug}")


def run_report(settings: Settings) -> None:
    if settings.secret_key is None:
        raise SystemExit("Set SUPABASE_SECRET_KEY to run the report")
    with create_client(settings.supabase_url, settings.secret_key) as client:
        print(report(client).render())


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="taskboard", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo_parser = commands.add_parser(
        "demo", help="walk through the board as two users"
    )
    demo_parser.add_argument(
        "--keep", action="store_true", help="keep the demo project"
    )
    commands.add_parser("report", help="print the progress of every project")
    serve_parser = commands.add_parser("serve", help="run the HTTP API")
    serve_parser.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args(argv)

    settings = Settings.from_env()
    match arguments.command:
        case "demo":
            asyncio.run(demo(settings, keep=arguments.keep))
        case "report":
            run_report(settings)
        case "serve":
            import uvicorn

            from .api import create_app

            uvicorn.run(create_app(settings), port=arguments.port)
        case _:
            parser.print_help(sys.stderr)


if __name__ == "__main__":
    main()
