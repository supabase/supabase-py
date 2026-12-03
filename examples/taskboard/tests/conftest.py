from __future__ import annotations

import os
import secrets
import uuid
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from supabase import AsyncClient, Client, create_async_client, create_client
from supabase_auth import SignUpWithPassword

from taskboard.board import Board
from taskboard.settings import Settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

    from taskboard.supabase_schema import ProjectsRow


@pytest.fixture(scope="session")
def settings() -> Settings:
    if not os.environ.get("SUPABASE_URL"):
        pytest.skip("Run `make start env` in examples/ and pass the .env file")
    return Settings.from_env()


@dataclass(frozen=True)
class User:
    username: str
    email: str
    password: str
    client: AsyncClient
    board: Board


async def sign_up(settings: Settings, name: str) -> User:
    username = f"{name}_{secrets.token_hex(4)}"
    email = f"{username}@example.com"
    password = secrets.token_urlsafe(16)
    client = create_async_client(settings.supabase_url, settings.publishable_key)
    response = await client.auth.sign_up(
        SignUpWithPassword.email(email, password, data={"username": username})
    )
    assert response.user is not None
    return User(
        username, email, password, client, Board(client, uuid.UUID(response.user.id))
    )


@pytest.fixture(scope="session")
async def alice(settings: Settings) -> AsyncIterator[User]:
    user = await sign_up(settings, "alice")
    async with user.client:
        yield user


@pytest.fixture(scope="session")
async def bob(settings: Settings) -> AsyncIterator[User]:
    user = await sign_up(settings, "bob")
    async with user.client:
        yield user


@pytest.fixture(scope="session")
async def carol(settings: Settings) -> AsyncIterator[User]:
    user = await sign_up(settings, "carol")
    async with user.client:
        yield user


@pytest.fixture
async def project(alice: User) -> AsyncIterator[ProjectsRow]:
    """A project Alice owns, deleted with its files after the test."""
    created = await alice.board.create_project(
        "Test project", f"test-{secrets.token_hex(4)}"
    )
    yield created
    await alice.board.delete_project(created.id)


@pytest.fixture(scope="session")
def admin(settings: Settings) -> Iterator[Client]:
    if settings.secret_key is None:
        pytest.skip("Set SUPABASE_SECRET_KEY to test the admin jobs")
    with create_client(settings.supabase_url, settings.secret_key) as client:
        yield client
