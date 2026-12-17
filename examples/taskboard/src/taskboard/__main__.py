"""Command line of the taskboard example.

taskboard demo     walk through the board as two users
taskboard report   print the progress of every project (secret key)
taskboard archive  archive the projects nobody updated for 90 days (secret key)
taskboard scan     scan the new attachments, printing the spans (secret key)
taskboard serve    run the HTTP API on http://127.0.0.1:8000
taskboard login    sign in, kept in a file for the commands below
taskboard tasks    list your open tasks
taskboard log      log time on a task
taskboard time     show the time you logged
taskboard logout   sign out
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import decimal
import getpass
import os
import secrets
import sys
from typing import TYPE_CHECKING, override

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    SimpleSpanProcessor,
    SpanExporter,
    SpanExportResult,
)
from realtime import RealtimePostgresChangesListenEvent
from supabase import (
    AsyncClient,
    AuthAPIError,
    AuthClientOptions,
    AuthError,
    Client,
    PostgrestAPIError,
    TracePropagationOptions,
    create_async_client,
    create_client,
)

from .admin import archive_stale_projects, report
from .board import Board, NewProject, NewTask
from .live import LiveBoard, TaskChange, Viewer, live_board
from .scanner import Scanner
from .session_file import FileSessionStorage, default_session_path
from .settings import Settings
from .supabase_schema import ProjectsColor, TasksRow, TaskStatus
from .timesheet import Timesheet

if TYPE_CHECKING:
    import uuid
    from collections.abc import AsyncIterator, Mapping, Sequence

    from opentelemetry.sdk.trace import ReadableSpan

DEMO_PASSWORD = "taskboard-demo-password"


async def sign_in(client: AsyncClient, username: str) -> uuid.UUID:
    """Sign in as the demo user `username`, signing them up on the first run."""
    email = f"{username}@example.com"
    try:
        response = await client.auth.sign_in_with_password(
            email=email, password=DEMO_PASSWORD
        )
    except AuthAPIError:
        response = await client.auth.sign_up(
            email=email,
            password=DEMO_PASSWORD,
            data={"username": username, "display_name": username.title()},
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
            change.event is RealtimePostgresChangesListenEvent.UPDATE
            and change.task is not None
            and change.task_id == task_id
        ):
            return change.task
    raise RuntimeError("The subscription ended")


async def viewers_with(live: LiveBoard, user_id: uuid.UUID) -> list[Viewer]:
    """The viewers of the board, once the user `user_id` is among them."""
    async for viewers in live.viewer_updates():
        if any(viewer.user_id == user_id for viewer in viewers):
            return viewers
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

        project = await alice_board.create_project(
            NewProject(
                name="Website relaunch",
                slug=f"website-{secrets.token_hex(3)}",
                description="Everything for the new marketing site.",
                color=ProjectsColor.PURPLE,
                settings={
                    "wip_limit": 3,
                    "default_labels": ["web"],
                    "notifications": {"email": True, "digest": "weekly"},
                },
            )
        )
        print(f"Alice created {project.slug} (#{project.id})")
        await alice_board.invite(project.id, "bob")
        for member in await alice_board.members(project.id):
            print(f"  member {member.person.username} as {member.role.value}")

        today = datetime.datetime.now(datetime.UTC).date()
        design = await alice_board.add_task(
            project.id,
            NewTask(
                title="Design the landing page",
                description="Hero, pricing table and the signup form.",
                priority=1,
                labels=["design", "web"],
                due_on=today + datetime.timedelta(days=3),
                estimate_hours=decimal.Decimal("6.5"),
                assignee_id=bob_board.user_id,
            ),
        )
        await alice_board.add_task(
            project.id,
            NewTask(
                title="Migrate the blog",
                priority=3,
                due_on=today - datetime.timedelta(days=2),
                estimate_hours=decimal.Decimal(12),
            ),
        )
        await alice_board.add_tasks(
            project.id,
            ["Set up analytics", "Write the launch post", "Fix the signup form"],
        )

        async with (
            live_board(
                alice, project.id, Viewer(user_id=alice_board.user_id, username="alice")
            ) as alice_live,
            live_board(
                bob, project.id, Viewer(user_id=bob_board.user_id, username="bob")
            ),
        ):
            viewers = await asyncio.wait_for(
                viewers_with(alice_live, bob_board.user_id), timeout=10
            )
            names = sorted(viewer.username for viewer in viewers)
            print(f"Viewing the board: {', '.join(names)}")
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
            seen = await asyncio.wait_for(
                first_update(alice_live.changes, design.id), timeout=10
            )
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
        bob_tasks = await bob_board.my_tasks()
        print(f"Bob's open tasks: {[task.title for task in bob_tasks]}")
        for row in await alice_board.status_counts(project.id):
            print(f"  {row.status}: {row.task_count} tasks, {row.estimate_hours} hours")

        digest = await alice_board.digest(project.id)
        print(f"Digest: {digest.subject}")

        if keep:
            print(f"Kept {project.slug}. Open Studio to look at it.")
        else:
            await alice_board.delete_project(project.id)
            print(f"Deleted {project.slug}")


def secret_key(settings: Settings, purpose: str) -> str:
    if settings.secret_key is None:
        raise SystemExit(f"Set SUPABASE_SECRET_KEY to {purpose}")
    return settings.secret_key


def run_report(settings: Settings) -> None:
    key = secret_key(settings, "run the report")
    with create_client(settings.supabase_url, key) as client:
        print(report(client).render())


def run_archive(settings: Settings, *, days: int) -> None:
    key = secret_key(settings, "archive projects")
    with create_client(settings.supabase_url, key) as client:
        slugs = archive_stale_projects(client, days=days)
    print(f"Archived {', '.join(slugs)}" if slugs else "Nothing to archive")


class OneLineExporter(SpanExporter):
    """Prints each finished span on one line, with its trace id. A real
    deployment exports to a collector instead."""

    @override
    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        for span in spans:
            context = span.get_span_context()
            trace_id = trace.format_trace_id(context.trace_id) if context else "?"
            attributes = " ".join(
                f"{key}={value}" for key, value in (span.attributes or {}).items()
            )
            print(f"span {span.name:<20} trace {trace_id} {attributes}")
        return SpanExportResult.SUCCESS


async def scan(settings: Settings) -> None:
    key = secret_key(settings, "scan the attachments")
    provider = TracerProvider(resource=Resource.create({"service.name": "taskboard"}))
    provider.add_span_processor(SimpleSpanProcessor(OneLineExporter()))
    trace.set_tracer_provider(provider)
    try:
        async with await create_async_client(
            settings.supabase_url,
            key,
            trace_propagation=TracePropagationOptions(),
        ) as client:
            for row in await Scanner(client).drain():
                print(
                    f"Scan {row.id}: {row.status.value}, claim trace "
                    f"{row.claim_trace_id}, finish trace {row.finish_trace_id}"
                )
                if row.error:
                    print(f"  error: {row.error}")
    finally:
        provider.shutdown()


def connect(settings: Settings) -> Client:
    """A sync client with the session that `taskboard login` saved."""
    storage = FileSessionStorage(default_session_path(settings.supabase_url))
    return create_client(
        settings.supabase_url,
        settings.publishable_key,
        auth=AuthClientOptions(session_storage=storage),
    )


def run_user_command(settings: Settings, arguments: argparse.Namespace) -> None:
    """Run a command as the user signed in with `taskboard login`."""
    with connect(settings) as client:
        if arguments.command == "login":
            password = os.environ.get("TASKBOARD_PASSWORD") or getpass.getpass()
            client.auth.sign_in_with_password(email=arguments.email, password=password)
            print(f"Signed in as {arguments.email}")
            return
        if client.auth.get_session() is None:
            raise SystemExit("Not signed in. Run `taskboard login EMAIL` first.")
        timesheet = Timesheet(client)
        match arguments.command:
            case "logout":
                client.auth.sign_out(scope="local")
                print("Signed out")
            case "tasks":
                for task in timesheet.open_tasks():
                    due = f", due {task.due_on}" if task.due_on else ""
                    print(f"#{task.id} {task.title} ({task.status.value}{due})")
            case "log":
                entry = timesheet.log(
                    arguments.task_id, arguments.minutes, note=arguments.note
                )
                print(f"Logged {entry.minutes} minutes on #{entry.task_id}")
            case "time":
                today = datetime.datetime.now(datetime.UTC).date()
                since = today - datetime.timedelta(days=arguments.days)
                totals = timesheet.minutes_per_task(since=since)
                for task_id, minutes in totals.most_common():
                    print(f"#{task_id}: {minutes / 60:.1f} hours")
                print(f"Total: {totals.total() / 60:.1f} hours")
            case command:
                raise SystemExit(f"Unknown command {command}")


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
    archive_parser = commands.add_parser(
        "archive", help="archive the projects nobody updated for a while"
    )
    archive_parser.add_argument("--days", type=int, default=90)
    commands.add_parser("scan", help="scan the new attachments")
    serve_parser = commands.add_parser("serve", help="run the HTTP API")
    serve_parser.add_argument("--port", type=int, default=8000)
    login_parser = commands.add_parser("login", help="sign in")
    login_parser.add_argument("email")
    commands.add_parser("logout", help="sign out and forget the session")
    commands.add_parser("tasks", help="list your open tasks")
    log_parser = commands.add_parser("log", help="log time on a task")
    log_parser.add_argument("task_id", type=int)
    log_parser.add_argument("minutes", type=int)
    log_parser.add_argument("--note")
    time_parser = commands.add_parser("time", help="show the time you logged")
    time_parser.add_argument("--days", type=int, default=7)
    arguments = parser.parse_args(argv)

    settings = Settings.from_env()
    match arguments.command:
        case "demo":
            asyncio.run(demo(settings, keep=arguments.keep))
        case "report":
            run_report(settings)
        case "archive":
            run_archive(settings, days=arguments.days)
        case "scan":
            asyncio.run(scan(settings))
        case "serve":
            import uvicorn

            from .api import create_app

            uvicorn.run(create_app(settings), port=arguments.port)
        case "login" | "logout" | "tasks" | "log" | "time":
            try:
                run_user_command(settings, arguments)
            except (AuthError, PostgrestAPIError) as error:
                print(f"taskboard: {error}", file=sys.stderr)
                raise SystemExit(1) from error


if __name__ == "__main__":
    main()
