from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import TYPE_CHECKING

import pytest
from supabase import AuthClientOptions, Client, create_client

from readlist.reading_list import ReadingList
from readlist.session_file import FileSessionStorage

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path


@dataclass(frozen=True)
class Project:
    url: str
    publishable_key: str


@pytest.fixture(scope="session")
def project() -> Project:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY")
    if not url or not key:
        pytest.skip("Run `make start-infra env` in examples/ and pass the .env file")
    return Project(url, key)


@dataclass(frozen=True)
class User:
    email: str
    password: str
    client: Client
    readlist: ReadingList


def sign_up(project: Project, session_file: Path) -> User:
    email = f"reader_{secrets.token_hex(4)}@example.com"
    password = secrets.token_urlsafe(16)
    client = create_client(
        project.url,
        project.publishable_key,
        auth=AuthClientOptions(session_storage=FileSessionStorage(session_file)),
    )
    response = client.auth.sign_up(email=email, password=password)
    assert response.session is not None
    return User(email, password, client, ReadingList(client))


@pytest.fixture
def alice(project: Project, tmp_path: Path) -> Iterator[User]:
    user = sign_up(project, tmp_path / "alice.json")
    with user.client:
        yield user


@pytest.fixture
def bob(project: Project, tmp_path: Path) -> Iterator[User]:
    user = sign_up(project, tmp_path / "bob.json")
    with user.client:
        yield user
