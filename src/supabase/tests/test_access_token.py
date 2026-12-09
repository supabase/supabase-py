import asyncio

import httpx
import pytest
from aiohttp import ClientSession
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


def authorizations(requests: list[httpx.Request]) -> list[str | None]:
    return [request.headers.get("authorization") for request in requests]


class SyncTokens:
    def __init__(self, *tokens: str | None) -> None:
        self.tokens = list(tokens)
        self.calls = 0

    def __call__(self) -> str | None:
        self.calls += 1
        return self.tokens[min(self.calls, len(self.tokens)) - 1]


class AsyncTokens:
    def __init__(self, *tokens: str | None) -> None:
        self.tokens = list(tokens)
        self.calls = 0

    async def __call__(self) -> str | None:
        self.calls += 1
        return self.tokens[min(self.calls, len(self.tokens)) - 1]


def test_sync_access_token_is_called_before_every_request() -> None:
    requests: list[httpx.Request] = []
    tokens = SyncTokens("first", "second", "third", "fourth")
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client), access_token=tokens)
        client.table("todos").select("*").execute()
        client.storage.list_buckets()
        client.functions.invoke("hello")
        with client.functions.invoke_stream("hello"):
            pass

    assert authorizations(requests) == [
        "Bearer first",
        "Bearer second",
        "Bearer third",
        "Bearer fourth",
    ]
    assert all(request.headers.get("apikey") == KEY for request in requests)


async def test_async_access_token_is_awaited_before_every_request() -> None:
    requests: list[httpx.Request] = []
    tokens = AsyncTokens("first", "second", "third", "fourth")
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=tokens
        )
        await client.table("todos").select("*").execute()
        await client.storage.list_buckets()
        await client.functions.invoke("hello")
        async with client.functions.invoke_stream("hello"):
            pass

    assert authorizations(requests) == [
        "Bearer first",
        "Bearer second",
        "Bearer third",
        "Bearer fourth",
    ]
    assert all(request.headers.get("apikey") == KEY for request in requests)


def test_sync_access_token_falls_back_to_the_api_key() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=SyncTokens(None)
        )
        client.table("todos").select("*").execute()
        client.storage.list_buckets()
        client.functions.invoke("hello")

    assert authorizations(requests) == [f"Bearer {KEY}", f"Bearer {KEY}", None]


async def test_async_access_token_falls_back_to_the_api_key() -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL,
            LEGACY_KEY,
            AsyncHttpxSession(client=http_client),
            access_token=AsyncTokens(None),
        )
        await client.table("todos").select("*").execute()
        await client.storage.list_buckets()
        await client.functions.invoke("hello")

    assert authorizations(requests) == [f"Bearer {LEGACY_KEY}"] * 3


def test_sync_access_token_falls_back_to_the_authorization_header() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            headers={"Authorization": "Bearer static"},
            access_token=SyncTokens(None),
        )
        client.table("todos").select("*").execute()

    assert authorizations(requests) == ["Bearer static"]


def test_sync_access_token_keeps_the_authorization_of_a_request() -> None:
    requests: list[httpx.Request] = []
    tokens = SyncTokens(TOKEN)
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client), access_token=tokens)
        client.functions.invoke("hello", headers={"Authorization": "Bearer custom"})

    assert authorizations(requests) == ["Bearer custom"]
    assert tokens.calls == 0


async def test_async_access_token_is_awaited_by_concurrent_requests() -> None:
    requests: list[httpx.Request] = []
    tokens = AsyncTokens(TOKEN)
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=tokens
        )
        await asyncio.gather(
            *(client.table("todos").select("*").execute() for _ in range(5))
        )

    assert authorizations(requests) == [f"Bearer {TOKEN}"] * 5
    assert tokens.calls == 5


def test_sync_access_token_client_has_no_auth() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), access_token=SyncTokens(TOKEN)
        )
        with pytest.raises(SupabaseClientError, match="access_token"):
            _ = client.auth
        client.close()


async def test_async_access_token_client_has_no_auth() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            access_token=AsyncTokens(TOKEN),
        )
        with pytest.raises(SupabaseClientError, match="access_token"):
            _ = client.auth
        await client.aclose()


def test_sync_access_token_rejects_auth_options() -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(TypeError, match="access_token and auth"),
    ):
        Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            auth=AuthClientOptions(),
            access_token=SyncTokens(TOKEN),
        )
    with pytest.raises(TypeError, match="access_token and auth"):
        supabase.httpx.create_client(
            URL, KEY, auth=AuthClientOptions(), access_token=SyncTokens(TOKEN)
        )


async def test_async_access_token_rejects_auth_options() -> None:
    with pytest.raises(TypeError, match="access_token and auth"):
        await supabase.httpx.create_async_client(
            URL, KEY, auth=AuthClientOptions(), access_token=AsyncTokens(TOKEN)
        )
    with pytest.raises(TypeError, match="access_token and auth"):
        await supabase.aiohttp.create_async_client(
            URL, KEY, auth=AuthClientOptions(), access_token=AsyncTokens(TOKEN)
        )


async def test_async_access_token_is_sent_to_realtime() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            access_token=AsyncTokens(TOKEN, None),
        )
        token_callback = client.realtime.get_access_token
        assert token_callback is not None
        assert await token_callback() == TOKEN
        assert await token_callback() == KEY
        await client.aclose()


def test_sync_create_client_forwards_access_token() -> None:
    requests: list[httpx.Request] = []
    http_client = SyncHttpxClient(transport=recording_transport(requests))
    with supabase.httpx.create_client(
        URL, KEY, http_session=http_client, access_token=SyncTokens(TOKEN)
    ) as client:
        client.table("todos").select("*").execute()

    assert authorizations(requests) == [f"Bearer {TOKEN}"]
    http_client.close()


async def test_async_create_client_forwards_access_token() -> None:
    requests: list[httpx.Request] = []
    http_client = AsyncHttpxClient(transport=recording_transport(requests))
    async with await supabase.httpx.create_async_client(
        URL, KEY, http_session=http_client, access_token=AsyncTokens(TOKEN)
    ) as client:
        await client.table("todos").select("*").execute()

    assert authorizations(requests) == [f"Bearer {TOKEN}"]
    await http_client.aclose()


async def test_aiohttp_create_client_forwards_access_token() -> None:
    async with ClientSession() as http_client:
        client = await supabase.aiohttp.create_async_client(
            URL, KEY, http_session=http_client, access_token=AsyncTokens(TOKEN)
        )
        with pytest.raises(SupabaseClientError, match="access_token"):
            _ = client.auth
        token_callback = client.realtime.get_access_token
        assert token_callback is not None
        assert await token_callback() == TOKEN
        await client.aclose()


def test_sync_with_token_replaces_access_token() -> None:
    requests: list[httpx.Request] = []
    tokens = SyncTokens("rotating")
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client), access_token=tokens)
        client.with_token(TOKEN).table("todos").select("*").execute()

    assert authorizations(requests) == [f"Bearer {TOKEN}"]
    assert tokens.calls == 0


async def test_async_with_token_replaces_access_token() -> None:
    requests: list[httpx.Request] = []
    tokens = AsyncTokens("rotating")
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), access_token=tokens
        )
        scoped = client.with_token(TOKEN)
        await scoped.table("todos").select("*").execute()
        token_callback = scoped.realtime.get_access_token
        assert token_callback is not None
        assert await token_callback() == TOKEN

    assert authorizations(requests) == [f"Bearer {TOKEN}"]
    assert tokens.calls == 0


def test_sync_client_without_access_token_is_unchanged() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        client.table("todos").select("*").execute()
        assert client.auth is not None

    assert authorizations(requests) == [f"Bearer {KEY}"]
