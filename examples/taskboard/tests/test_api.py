from __future__ import annotations

import secrets
from typing import TYPE_CHECKING

import httpx
import pytest

from taskboard.api import create_app
from taskboard.board import NewProject
from taskboard.supabase_schema import MemberRole

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from taskboard.settings import Settings

    from .conftest import User


@pytest.fixture
async def api(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://taskboard"
        ) as client,
    ):
        yield client


async def access_token(user: User) -> str:
    response = await user.client.auth.sign_in_with_password(
        email=user.email, password=user.password
    )
    assert response.session is not None
    return response.session.access_token


async def test_a_user_works_through_the_api(
    api: httpx.AsyncClient, alice: User, bob: User
) -> None:
    headers = {"Authorization": f"Bearer {await access_token(alice)}"}
    slug = f"api-{secrets.token_hex(4)}"

    me = await api.get("/me", headers=headers)
    assert me.status_code == 200, me.text
    assert me.json()["username"] == alice.username

    created = await api.post(
        "/projects",
        headers=headers,
        json={"name": "API", "slug": slug, "settings": {"wip_limit": 2}},
    )
    assert created.status_code == 201, created.text
    project_id: int = created.json()["id"]
    try:
        invited = await api.post(
            f"/projects/{project_id}/members",
            headers=headers,
            json={"username": bob.username, "role": "viewer"},
        )
        assert invited.status_code == 201, invited.text
        assert invited.json()["role"] == "viewer"

        task = await api.post(
            f"/projects/{project_id}/tasks",
            headers=headers,
            json={"title": "Write the API docs", "labels": ["docs"], "priority": 1},
        )
        assert task.status_code == 201, task.text
        task_id: int = task.json()["id"]

        patched = await api.patch(
            f"/tasks/{task_id}",
            headers=headers,
            json={"status": "done", "description": None},
        )
        assert patched.status_code == 200, patched.text
        assert patched.json()["completed_at"] is not None

        invalid: list[dict[str, str | None]] = [
            {"title": None},
            {"created_by": str(bob.board.user_id)},
        ]
        for changes in invalid:
            rejected = await api.patch(
                f"/tasks/{task_id}", headers=headers, json=changes
            )
            assert rejected.status_code == 422, rejected.text

        comment = await api.post(
            f"/tasks/{task_id}/comments", headers=headers, json={"body": "Done!"}
        )
        assert comment.status_code == 201, comment.text

        detail = (await api.get(f"/tasks/{task_id}", headers=headers)).json()
        assert detail["creator"]["username"] == alice.username
        assert [c["body"] for c in detail["comments"]] == ["Done!"]

        board = (await api.get(f"/projects/{project_id}/board", headers=headers)).json()
        assert [card["id"] for card in board["done"]] == [task_id]

        projects = (await api.get("/projects", headers=headers)).json()
        overview = next(p for p in projects if p["id"] == project_id)
        assert (overview["task_count"], overview["done_count"]) == (1, 1)

        duplicate = await api.post(
            "/projects", headers=headers, json={"name": "API", "slug": slug}
        )
        assert duplicate.status_code == 409
    finally:
        project = await alice.board.projects(include_archived=True)
        if any(p.id == project_id for p in project):
            await alice.board.delete_project(project_id)


async def test_requests_need_a_valid_token(api: httpx.AsyncClient) -> None:
    assert (await api.get("/projects")).status_code == 401
    response = await api.get("/projects", headers={"Authorization": "Bearer not-a-jwt"})
    assert response.status_code == 401


async def test_a_viewer_cannot_change_tasks(
    api: httpx.AsyncClient, alice: User, carol: User
) -> None:
    project = await alice.board.create_project(
        NewProject(name="Viewer", slug=f"v-{secrets.token_hex(4)}")
    )
    try:
        await alice.board.invite(project.id, carol.username, MemberRole.VIEWER)
        headers = {"Authorization": f"Bearer {await access_token(carol)}"}

        response = await api.post(
            f"/projects/{project.id}/tasks", headers=headers, json={"title": "No"}
        )

        assert response.status_code == 403
        assert response.json()["code"] == "42501"
    finally:
        await alice.board.delete_project(project.id)
