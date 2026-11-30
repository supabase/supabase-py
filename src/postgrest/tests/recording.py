"""Clients whose typed queries run through an executor that records the
requests instead of sending them."""

from dataclasses import dataclass, field
from typing import override

from httpx import AsyncClient, Client
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import (
    AsyncPostgrestClient,
    AsyncTableExecutor,
    SyncPostgrestClient,
    TableExecutor,
    TableRequest,
    TableResult,
)

REST_URL = "https://example.com/rest/v1"


@dataclass
class Recording:
    """A sync executor that answers every request with `result` and keeps
    what it was given."""

    result: TableResult = field(default_factory=TableResult)
    requests: list[TableRequest] = field(default_factory=list)

    def execute(self, request: TableRequest) -> TableResult:
        self.requests.append(request)
        return self.result

    @property
    def only_request(self) -> TableRequest:
        (request,) = self.requests
        return request


@dataclass
class AsyncRecording:
    result: TableResult = field(default_factory=TableResult)
    requests: list[TableRequest] = field(default_factory=list)

    async def execute(self, request: TableRequest) -> TableResult:
        self.requests.append(request)
        return self.result


class RecordingClient(SyncPostgrestClient):
    """A sync client whose typed queries run through `recording`."""

    def __init__(self, result: TableResult | None = None) -> None:
        super().__init__(REST_URL, http_session=HttpxSession(client=Client()))
        self.recording = Recording(result or TableResult())

    @override
    def _table_executor(self) -> TableExecutor:
        return self.recording


class AsyncRecordingClient(AsyncPostgrestClient):
    """An async client whose typed queries run through `recording`."""

    def __init__(self, result: TableResult | None = None) -> None:
        super().__init__(REST_URL, http_session=AsyncHttpxSession(client=AsyncClient()))
        self.recording = AsyncRecording(result or TableResult())

    @override
    def _table_executor(self) -> AsyncTableExecutor:
        return self.recording
