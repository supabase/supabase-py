from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from storage3 import AsyncStorageClient, SyncStorageClient


def _ok(request: Request) -> Response:
    return Response(200, json=[])


def test_close_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    client = SyncStorageClient("https://example.com/", {}, HttpxSession(http))
    client.close()
    assert http.is_closed


def test_leaving_the_context_manager_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    with SyncStorageClient("https://example.com/", {}, HttpxSession(http)):
        pass
    assert http.is_closed


async def test_aclose_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    client = AsyncStorageClient("https://example.com/", {}, AsyncHttpxSession(http))
    await client.aclose()
    assert http.is_closed


async def test_leaving_the_async_context_manager_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    async with AsyncStorageClient("https://example.com/", {}, AsyncHttpxSession(http)):
        pass
    assert http.is_closed
