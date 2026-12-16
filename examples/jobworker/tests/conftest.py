from __future__ import annotations

import os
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
from supabase import AsyncClient, TracePropagationOptions, create_async_client

from jobworker.supabase_schema import JobqueueJobs, JobqueueJobStatus
from jobworker.worker import Worker

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


@dataclass(frozen=True)
class Project:
    url: str
    secret_key: str


@pytest.fixture(scope="session")
def project() -> Project:
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        pytest.skip("Run `make start-infra env` in examples/ and pass the .env file")
    return Project(url, key)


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
    worker: Worker
    sent: Recorder


async def traced_client(project: Project, *, propagate: bool) -> Traced:
    recorder = Recorder()
    http = httpx.AsyncClient(event_hooks={"request": [recorder]})
    client = await create_async_client(
        project.url,
        project.secret_key,
        http_session=http,
        trace_propagation=TracePropagationOptions() if propagate else None,
    )
    return Traced(client, Worker(client), recorder)


@pytest.fixture
async def traced(
    project: Project, spans: InMemorySpanExporter
) -> AsyncIterator[Traced]:
    """A worker whose client forwards the active trace, on an empty queue."""
    result = await traced_client(project, propagate=True)
    async with result.client:
        await (
            result.client.delete(JobqueueJobs)
            .where(JobqueueJobs.status == JobqueueJobStatus.QUEUED)
            .execute()
        )
        result.sent.requests.clear()
        spans.clear()
        yield result


@pytest.fixture
async def untraced(project: Project) -> AsyncIterator[Traced]:
    """A worker whose client does not forward the active trace."""
    result = await traced_client(project, propagate=False)
    async with result.client:
        yield result
