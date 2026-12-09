import asyncio

import httpx
import pytest
from httpx import AsyncClient as AsyncHttpxClient
from httpx import Client as SyncHttpxClient
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession

import supabase.aiohttp
import supabase.httpx
from supabase import AsyncClient, AuthClientOptions, Client, SupabaseClientError

URL = "https://example.supabase.co"
KEY = "sb_publishable_abc123"
LEGACY_KEY = "header.legacy.key"
TOKEN = "header.payload.signature"


def recording_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[])

    return httpx.MockTransport(handler)


def test_sync_access_token_is_sent_to_every_service() -> None:
    requests: list[httpx.Request] = []
    tokens = iter(["first", "second", "third"])
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            access_token=lambda: next(tokens),
        )
        client.table("todos").select("*").execute()
        client.storage.list_buckets()
        client.functions.invoke("hello")

    assert [request.headers.get("authorization") for request in requests] == [
        "Bearer first",
        "Bearer second",
        "Bearer third",
    ]
    for request in requests:
        assert request.headers.get("apikey") == KEY


async def test_async_access_token_is_sent_to_every_service() -> None:
    requests: list[httpx.Request] = []
    tokens = iter(["first", "second", "third"])

    async def access_token() -> str | None:
        return next(tokens)

    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        await client.table("todos").select("*").execute()
        await client.storage.list_buckets()
        await client.functions.invoke("hello")

    assert [request.headers.get("authorization") for request in requests] == [
        "Bearer first",
        "Bearer second",
        "Bearer third",
    ]
    for request in requests:
        assert request.headers.get("apikey") == KEY


def test_sync_access_token_returning_none_falls_back_to_the_key() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL, LEGACY_KEY, HttpxSession(client=http_client), access_token=lambda: None
        )
        client.table("todos").select("*").execute()
        client.functions.invoke("hello")

    assert [request.headers.get("authorization") for request in requests] == [
        f"Bearer {LEGACY_KEY}",
        f"Bearer {LEGACY_KEY}",
    ]


async def test_async_access_token_returning_none_falls_back_to_the_key() -> None:
    requests: list[httpx.Request] = []

    async def access_token() -> str | None:
        return None

    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        await client.table("todos").select("*").execute()
        await client.functions.invoke("hello")
        realtime_token = await client._realtime_access_token()

    assert requests[0].headers.get("authorization") == f"Bearer {KEY}"
    assert "authorization" not in requests[1].headers
    assert realtime_token == KEY


def test_sync_access_token_keeps_an_authorization_header_of_the_request() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=lambda: TOKEN
        )
        client.functions.invoke("hello", headers={"Authorization": "Bearer other"})

    assert requests[0].headers.get("authorization") == "Bearer other"


async def test_async_access_token_is_awaited_for_each_concurrent_request() -> None:
    requests: list[httpx.Request] = []
    calls = 0

    async def access_token() -> str | None:
        nonlocal calls
        calls += 1
        token = f"token{calls}"
        await asyncio.sleep(0)
        return token

    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        await asyncio.gather(
            client.table("todos").select("*").execute(),
            client.table("todos").select("*").execute(),
        )

    assert calls == 2
    assert {request.headers.get("authorization") for request in requests} == {
        "Bearer token1",
        "Bearer token2",
    }


async def test_async_access_token_is_the_realtime_token() -> None:
    async def access_token() -> str | None:
        return TOKEN

    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        token_callback = client.realtime.get_access_token
        assert token_callback is not None
        assert await token_callback() == TOKEN


def test_sync_access_token_client_has_no_auth() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=lambda: TOKEN
        )
        with pytest.raises(SupabaseClientError, match="access_token"):
            client.auth  # noqa: B018


async def test_async_access_token_client_has_no_auth() -> None:
    async def access_token() -> str | None:
        return TOKEN

    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        with pytest.raises(SupabaseClientError, match="access_token"):
            client.auth  # noqa: B018


def test_sync_access_token_rejects_auth_options() -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(ValueError, match="access_token and auth"),
    ):
        Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            auth=AuthClientOptions(),
            access_token=lambda: TOKEN,
        )


def test_sync_access_token_rejects_an_authorization_header() -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(ValueError, match="Authorization header"),
    ):
        Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            headers={"authorization": f"Bearer {TOKEN}"},
            access_token=lambda: TOKEN,
        )


def test_sync_factory_forwards_access_token() -> None:
    with (
        supabase.httpx.create_client(URL, KEY, access_token=lambda: TOKEN) as client,
        pytest.raises(SupabaseClientError, match="access_token"),
    ):
        client.auth  # noqa: B018


async def test_async_factories_forward_access_token() -> None:
    async def access_token() -> str | None:
        return TOKEN

    async with await supabase.httpx.create_async_client(
        URL, KEY, access_token=access_token
    ) as client:
        assert await client._realtime_access_token() == TOKEN
    async with await supabase.aiohttp.create_async_client(
        URL, KEY, access_token=access_token
    ) as client:
        assert await client._realtime_access_token() == TOKEN


async def test_async_create_with_access_token_skips_the_stored_session() -> None:
    async def access_token() -> str | None:
        return TOKEN

    async with AsyncHttpxClient() as http_client:
        client = await AsyncClient.create(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=access_token
        )
        assert client._auth is None


def test_sync_create_with_access_token_skips_the_stored_session() -> None:
    with SyncHttpxClient() as http_client:
        client = Client.create(
            URL, KEY, HttpxSession(client=http_client), access_token=lambda: TOKEN
        )
        assert client._auth is None


async def async_token() -> str | None:
    return TOKEN


async def test_async_access_token_is_sent_with_a_streamed_request() -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=async_token
        )
        async with client.functions.invoke_stream("hello"):
            pass

    assert requests[0].headers.get("authorization") == f"Bearer {TOKEN}"


def test_sync_access_token_is_sent_with_a_streamed_request() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=lambda: TOKEN
        )
        with client.functions.invoke_stream("hello"):
            pass

    assert requests[0].headers.get("authorization") == f"Bearer {TOKEN}"


async def test_async_access_token_keeps_an_authorization_header_of_the_request() -> (
    None
):
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=async_token
        )
        await client.functions.invoke(
            "hello", headers={"Authorization": "Bearer other"}
        )

    assert requests[0].headers.get("authorization") == "Bearer other"


def test_sync_access_token_returning_an_empty_string_falls_back_to_the_key() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=lambda: ""
        )
        client.table("todos").select("*").execute()

    assert requests[0].headers.get("authorization") == f"Bearer {KEY}"


async def test_async_access_token_rejects_auth_options() -> None:
    async with AsyncHttpxClient() as http_client:
        with pytest.raises(ValueError, match="access_token and auth"):
            AsyncClient(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                auth=AuthClientOptions(),
                access_token=async_token,
            )


async def test_async_access_token_rejects_an_authorization_header() -> None:
    async with AsyncHttpxClient() as http_client:
        with pytest.raises(ValueError, match="Authorization header"):
            AsyncClient(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                headers={"Authorization": f"Bearer {TOKEN}"},
                access_token=async_token,
            )


async def test_factories_reject_access_token_before_creating_an_http_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail() -> None:
        raise AssertionError("an HTTP client was created")

    monkeypatch.setattr(supabase.httpx, "SyncHttpxClient", fail)
    monkeypatch.setattr(supabase.httpx, "AsyncHttpxClient", fail)
    monkeypatch.setattr(supabase.aiohttp, "_default_session", fail)
    with pytest.raises(ValueError, match="access_token and auth"):
        supabase.httpx.create_client(
            URL, KEY, auth=AuthClientOptions(), access_token=lambda: TOKEN
        )
    with pytest.raises(ValueError, match="Authorization header"):
        await supabase.httpx.create_async_client(
            URL,
            KEY,
            headers={"Authorization": f"Bearer {TOKEN}"},
            access_token=async_token,
        )
    with pytest.raises(ValueError, match="access_token and auth"):
        await supabase.aiohttp.create_async_client(
            URL, KEY, auth=AuthClientOptions(), access_token=async_token
        )
