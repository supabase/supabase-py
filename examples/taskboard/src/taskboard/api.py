"""An HTTP API for the board, for a web or mobile front end.

The front end signs the user in with Supabase Auth and sends the access token
as `Authorization: Bearer <token>`. The API verifies it and queries as that
user, so row level security applies to every request.
"""

from __future__ import annotations

import datetime
import decimal
import uuid
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Annotated, cast

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from supabase import (
    AuthError,
    PostgrestAPIError,
    PostgrestErrorCode,
    create_async_client,
)

from .board import Board, NewTask, SlugTakenError
from .models import TaskCard, TaskDetail  # noqa: TC001
from .settings import Settings
from .supabase_schema import (
    MemberRole,
    ProfilesRow,
    ProjectMembersRow,
    ProjectOverviewRow,
    ProjectsColor,
    ProjectsRow,
    ProjectsSettings,
    TaskCommentsRow,
    TasksRow,
    TaskStatus,
    TasksUpdate,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator

    from supabase import AsyncClient

_STATUS_OF_CODE: dict[str, int] = {
    PostgrestErrorCode.NOT_EXACTLY_ONE_ROW: status.HTTP_404_NOT_FOUND,
    PostgrestErrorCode.INSUFFICIENT_PRIVILEGE: status.HTTP_403_FORBIDDEN,
    PostgrestErrorCode.UNIQUE_VIOLATION: status.HTTP_409_CONFLICT,
    PostgrestErrorCode.FOREIGN_KEY_VIOLATION: status.HTTP_422_UNPROCESSABLE_CONTENT,
    PostgrestErrorCode.CHECK_VIOLATION: status.HTTP_422_UNPROCESSABLE_CONTENT,
    PostgrestErrorCode.NO_DATA_FOUND: status.HTTP_404_NOT_FOUND,
}


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r"^[a-z0-9-]{3,40}$")
    description: str | None = None
    color: ProjectsColor = ProjectsColor.BLUE
    settings: ProjectsSettings | None = None


class InviteIn(BaseModel):
    username: str
    role: MemberRole = MemberRole.EDITOR


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = None
    status: TaskStatus = TaskStatus.TODO
    priority: int = Field(default=2, ge=0, le=4)
    labels: list[str] = Field(default_factory=list[str])
    due_on: datetime.date | None = None
    estimate_hours: decimal.Decimal | None = Field(default=None, ge=decimal.Decimal(0))
    assignee_id: uuid.UUID | None = None


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    status: TaskStatus | None = None
    priority: int | None = Field(default=None, ge=0, le=4)
    labels: list[str] | None = None
    due_on: datetime.date | None = None
    estimate_hours: decimal.Decimal | None = Field(default=None, ge=decimal.Decimal(0))
    assignee_id: uuid.UUID | None = None

    def changes(self) -> TasksUpdate:
        """The fields the request set, `null` included, as an update."""
        changes: TasksUpdate = {}
        fields = self.model_fields_set
        if "title" in fields and self.title is not None:
            changes["title"] = self.title
        if "description" in fields:
            changes["description"] = self.description
        if "status" in fields and self.status is not None:
            changes["status"] = self.status
        if "priority" in fields and self.priority is not None:
            changes["priority"] = self.priority
        if "labels" in fields and self.labels is not None:
            changes["labels"] = self.labels
        if "due_on" in fields:
            changes["due_on"] = self.due_on
        if "estimate_hours" in fields:
            changes["estimate_hours"] = self.estimate_hours
        if "assignee_id" in fields:
            changes["assignee_id"] = self.assignee_id
        return changes


class CommentIn(BaseModel):
    body: str = Field(min_length=1, max_length=5000)


_bearer = HTTPBearer()


async def current_board(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(_bearer)],
) -> Board:
    """The board of the user whose access token the request carries."""
    supabase = cast("AsyncClient", request.app.state.supabase)
    token = credentials.credentials
    try:
        response = await supabase.auth.get_claims(token)
    except AuthError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, error.message) from error
    if response is None or response.claims.sub is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED)
    return Board(supabase.with_token(token), uuid.UUID(response.claims.sub))


CurrentBoard = Annotated[Board, Depends(current_board)]


def create_app(settings: Settings | None = None) -> FastAPI:
    """The API, with one Supabase client shared by every request."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        config = settings or Settings.from_env()
        async with await create_async_client(
            config.supabase_url, config.publishable_key
        ) as client:
            app.state.supabase = client
            yield

    app = FastAPI(title="Taskboard", lifespan=lifespan)

    @app.exception_handler(PostgrestAPIError)
    async def database_error(_: Request, error: PostgrestAPIError) -> JSONResponse:
        code = _STATUS_OF_CODE.get(error.code or "", status.HTTP_400_BAD_REQUEST)
        return JSONResponse(
            {"message": error.message, "code": error.code, "hint": error.hint},
            status_code=code,
        )

    @app.exception_handler(SlugTakenError)
    async def slug_taken(_: Request, error: SlugTakenError) -> JSONResponse:
        return JSONResponse(
            {"message": str(error)}, status_code=status.HTTP_409_CONFLICT
        )

    @app.get("/me")
    async def me(board: CurrentBoard) -> ProfilesRow:
        return await board.profile()

    @app.get("/projects")
    async def list_projects(board: CurrentBoard) -> list[ProjectOverviewRow]:
        return await board.projects()

    @app.post("/projects", status_code=status.HTTP_201_CREATED)
    async def create_project(board: CurrentBoard, project: ProjectIn) -> ProjectsRow:
        return await board.create_project(
            project.name,
            project.slug,
            description=project.description,
            color=project.color,
            settings=project.settings,
        )

    @app.post("/projects/{project_id}/members", status_code=status.HTTP_201_CREATED)
    async def invite(
        board: CurrentBoard, project_id: int, invite: InviteIn
    ) -> ProjectMembersRow:
        return await board.invite(project_id, invite.username, invite.role)

    @app.get("/projects/{project_id}/board")
    async def get_board(
        board: CurrentBoard, project_id: int
    ) -> dict[TaskStatus, list[TaskCard]]:
        return await board.board(project_id)

    @app.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
    async def add_task(board: CurrentBoard, project_id: int, task: TaskIn) -> TasksRow:
        return await board.add_task(
            project_id,
            NewTask(
                title=task.title,
                description=task.description,
                status=task.status,
                priority=task.priority,
                labels=tuple(task.labels),
                due_on=task.due_on,
                estimate_hours=task.estimate_hours,
                assignee_id=task.assignee_id,
            ),
        )

    @app.get("/tasks/{task_id}")
    async def get_task(board: CurrentBoard, task_id: int) -> TaskDetail:
        task = await board.task(task_id)
        if task is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return task

    @app.patch("/tasks/{task_id}")
    async def update_task(
        board: CurrentBoard, task_id: int, patch: TaskPatch
    ) -> TasksRow:
        return await board.update_task(task_id, patch.changes())

    @app.post("/tasks/{task_id}/comments", status_code=status.HTTP_201_CREATED)
    async def comment(
        board: CurrentBoard, task_id: int, comment: CommentIn
    ) -> TaskCommentsRow:
        return await board.comment(task_id, comment.body)

    @app.get("/search")
    async def search(
        board: CurrentBoard, q: str, open_only: bool = False
    ) -> list[TasksRow]:
        return await board.search(q, open_only=open_only)

    return app
