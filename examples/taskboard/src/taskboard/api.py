"""An HTTP API for the board, for a web or mobile front end.

The front end signs the user in with Supabase Auth and sends the access token
as `Authorization: Bearer <token>`. The API verifies it and queries as that
user, so row level security applies to every request, and the database
validates every write.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING, Annotated, cast

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from supabase import (
    AuthError,
    PostgrestAPIError,
    PostgrestErrorCode,
    create_async_client,
)

from .board import Board, NewProject, NewTask, SlugTakenError, TaskChanges
from .models import TaskCard, TaskDetail  # noqa: TC001
from .settings import Settings
from .supabase_schema import (
    MemberRole,
    ProfilesRow,
    ProjectMembersRow,
    ProjectOverviewRow,
    ProjectsRow,
    TaskCommentsRow,
    TasksRow,
    TaskStatus,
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


class Invite(BaseModel):
    username: str
    role: MemberRole | None = None


class NewComment(BaseModel):
    body: str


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
    async def create_project(board: CurrentBoard, project: NewProject) -> ProjectsRow:
        return await board.create_project(project)

    @app.post("/projects/{project_id}/members", status_code=status.HTTP_201_CREATED)
    async def invite(
        board: CurrentBoard, project_id: int, invite: Invite
    ) -> ProjectMembersRow:
        return await board.invite(project_id, invite.username, invite.role)

    @app.get("/projects/{project_id}/board")
    async def get_board(
        board: CurrentBoard, project_id: int
    ) -> dict[TaskStatus, list[TaskCard]]:
        return await board.board(project_id)

    @app.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
    async def add_task(board: CurrentBoard, project_id: int, task: NewTask) -> TasksRow:
        return await board.add_task(project_id, task)

    @app.get("/tasks/{task_id}")
    async def get_task(board: CurrentBoard, task_id: int) -> TaskDetail:
        task = await board.task(task_id)
        if task is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND)
        return task

    @app.patch("/tasks/{task_id}")
    async def update_task(
        board: CurrentBoard, task_id: int, changes: TaskChanges
    ) -> TasksRow:
        return await board.update_task(task_id, changes)

    @app.post("/tasks/{task_id}/comments", status_code=status.HTTP_201_CREATED)
    async def comment(
        board: CurrentBoard, task_id: int, comment: NewComment
    ) -> TaskCommentsRow:
        return await board.comment(task_id, comment.body)

    @app.get("/search")
    async def search(
        board: CurrentBoard, q: str, open_only: bool = False
    ) -> list[TasksRow]:
        return await board.search(q, open_only=open_only)

    return app
