from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

import httpx
import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)
from supabase import (
    AsyncClient,
    Client,
    TracePropagationOptions,
    create_async_client,
    create_client,
)

from taskboard.__main__ import connect
from taskboard.board import Board, NewProject
from taskboard.scanner import Scanner
from taskboard.settings import Settings
from taskboard.supabase_schema import WorkerScans, WorkerScanStatus

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from pathlib import Path

    from taskboard.supabase_schema import ProjectsRow


@pytest.fixture(scope="session")
def settings() -> Settings:
    if not os.environ.get("SUPABASE_URL"):
        pytest.skip("Run `make start-infra env` in examples/ and pass the .env file")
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
    client = await create_async_client(settings.supabase_url, settings.publishable_key)
    response = await client.auth.sign_up(
        email=email, password=password, data={"username": username}
    )
    assert response.user is not None
    return User(username, email, password, client, Board(client, response.user.id))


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
        NewProject(name="Test project", slug=f"test-{secrets.token_hex(4)}")
    )
    yield created
    await alice.board.delete_project(created.id)


@pytest.fixture(scope="session")
def admin(settings: Settings) -> Iterator[Client]:
    if settings.secret_key is None:
        pytest.skip("Set SUPABASE_SECRET_KEY to test the admin jobs")
    with create_client(settings.supabase_url, settings.secret_key) as client:
        yield client


@pytest.fixture
def session_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A `TASKBOARD_HOME` of its own, so no test touches the real session."""
    monkeypatch.setenv("TASKBOARD_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture
def alice_sync(settings: Settings, alice: User, session_home: Path) -> Iterator[Client]:
    """A sync client signed in as Alice, its session kept in a file."""
    with connect(settings) as client:
        client.auth.sign_in_with_password(email=alice.email, password=alice.password)
        yield client


@pytest.fixture(scope="session")
def spans() -> InMemorySpanExporter:
    """The spans of every test. A tracer provider can be set only once."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@dataclass(frozen=True)
class SentRequest:
    method: str
    path: str
    headers: dict[str, str]

    @property
    def traceparent(self) -> str | None:
        return self.headers.get("traceparent")

    @property
    def sampled(self) -> bool | None:
        """The sampled bit of the trace flags. Other bits, like the random
        trace id flag of W3C Trace Context level 2, may be set too."""
        if self.traceparent is None:
            return None
        return bool(int(self.traceparent.split("-")[3], 16) & 0x01)

    @property
    def trace_id(self) -> str | None:
        return None if self.traceparent is None else self.traceparent.split("-")[1]

    @property
    def parent_id(self) -> str | None:
        return None if self.traceparent is None else self.traceparent.split("-")[2]


@dataclass
class Recorder:
    """The requests an HTTP client sent, with the headers on the wire."""

    requests: list[SentRequest] = field(default_factory=list)

    async def __call__(self, request: httpx.Request) -> None:
        self.requests.append(
            SentRequest(request.method, request.url.path, dict(request.headers))
        )


@dataclass(frozen=True)
class Traced:
    client: AsyncClient
    scanner: Scanner
    sent: Recorder


async def traced_client(settings: Settings, *, propagate: bool) -> Traced:
    if settings.secret_key is None:
        pytest.skip("Set SUPABASE_SECRET_KEY to test the scanner")
    recorder = Recorder()
    client = await create_async_client(
        settings.supabase_url,
        settings.secret_key,
        http_session=httpx.AsyncClient(event_hooks={"request": [recorder]}),
        trace_propagation=TracePropagationOptions() if propagate else None,
    )
    return Traced(client, Scanner(client), recorder)


@pytest.fixture
async def traced(
    settings: Settings, spans: InMemorySpanExporter
) -> AsyncIterator[Traced]:
    """A scanner whose client forwards the active trace, on an empty queue."""
    result = await traced_client(settings, propagate=True)
    async with result.client:
        await (
            result.client.delete(WorkerScans)
            .where(WorkerScans.status == WorkerScanStatus.QUEUED)
            .execute()
        )
        result.sent.requests.clear()
        spans.clear()
        yield result


@pytest.fixture
async def untraced(settings: Settings) -> AsyncIterator[Traced]:
    """A scanner whose client does not forward the active trace."""
    result = await traced_client(settings, propagate=False)
    async with result.client:
        yield result
