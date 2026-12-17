"""Read models the board shapes its queries into.

Each `Projection` names the columns, computed fields and relations of one
generated table, so `select()` reads exactly those and the type checker knows
the shape of the result.
"""

from __future__ import annotations

import datetime
import decimal
import uuid

from pydantic import BaseModel, Field
from supabase import Projection

from .supabase_schema import MemberRole, ProjectMembers, Tasks, TaskStatus


class Person(BaseModel):
    """A user as other members see them."""

    id: uuid.UUID
    username: str
    display_name: str | None


class DigestTask(Projection[Tasks]):
    """A task as the `digest` Edge Function reads it."""

    title: str
    status: TaskStatus
    due_on: datetime.date | None


class DigestRequest(BaseModel):
    """What the `digest` Edge Function writes the digest of."""

    project: str
    tasks: list[DigestTask]


class Digest(BaseModel):
    """The digest the `digest` Edge Function writes."""

    subject: str
    body: str


class Member(Projection[ProjectMembers]):
    role: MemberRole
    joined_at: datetime.datetime
    person: Person = Field(validation_alias="profiles")


class Comment(BaseModel):
    id: int
    body: str
    created_at: datetime.datetime
    author: Person = Field(validation_alias="profiles")


class Attachment(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size_bytes: int
    object_path: str


class TaskCard(Projection[Tasks]):
    """A task as a card on the board."""

    id: int
    title: str
    status: TaskStatus
    priority: int
    labels: list[str]
    due_on: datetime.date | None
    is_overdue: bool | None
    assignee: Person | None = Field(validation_alias="profiles_by_assignee_id")


class TaskDetail(Projection[Tasks]):
    """A task with its discussion and files."""

    id: int
    project_id: int
    title: str
    description: str | None
    status: TaskStatus
    priority: int
    labels: list[str]
    due_on: datetime.date | None
    estimate_hours: decimal.Decimal | None
    completed_at: datetime.datetime | None
    created_at: datetime.datetime
    is_overdue: bool | None
    assignee: Person | None = Field(validation_alias="profiles_by_assignee_id")
    creator: Person = Field(validation_alias="profiles_by_created_by")
    comments: list[Comment] = Field(validation_alias="task_comments")
    attachments: list[Attachment] = Field(validation_alias="task_attachments")
