from httpx import AsyncClient, Client, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

from postgrest import AsyncPostgrestClient, SyncPostgrestClient


def _ok(request: Request) -> Response:
    return Response(200, json=[])


def test_close_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    client = SyncPostgrestClient("https://example.com", HttpxSession(http))
    client.close()
    assert http.is_closed


def test_leaving_the_context_manager_closes_the_session() -> None:
    http = Client(transport=MockTransport(_ok))
    with SyncPostgrestClient("https://example.com", HttpxSession(http)) as client:
        client.from_("countries").select("*").execute()
    assert http.is_closed


async def test_aclose_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    client = AsyncPostgrestClient("https://example.com", AsyncHttpxSession(http))
    await client.aclose()
    assert http.is_closed


async def test_leaving_the_async_context_manager_closes_the_session() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    async with AsyncPostgrestClient(
        "https://example.com", AsyncHttpxSession(http)
    ) as client:
        await client.from_("countries").select("*").execute()
    assert http.is_closed


def test_set_auth_returns_none() -> None:
    client = SyncPostgrestClient(
        "https://example.com", HttpxSession(Client(transport=MockTransport(_ok)))
    )
    assert client.set_auth("token") is None
    assert client.default_headers["Authorization"] == "Bearer token"
    assert client.set_auth_with_password("user", "pass") is None
    assert client.default_headers["Authorization"] == "Basic dXNlcjpwYXNz"


def test_closing_a_schema_client_leaves_the_session_open() -> None:
    http = Client(transport=MockTransport(_ok))
    client = SyncPostgrestClient("https://example.com", HttpxSession(http))
    client.schema("other").close()
    assert not http.is_closed
    client.close()
    assert http.is_closed


async def test_aclosing_a_schema_client_leaves_the_session_open() -> None:
    http = AsyncClient(transport=MockTransport(_ok))
    client = AsyncPostgrestClient("https://example.com", AsyncHttpxSession(http))
    await client.schema("other").aclose()
    assert not http.is_closed
    await client.aclose()
    assert http.is_closed
