from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from supabase_auth import (
    AsyncSupabaseAuthAdmin,
    AsyncSupabaseAuthClient,
    SyncSupabaseAuthAdmin,
    SyncSupabaseAuthClient,
)


def _ok(request: Request) -> Response:
    return Response(200, json={})


def test_close_stops_the_refresh_and_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    client = SyncSupabaseAuthClient(
        url="https://example.com", http_session=HttpxSession(http)
    )
    client.close()
    assert http.is_closed
    assert not client._session_manager.auto_refresh_token


def test_leaving_the_context_manager_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    with SyncSupabaseAuthClient(
        url="https://example.com", http_session=HttpxSession(http)
    ):
        pass
    assert http.is_closed


async def test_aclose_stops_the_refresh_and_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    client = AsyncSupabaseAuthClient(
        url="https://example.com", http_session=AsyncHttpxSession(http)
    )
    await client.aclose()
    assert http.is_closed
    assert not client._session_manager.auto_refresh_token


async def test_leaving_the_async_context_manager_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    async with AsyncSupabaseAuthClient(
        url="https://example.com", http_session=AsyncHttpxSession(http)
    ):
        pass
    assert http.is_closed


def test_admin_close_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    SyncSupabaseAuthAdmin("https://example.com", HttpxSession(http)).close()
    assert http.is_closed


async def test_admin_aclose_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    await AsyncSupabaseAuthAdmin(
        "https://example.com", AsyncHttpxSession(http)
    ).aclose()
    assert http.is_closed
