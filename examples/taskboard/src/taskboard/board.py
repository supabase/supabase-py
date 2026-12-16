"""The task board of one user, on the typed API of supabase-py.

Every query goes through the tables and functions generated into
`supabase_schema`, so a renamed column or a changed type is a type error here
after `make types`. Row level security decides what the user may see and do.
The board checks a permission itself only before `delete_project` removes the
files of a project, which the storage policies let editors do too.
"""

from __future__ import annotations

import datetime
import decimal
import uuid
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from supabase import PostgrestAPIError, PostgrestErrorCode

from .models import Digest, Member, TaskCard, TaskDetail
from .supabase_schema import (
    Functions,
    MemberRole,
    Profiles,
    ProfilesRow,
    ProjectMembers,
    ProjectMembersRow,
    ProjectOverview,
    ProjectOverviewRow,
    Projects,
    ProjectsColor,
    ProjectsInsert,
    ProjectsRow,
    ProjectsSettings,
    StatusCountsRow,
    TaskAttachments,
    TaskAttachmentsRow,
    TaskComments,
    TaskCommentsRow,
    Tasks,
    TasksInsert,
    TasksRow,
    TaskStatus,
    TasksUpdate,
)

if TYPE_CHECKING:
    from supabase import AsyncClient

    from .supabase_schema import ProjectsSettingsDict

ATTACHMENTS_BUCKET = "task-attachments"


class SlugTakenError(ValueError):
    """Raised when another project already has the slug."""


@dataclass(frozen=True)
class NewTask:
    """The fields a user fills in to create a task."""

    title: str
    description: str | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: int = 2
    labels: tuple[str, ...] = ()
    due_on: datetime.date | None = None
    estimate_hours: decimal.Decimal | None = None
    assignee_id: uuid.UUID | None = None


class Board:
    """What one signed in user can do with their projects and tasks."""

    def __init__(self, client: AsyncClient, user_id: uuid.UUID) -> None:
        """Act through `client`, whose requests carry the JWT of `user_id`.

        Args:
            client: A client signed in as the user, or one returned by
                `with_token()` with the user's access token.
            user_id: The id of the user, the `sub` claim of the JWT.
        """
        self._client = client
        self.user_id = user_id

    async def profile(self, username: str | None = None) -> ProfilesRow:
        """The profile of the user, or of the user named `username`."""
        query = self._client.select(Profiles)
        query = (
            query.where(Profiles.id == self.user_id)
            if username is None
            else query.where(Profiles.username == username)
        )
        return await query.single().execute()

    async def create_project(
        self,
        name: str,
        slug: str,
        *,
        description: str | None = None,
        color: ProjectsColor = ProjectsColor.BLUE,
        settings: ProjectsSettingsDict | ProjectsSettings | None = None,
    ) -> ProjectsRow:
        """Create a project the user owns. A trigger adds them as its owner.

        Raises:
            SlugTakenError: If another project already has `slug`.
        """
        row: ProjectsInsert = {"name": name, "slug": slug, "color": color}
        if description is not None:
            row["description"] = description
        if settings is not None:
            row["settings"] = settings
        try:
            return (
                await self._client.insert(Projects)
                .values(row)
                .returning()
                .single()
                .execute()
            )
        except PostgrestAPIError as error:
            if error.code == PostgrestErrorCode.UNIQUE_VIOLATION:
                raise SlugTakenError(f"The slug {slug} is taken") from error
            raise

    async def project_settings(self, project_id: int) -> ProjectsSettings:
        return await (
            self._client.select(Projects.settings)
            .where(Projects.id == project_id)
            .scalars()
            .single()
            .execute()
        )

    async def projects(
        self, *, include_archived: bool = False
    ) -> list[ProjectOverviewRow]:
        """The projects of the user with their progress, the most active first."""
        query = self._client.select(ProjectOverview)
        if not include_archived:
            query = query.where(ProjectOverview.archived_at.is_null())
        return await query.order(
            ProjectOverview.last_activity_at.desc().nulls_last()
        ).execute()

    async def archive_project(self, project_id: int) -> ProjectsRow:
        return await (
            self._client.update(Projects)
            .values({"archived_at": "now"})
            .where(Projects.id == project_id)
            .returning()
            .single()
            .execute()
        )

    async def delete_project(self, project_id: int) -> None:
        """Delete the project with its files. Only its owner may.

        The storage policies let editors remove files too, so the board checks
        the owner before the files go.

        Raises:
            PermissionError: If the user does not own the project.
        """
        owner_id = await (
            self._client.select(Projects.owner_id)
            .where(Projects.id == project_id)
            .scalars()
            .maybe_single()
            .execute()
        )
        if owner_id != self.user_id:
            raise PermissionError(f"Only its owner may delete project {project_id}")
        paths = await (
            self._client.select(TaskAttachments.object_path)
            .where(TaskAttachments.object_path.like(f"{project_id}/%"))
            .scalars()
            .execute()
        )
        if paths:
            await self._client.storage.from_(ATTACHMENTS_BUCKET).remove(paths)
        await self._client.delete(Projects).where(Projects.id == project_id).execute()

    async def invite(
        self, project_id: int, username: str, role: MemberRole = MemberRole.EDITOR
    ) -> ProjectMembersRow:
        """Add the user named `username` to the project. Only owners may."""
        member = await self._client.rpc(
            Functions.invite_member(project_id=project_id, username=username, role=role)
        ).execute()
        if member is None:
            raise LookupError(f"No user is named {username}")
        return member

    async def members(self, project_id: int) -> list[Member]:
        return await (
            self._client.select(Member)
            .where(ProjectMembers.project_id == project_id)
            .order(ProjectMembers.joined_at)
            .execute()
        )

    async def add_task(self, project_id: int, task: NewTask) -> TasksRow:
        row: TasksInsert = {
            "project_id": project_id,
            "title": task.title,
            "status": task.status,
            "priority": task.priority,
            "labels": list(task.labels),
        }
        if task.description is not None:
            row["description"] = task.description
        if task.due_on is not None:
            row["due_on"] = task.due_on
        if task.estimate_hours is not None:
            row["estimate_hours"] = task.estimate_hours
        if task.assignee_id is not None:
            row["assignee_id"] = task.assignee_id
        return (
            await self._client.insert(Tasks).values(row).returning().single().execute()
        )

    async def add_tasks(self, project_id: int, titles: list[str]) -> list[int]:
        """Create one task per title in one request, returning their ids."""
        rows: list[TasksInsert] = [
            {"project_id": project_id, "title": title} for title in titles
        ]
        return await (
            self._client.insert(Tasks)
            .values(*rows)
            .returning(Tasks.id)
            .scalars()
            .execute()
        )

    async def board(self, project_id: int) -> dict[TaskStatus, list[TaskCard]]:
        """The cards of a project per column, the most urgent first."""
        cards = await (
            self._client.select(TaskCard)
            .where(Tasks.project_id == project_id)
            .order(Tasks.priority)
            .order(Tasks.due_on.asc().nulls_last())
            .execute()
        )
        columns: dict[TaskStatus, list[TaskCard]] = defaultdict(list)
        for card in cards:
            columns[card.status].append(card)
        return {status: columns[status] for status in TaskStatus}

    async def labelled(self, project_id: int, label: str) -> list[TasksRow]:
        """The tasks of a project that carry `label`, the most urgent first."""
        return await (
            self._client.select(Tasks)
            .where(Tasks.project_id == project_id)
            .where(Tasks.labels.contains([label]))
            .order(Tasks.priority)
            .execute()
        )

    async def task(self, task_id: int) -> TaskDetail | None:
        return await (
            self._client.select(TaskDetail)
            .where(Tasks.id == task_id)
            .embedded(
                Tasks.task_comments,
                lambda comments: comments.order(TaskComments.created_at),
            )
            .maybe_single()
            .execute()
        )

    async def update_task(self, task_id: int, changes: TasksUpdate) -> TasksRow:
        return await (
            self._client.update(Tasks)
            .values(changes)
            .where(Tasks.id == task_id)
            .returning()
            .single()
            .execute()
        )

    async def move(self, task_id: int, status: TaskStatus) -> TasksRow:
        """Move a task to another column. Moving it to done stamps
        `completed_at`, which a trigger keeps."""
        return await self.update_task(task_id, {"status": status})

    async def block(self, task_id: int, reason: str) -> TasksRow:
        return await self.update_task(
            task_id, {"status": TaskStatus.BLOCKED, "blocked_reason": reason}
        )

    async def unblock(self, task_id: int) -> TasksRow:
        return await self.update_task(
            task_id, {"status": TaskStatus.IN_PROGRESS, "blocked_reason": None}
        )

    async def assign(self, task_id: int, assignee_id: uuid.UUID | None) -> TasksRow:
        return await self.update_task(task_id, {"assignee_id": assignee_id})

    async def delete_task(self, task_id: int) -> None:
        """Delete the task, then the files of its attachments.

        The files go last, so a failed delete leaves no attachment without its
        file. The storage policies find the project in the path of a file, so
        the user may still remove it once the task is gone.
        """
        paths = await (
            self._client.select(TaskAttachments.object_path)
            .where(TaskAttachments.task_id == task_id)
            .scalars()
            .execute()
        )
        await self._client.delete(Tasks).where(Tasks.id == task_id).execute()
        if paths:
            await self._client.storage.from_(ATTACHMENTS_BUCKET).remove(paths)

    async def comment(self, task_id: int, body: str) -> TaskCommentsRow:
        return await (
            self._client.insert(TaskComments)
            .values({"task_id": task_id, "body": body})
            .returning()
            .single()
            .execute()
        )

    async def search(
        self, query: str, *, project_id: int | None = None, open_only: bool = False
    ) -> list[TasksRow]:
        """Full text search, ranked by the database, narrowed by a filter on
        the rows the function returns."""
        call = self._client.rpc(
            Functions.search_tasks(query=query, project_id=project_id, read_only=True)
        )
        if open_only:
            call = call.where(Tasks.status != TaskStatus.DONE)
        return await call.limit(20).execute()

    async def my_tasks(self, *, include_done: bool = False) -> list[TasksRow]:
        return await self._client.rpc(
            Functions.my_tasks(include_done=include_done, read_only=True)
        ).execute()

    async def overdue(self, project_id: int) -> list[TasksRow]:
        today = datetime.datetime.now(datetime.UTC).date()
        return await (
            self._client.select(Tasks)
            .where(
                (Tasks.project_id == project_id)
                & (Tasks.due_on < today)
                & (Tasks.status != TaskStatus.DONE)
            )
            .order(Tasks.due_on)
            .execute()
        )

    async def open_task_count(self, project_id: int) -> int:
        return await (
            self._client.select(Tasks.id)
            .where((Tasks.project_id == project_id) & (Tasks.status != TaskStatus.DONE))
            .count()
            .head()
            .execute()
        )

    async def status_counts(self, project_id: int) -> list[StatusCountsRow]:
        return await self._client.rpc(
            Functions.status_counts(project_id=project_id, read_only=True)
        ).execute()

    async def digest(self, project_id: int) -> Digest:
        """The digest of a project, written by the `digest` Edge Function,
        which the client calls with the user's access token."""
        slug = await (
            self._client.select(Projects.slug)
            .where(Projects.id == project_id)
            .scalars()
            .single()
            .execute()
        )
        tasks = await (
            self._client.select(Tasks.title, Tasks.status, Tasks.due_on)
            .where(Tasks.project_id == project_id)
            .order(Tasks.due_on.asc().nulls_last())
            .execute()
        )
        response = await self._client.functions.invoke(
            "digest",
            body={
                "project": slug,
                "tasks": [
                    {
                        "title": title,
                        "status": status,
                        "due_on": None if due_on is None else due_on.isoformat(),
                    }
                    for title, status, due_on in tasks
                ],
            },
        )
        return Digest.model_validate_json(response.content)

    async def attach(
        self, task_id: int, file_name: str, content: bytes, content_type: str
    ) -> TaskAttachmentsRow:
        """Upload a file to the task's folder of the attachments bucket and
        record it on the task. Storage policies check the project in the path."""
        project_id = await (
            self._client.select(Tasks.project_id)
            .where(Tasks.id == task_id)
            .scalars()
            .single()
            .execute()
        )
        name = PurePosixPath(file_name).name
        path = f"{project_id}/{task_id}/{uuid.uuid4().hex[:8]}-{name}"
        await self._client.storage.from_(ATTACHMENTS_BUCKET).upload(
            path, content, content_type=content_type
        )
        return await (
            self._client.insert(TaskAttachments)
            .values(
                {
                    "task_id": task_id,
                    "object_path": path,
                    "file_name": name,
                    "content_type": content_type,
                    "size_bytes": len(content),
                }
            )
            .returning()
            .single()
            .execute()
        )

    async def download(self, attachment_id: uuid.UUID) -> bytes:
        path = await self._attachment_path(attachment_id)
        return await self._client.storage.from_(ATTACHMENTS_BUCKET).download(path)

    async def share_link(
        self, attachment_id: uuid.UUID, *, expires_in: int = 600
    ) -> str:
        path = await self._attachment_path(attachment_id)
        return await self._client.storage.from_(ATTACHMENTS_BUCKET).create_signed_url(
            path, expires_in
        )

    async def _attachment_path(self, attachment_id: uuid.UUID) -> str:
        return await (
            self._client.select(TaskAttachments.object_path)
            .where(TaskAttachments.id == attachment_id)
            .scalars()
            .single()
            .execute()
        )
