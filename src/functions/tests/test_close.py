from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from supabase_functions import AsyncFunctionsClient, SyncFunctionsClient


def _ok(request: Request) -> Response:
    return Response(200)


def test_close_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    client = SyncFunctionsClient("https://example.com", {}, HttpxSession(http))
    client.close()
    assert http.is_closed


def test_leaving_the_context_manager_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    with SyncFunctionsClient("https://example.com", {}, HttpxSession(http)) as client:
        client.invoke("hello")
    assert http.is_closed


async def test_aclose_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    client = AsyncFunctionsClient("https://example.com", {}, AsyncHttpxSession(http))
    await client.aclose()
    assert http.is_closed


async def test_leaving_the_async_context_manager_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    async with AsyncFunctionsClient(
        "https://example.com", {}, AsyncHttpxSession(http)
    ) as client:
        await client.invoke("hello")
    assert http.is_closed
