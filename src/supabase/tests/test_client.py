import base64
import json
import re
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from typing import override
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from aiohttp import ClientSession
from httpx import AsyncClient as AsyncHttpxClient
from httpx import Client as SyncHttpxClient
from realtime import RealtimeClient
from supabase_auth import (
    AsyncMemoryStorage,
    AsyncSupabaseAuthClient,
    AuthRetryableError,
    AuthUnknownError,
    SyncMemoryStorage,
    SyncSupabaseAuthClient,
)
from supabase_auth.constants import STORAGE_KEY
from supabase_auth.types import AuthChangeEvent, AuthStateChange
from supabase_utils.http.adapters.httpx import AsyncHttpxSession, HttpxSession
from supabase_utils.http.retry import DatabaseRetry, RetryPolicy, StorageRetry

import supabase.aiohttp
import supabase.httpx
from supabase import (
    AsyncClient,
    AuthClientOptions,
    Client,
    FunctionsClientOptions,
    PostgrestClientOptions,
    RealtimeClientOptions,
    StorageClientOptions,
)
from supabase import RetryPolicy as ExportedRetryPolicy

from .authorization import async_sent_authorization, sent_authorization

URL = "https://example.supabase.co"
KEY = "publishable-key"

type AsyncFactory = Callable[..., Awaitable[AsyncClient]]
NEW_KEYS = ["sb_publishable_abc123", "sb_secret_abc123", "sb_futuretype_abc123"]
LEGACY_KEY = "header.payload.signature"
SESSION_KEYS = ["sb_publishable_abc123", "sb_futuretype_abc123"]


def legacy_jwt(role: str, alg: str = "HS256") -> str:
    def encode(value: dict[str, str]) -> str:
        raw = json.dumps(value).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    return f"{encode({'alg': alg, 'typ': 'JWT'})}.{encode({'role': role})}.sig"


SERVICE_ROLE_JWT = legacy_jwt("service_role", alg="HS512")
SECRET_KEYS = ["sb_secret_abc123", SERVICE_ROLE_JWT]
PUBLIC_KEYS = [KEY, "sb_publishable_abc123", legacy_jwt("anon")]

INVALID_URLS = [
    "example.supabase.co",
    "ftp://example.supabase.co",
    "https://",
    "http://[::1",
    "https://example.supabase.co:99999",
]

MISSING_OR_NON_STRING_URL_AND_KEY: list[tuple[object, object, type[Exception], str]] = [
    ("", KEY, ValueError, "supabase_url is required"),
    (None, KEY, ValueError, "supabase_url is required"),
    (139, KEY, TypeError, "supabase_url must be a string, not int"),
    (
        b"https://example.supabase.co",
        KEY,
        TypeError,
        "supabase_url must be a string, not bytes",
    ),
    ({}, KEY, TypeError, "supabase_url must be a string, not dict"),
    ([], KEY, TypeError, "supabase_url must be a string, not list"),
    (URL, "", ValueError, "supabase_key is required"),
    (URL, None, ValueError, "supabase_key is required"),
    (URL, 139, TypeError, "supabase_key must be a string, not int"),
    (URL, b"publishable-key", TypeError, "supabase_key must be a string, not bytes"),
    (URL, {}, TypeError, "supabase_key must be a string, not dict"),
    (URL, [], TypeError, "supabase_key must be a string, not list"),
    (None, 139, ValueError, "supabase_url is required"),
    (139, None, TypeError, "supabase_url must be a string, not int"),
]

INVALID_URL_AND_KEY = [
    *[(url, KEY, ValueError, "Invalid URL") for url in INVALID_URLS],
    *MISSING_OR_NON_STRING_URL_AND_KEY,
]


@pytest.mark.parametrize(("url", "key", "error", "message"), INVALID_URL_AND_KEY)
def test_sync_client_rejects_an_invalid_url_or_key(
    url: object, key: object, error: type[Exception], message: str
) -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(error, match=re.escape(message)),
    ):
        Client(
            url,  # pyrefly: ignore[bad-argument-type]
            key,  # pyrefly: ignore[bad-argument-type]
            HttpxSession(client=http_client),
        )


@pytest.mark.parametrize(("url", "key", "error", "message"), INVALID_URL_AND_KEY)
async def test_async_client_rejects_an_invalid_url_or_key(
    url: object, key: object, error: type[Exception], message: str
) -> None:
    async with AsyncHttpxClient() as http_client:
        with pytest.raises(error, match=re.escape(message)):
            AsyncClient(
                url,  # pyrefly: ignore[bad-argument-type]
                key,  # pyrefly: ignore[bad-argument-type]
                AsyncHttpxSession(client=http_client),
            )


@pytest.mark.parametrize(
    ("url", "key", "error", "message"), MISSING_OR_NON_STRING_URL_AND_KEY
)
def test_sync_factory_rejects_an_invalid_url_or_key_before_creating_a_session(
    url: object, key: object, error: type[Exception], message: str
) -> None:
    with (
        patch("supabase.aiohttp.ClientSession") as aiohttp_session,
        patch("supabase.httpx.SyncHttpxClient") as sync_httpx_client,
        patch("supabase.httpx.AsyncHttpxClient") as async_httpx_client,
        pytest.raises(error, match=re.escape(message)),
    ):
        supabase.httpx.create_client(
            url,  # pyrefly: ignore[bad-argument-type]
            key,  # pyrefly: ignore[bad-argument-type]
        )
    aiohttp_session.assert_not_called()
    sync_httpx_client.assert_not_called()
    async_httpx_client.assert_not_called()


@pytest.mark.parametrize(
    ("url", "key", "error", "message"), MISSING_OR_NON_STRING_URL_AND_KEY
)
@pytest.mark.parametrize(
    "factory",
    [supabase.httpx.create_async_client, supabase.aiohttp.create_async_client],
)
async def test_async_factories_reject_an_invalid_url_or_key_before_creating_a_session(
    url: object,
    key: object,
    error: type[Exception],
    message: str,
    factory: AsyncFactory,
) -> None:
    with (
        patch("supabase.aiohttp.ClientSession") as aiohttp_session,
        patch("supabase.httpx.SyncHttpxClient") as sync_httpx_client,
        patch("supabase.httpx.AsyncHttpxClient") as async_httpx_client,
        pytest.raises(error, match=re.escape(message)),
    ):
        await factory(url, key)
    aiohttp_session.assert_not_called()
    sync_httpx_client.assert_not_called()
    async_httpx_client.assert_not_called()


def test_sync_client_keeps_a_lowercase_authorization_header() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            headers={"authorization": "Bearer userjwt"},
        )

    assert "authorization" not in client.headers
    assert client.headers["Authorization"] == "Bearer userjwt"
    assert sent_authorization(client.postgrest) == "Bearer userjwt"


async def test_async_client_keeps_a_lowercase_authorization_header() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            headers={"authorization": "Bearer userjwt"},
        )

    assert "authorization" not in client.headers
    assert client.headers["Authorization"] == "Bearer userjwt"
    assert await async_sent_authorization(client.postgrest) == "Bearer userjwt"


async def test_async_client_passes_realtime_options_to_connections() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            realtime=RealtimeClientOptions(
                heartbeat_interval=30,
                heartbeat_timeout=10,
                request_timeout=4,
                max_queued_messages=50,
                disconnect_on_empty_channels_after=3,
            ),
        )

    assert client.realtime.heartbeat_interval == 30
    assert client.realtime.heartbeat_timeout == 10
    assert client.realtime.request_timeout == 4
    assert client.realtime.max_queued_messages == 50
    assert client.realtime.disconnect_on_empty_channels_after == 3


async def test_async_client_reuses_one_realtime_client() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(URL, KEY, AsyncHttpxSession(client=http_client))

    channel = client.realtime.channel("room")

    assert client.realtime is client.realtime
    assert client.realtime.get_channels() == [channel]


async def test_async_client_closes_realtime_on_exit() -> None:
    with patch.object(RealtimeClient, "aclose", AsyncMock()) as close:
        async with AsyncClient(
            URL, KEY, AsyncHttpxSession(client=AsyncHttpxClient())
        ) as client:
            client.realtime.channel("room")

    close.assert_awaited_once()


async def test_with_token_client_has_its_own_realtime_client() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(URL, KEY, AsyncHttpxSession(client=http_client))
        channel = client.realtime.channel("room")

        with patch.object(RealtimeClient, "aclose", AsyncMock()) as close:
            async with client.with_token("user-jwt") as scoped:
                assert scoped.realtime is not client.realtime

        close.assert_awaited_once()
        assert client.realtime.get_channels() == [channel]


async def test_async_client_does_not_create_realtime_on_exit() -> None:
    async with AsyncClient(
        URL, KEY, AsyncHttpxSession(client=AsyncHttpxClient())
    ) as client:
        pass

    assert "realtime" not in client.__dict__


async def test_async_client_closes_the_http_session_when_realtime_close_fails() -> None:
    client = await supabase.httpx.create_async_client(URL, KEY)
    assert isinstance(client.http_session, AsyncHttpxSession)
    client.realtime.channel("room")

    with (
        patch.object(
            RealtimeClient, "aclose", AsyncMock(side_effect=OSError("socket closed"))
        ),
        pytest.raises(OSError, match="socket closed"),
    ):
        await client.aclose()

    assert client.http_session.client.is_closed


def test_sync_create_does_not_replace_a_lowercase_authorization_header() -> None:
    session = MagicMock(access_token="storedjwt")
    with (
        SyncHttpxClient() as http_client,
        patch.object(
            SyncSupabaseAuthClient, "get_session", MagicMock(return_value=session)
        ),
    ):
        client = Client.create(
            URL,
            KEY,
            HttpxSession(client=http_client),
            headers={"authorization": "Bearer userjwt"},
        )

    assert sent_authorization(client.postgrest) == "Bearer userjwt"


async def test_async_create_does_not_replace_a_lowercase_authorization_header() -> None:
    session = MagicMock(access_token="storedjwt")
    async with AsyncHttpxClient() as http_client:
        with patch.object(
            AsyncSupabaseAuthClient, "get_session", AsyncMock(return_value=session)
        ):
            client = await AsyncClient.create(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                headers={"authorization": "Bearer userjwt"},
            )

    assert await async_sent_authorization(client.postgrest) == "Bearer userjwt"


def recording_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("key", NEW_KEYS)
def test_sync_functions_omit_a_new_format_key_as_bearer(key: str) -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, key, HttpxSession(client=http_client))
        client.functions.invoke("hello")

    assert requests[0].headers.get("apikey") == key
    assert "authorization" not in requests[0].headers
    assert sent_authorization(client.postgrest) == f"Bearer {key}"
    assert sent_authorization(client.storage) == f"Bearer {key}"


@pytest.mark.parametrize("key", NEW_KEYS)
async def test_async_functions_omit_a_new_format_key_as_bearer(key: str) -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(URL, key, AsyncHttpxSession(client=http_client))
        await client.functions.invoke("hello")

    assert requests[0].headers.get("apikey") == key
    assert "authorization" not in requests[0].headers
    assert await async_sent_authorization(client.postgrest) == f"Bearer {key}"
    assert await async_sent_authorization(client.storage) == f"Bearer {key}"


def test_sync_functions_send_a_legacy_key_as_bearer() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, LEGACY_KEY, HttpxSession(client=http_client))
        client.functions.invoke("hello")

    assert requests[0].headers.get("apikey") == LEGACY_KEY
    assert requests[0].headers.get("authorization") == f"Bearer {LEGACY_KEY}"


async def test_async_functions_send_a_legacy_key_as_bearer() -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(URL, LEGACY_KEY, AsyncHttpxSession(client=http_client))
        await client.functions.invoke("hello")

    assert requests[0].headers.get("apikey") == LEGACY_KEY
    assert requests[0].headers.get("authorization") == f"Bearer {LEGACY_KEY}"


@pytest.mark.parametrize("key", SESSION_KEYS)
def test_sync_functions_send_the_session_token_with_a_new_format_key(
    key: str,
) -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, key, HttpxSession(client=http_client))
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt")
            )
        )
        client.functions.invoke("hello")
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.SIGNED_OUT)
        )
        client.functions.invoke("hello")

    signed_in, signed_out = requests
    assert signed_in.headers.get("apikey") == key
    assert signed_in.headers.get("authorization") == "Bearer userjwt"
    assert signed_out.headers.get("apikey") == key
    assert "authorization" not in signed_out.headers
    assert sent_authorization(client.postgrest) == f"Bearer {key}"


@pytest.mark.parametrize("key", SESSION_KEYS)
async def test_async_functions_send_the_session_token_with_a_new_format_key(
    key: str,
) -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(URL, key, AsyncHttpxSession(client=http_client))
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt")
            )
        )
        await client.functions.invoke("hello")
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.SIGNED_OUT)
        )
        await client.functions.invoke("hello")

    signed_in, signed_out = requests
    assert signed_in.headers.get("apikey") == key
    assert signed_in.headers.get("authorization") == "Bearer userjwt"
    assert signed_out.headers.get("apikey") == key
    assert "authorization" not in signed_out.headers
    assert await async_sent_authorization(client.postgrest) == f"Bearer {key}"


@pytest.mark.parametrize("key", NEW_KEYS)
def test_sync_functions_send_a_custom_authorization_header_with_a_new_format_key(
    key: str,
) -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(
            URL,
            key,
            HttpxSession(client=http_client),
            headers={"Authorization": "Bearer customjwt"},
        )
        client.functions.invoke("hello")

    assert requests[0].headers.get("authorization") == "Bearer customjwt"


@pytest.mark.parametrize("key", NEW_KEYS)
async def test_async_functions_send_a_custom_authorization_header_with_a_new_format_key(
    key: str,
) -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(
            URL,
            key,
            AsyncHttpxSession(client=http_client),
            headers={"Authorization": "Bearer customjwt"},
        )
        await client.functions.invoke("hello")

    assert requests[0].headers.get("authorization") == "Bearer customjwt"


def user_list_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"users": [], "aud": "authenticated"})

    return httpx.MockTransport(handler)


@pytest.mark.parametrize("key", SECRET_KEYS)
def test_sync_auth_admin_sends_the_api_key_after_a_sign_in(key: str) -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=user_list_transport(requests)) as http_client:
        client = Client(
            URL, key, HttpxSession(client=http_client), headers={"X-Custom": "1"}
        )
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt")
            )
        )
        client.auth_admin.list_users()
        client.with_token("userjwt").auth_admin.list_users()

    assert len(requests) == 2
    for request in requests:
        assert request.url.path == "/auth/v1/admin/users"
        assert request.headers.get("apikey") == key
        assert request.headers.get("authorization") == f"Bearer {key}"
        assert request.headers.get("x-custom") == "1"
        assert request.headers.get("x-client-info", "").startswith("supabase-py/")


@pytest.mark.parametrize("key", SECRET_KEYS)
async def test_async_auth_admin_sends_the_api_key_after_a_sign_in(key: str) -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=user_list_transport(requests)) as http_client:
        client = AsyncClient(
            URL, key, AsyncHttpxSession(client=http_client), headers={"X-Custom": "1"}
        )
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt")
            )
        )
        await client.auth_admin.list_users()
        await client.with_token("userjwt").auth_admin.list_users()

    assert len(requests) == 2
    for request in requests:
        assert request.url.path == "/auth/v1/admin/users"
        assert request.headers.get("apikey") == key
        assert request.headers.get("authorization") == f"Bearer {key}"
        assert request.headers.get("x-custom") == "1"
        assert request.headers.get("x-client-info", "").startswith("supabase-py/")


def test_sync_auth_admin_uses_the_auth_options() -> None:
    policy = RetryPolicy(max_retries=2)
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            request_timeout=10,
            auth=AuthClientOptions(request_timeout=3, retry=policy),
            originate_traces=False,
        )
        admin = client.auth_admin

        assert client.auth_admin is admin
        assert admin.executor.request_timeout == 3
        assert admin.executor.retry_policy is policy
        assert not admin.executor.originate_traces


async def test_async_auth_admin_uses_the_auth_options() -> None:
    policy = RetryPolicy(max_retries=2)
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            request_timeout=10,
            auth=AuthClientOptions(request_timeout=3, retry=policy),
            originate_traces=False,
        )
        admin = client.auth_admin

        assert client.auth_admin is admin
        assert admin.executor.request_timeout == 3
        assert admin.executor.retry_policy is policy
        assert not admin.executor.originate_traces


def test_sync_closing_auth_admin_leaves_the_http_session_open() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=user_list_transport(requests)) as http_client:
        client = Client(URL, SERVICE_ROLE_JWT, HttpxSession(client=http_client))
        with client.auth_admin as admin:
            admin.list_users()
        client.auth_admin.list_users()

    assert len(requests) == 2


async def test_async_closing_auth_admin_leaves_the_http_session_open() -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=user_list_transport(requests)) as http_client:
        client = AsyncClient(
            URL, SERVICE_ROLE_JWT, AsyncHttpxSession(client=http_client)
        )
        async with client.auth_admin as admin:
            await admin.list_users()
        await client.auth_admin.list_users()

    assert len(requests) == 2


def test_sync_client_passes_request_timeouts_to_sub_clients() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            request_timeout=10,
            postgrest=PostgrestClientOptions(request_timeout=3),
            storage=StorageClientOptions(request_timeout=120),
        )
        assert client.postgrest.executor.request_timeout == 3
        assert client.storage.executor.request_timeout == 120
        assert client.auth.executor.request_timeout == 10
        assert client.functions.executor.request_timeout == 10


def test_sync_client_originates_traces_by_default() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        assert client.postgrest.executor.originate_traces
        assert client.storage.executor.originate_traces
        assert client.auth.executor.originate_traces
        assert client.functions.executor.originate_traces


def test_sync_client_passes_originate_traces_to_sub_clients() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), originate_traces=False
        )
        scoped = client.with_token("user-token")
        assert not client.postgrest.executor.originate_traces
        assert not client.postgrest.schema("private").executor.originate_traces
        assert not client.storage.executor.originate_traces
        assert not client.auth.executor.originate_traces
        assert not client.functions.executor.originate_traces
        assert not scoped.postgrest.executor.originate_traces


async def test_async_client_passes_originate_traces_to_sub_clients() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL, KEY, AsyncHttpxSession(client=http_client), originate_traces=False
        )
        scoped = client.with_token("user-token")
        assert not client.postgrest.executor.originate_traces
        assert not client.storage.executor.originate_traces
        assert not client.auth.executor.originate_traces
        assert not client.functions.executor.originate_traces
        assert not client.realtime.originate_traces
        assert not scoped.functions.executor.originate_traces


def test_sync_client_sends_an_originated_traceparent() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        client.functions.invoke("hello")
    assert re.fullmatch(
        r"00-[0-9a-f]{32}-[0-9a-f]{16}-00", requests[0].headers["traceparent"]
    )


async def test_create_async_client_passes_originate_traces() -> None:
    client = await supabase.httpx.create_async_client(URL, KEY, originate_traces=False)
    try:
        assert not client.postgrest.executor.originate_traces
    finally:
        await client.aclose()


async def test_async_client_passes_request_timeouts_to_sub_clients() -> None:
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            functions=FunctionsClientOptions(request_timeout=60),
        )
        assert client.functions.executor.request_timeout == 60
        assert client.postgrest.executor.request_timeout is None
        assert client.storage.executor.request_timeout is None
        assert client.auth.executor.request_timeout is None


def test_sync_client_passes_retry_policies_to_sub_clients() -> None:
    shared = RetryPolicy(max_retries=5)
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            retry=shared,
            postgrest=PostgrestClientOptions(retry=False),
            storage=StorageClientOptions(max_retries=4),
        )
        assert client.postgrest.executor.retry_policy == DatabaseRetry(enabled=False)
        assert client.storage.executor.retry_policy == StorageRetry(max_retries=4)
        assert client.auth.executor.retry_policy is shared
        assert client.functions.executor.retry_policy is shared


async def test_async_client_passes_retry_policies_to_sub_clients() -> None:
    policy = RetryPolicy(max_retries=0)
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            functions=FunctionsClientOptions(retry=policy),
        )
        assert client.functions.executor.retry_policy is policy
        assert client.postgrest.executor.retry_policy == DatabaseRetry()
        assert client.storage.executor.retry_policy == StorageRetry()
        assert client.auth.executor.retry_policy == RetryPolicy()


def test_create_client_passes_the_retry_policy() -> None:
    policy = RetryPolicy(max_retries=2)
    with supabase.httpx.create_client(URL, KEY, retry=policy) as client:
        assert client.functions.executor.retry_policy is policy
        assert client.auth.executor.retry_policy is policy
        assert client.postgrest.executor.retry_policy == DatabaseRetry()


async def test_create_async_clients_pass_the_retry_policy() -> None:
    policy = RetryPolicy(max_retries=2)
    async with await supabase.httpx.create_async_client(
        URL, KEY, retry=policy
    ) as client:
        assert client.auth.executor.retry_policy is policy
        assert client.storage.executor.retry_policy == StorageRetry()
    async with await supabase.aiohttp.create_async_client(
        URL, KEY, retry=policy
    ) as client:
        assert client.functions.executor.retry_policy is policy


def test_retry_policy_is_exported_from_supabase() -> None:
    assert ExportedRetryPolicy is RetryPolicy
    assert "RetryPolicy" in supabase.__all__


@pytest.mark.parametrize("request_timeout", [0, -1, float("nan"), float("inf")])
def test_sync_client_rejects_an_invalid_request_timeout(
    request_timeout: float,
) -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(ValueError, match="positive number of seconds"),
    ):
        Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            request_timeout=request_timeout,
        )


@pytest.mark.parametrize("request_timeout", [0, -1, float("nan"), float("inf")])
async def test_async_client_rejects_an_invalid_request_timeout(
    request_timeout: float,
) -> None:
    async with AsyncHttpxClient() as http_client:
        with pytest.raises(ValueError, match="positive number of seconds"):
            AsyncClient(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                request_timeout=request_timeout,
            )


def test_sync_client_passes_service_options_to_sub_clients() -> None:
    session_storage = SyncMemoryStorage()
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            postgrest=PostgrestClientOptions(schema="private"),
            auth=AuthClientOptions(
                auto_refresh_token=False,
                session_storage=session_storage,
                storage_key="custom-key",
                flow_type="implicit",
                append_flow_id_to_redirects=True,
            ),
        )
        assert client.postgrest.default_headers.get("Accept-Profile") == "private"
        assert client.auth._session_manager.storage is session_storage
        assert client.auth._session_manager.storage_key == "custom-key"
        assert client.auth._session_manager.auto_refresh_token is False
        assert client.auth.flow_type == "implicit"
        assert client.auth.append_flow_id_to_redirects is True


async def test_async_client_passes_service_options_to_sub_clients() -> None:
    session_storage = AsyncMemoryStorage()
    async with AsyncHttpxClient() as http_client:
        client = AsyncClient(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            postgrest=PostgrestClientOptions(schema="private"),
            auth=AuthClientOptions(
                auto_refresh_token=False,
                session_storage=session_storage,
                storage_key="custom-key",
                flow_type="implicit",
                append_flow_id_to_redirects=True,
            ),
        )
        assert client.postgrest.default_headers.get("Accept-Profile") == "private"
        assert client.auth._session_manager.storage is session_storage
        assert client.auth._session_manager.storage_key == "custom-key"
        assert client.auth._session_manager.auto_refresh_token is False
        assert client.auth.flow_type == "implicit"
        assert client.auth.append_flow_id_to_redirects is True


def test_sync_client_uses_service_defaults() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        assert client.postgrest.default_headers.get("Accept-Profile") == "public"
        assert isinstance(client.auth._session_manager.storage, SyncMemoryStorage)
        assert client.auth._session_manager.storage_key == STORAGE_KEY
        assert client.auth._session_manager.auto_refresh_token is True
        assert client.auth.flow_type == "pkce"


def test_client_sends_default_headers_with_custom_headers() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL, KEY, HttpxSession(client=http_client), headers={"x-app": "1"}
        )

    assert client.headers["x-app"] == "1"
    assert client.headers["X-Client-Info"].startswith(
        f"supabase-py/supabase v{supabase.__version__}; platform="
    )
    assert (
        client.postgrest.default_headers.get("X-Client-Info")
        == (client.headers["X-Client-Info"])
    )


def test_custom_headers_override_default_headers_regardless_of_case() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(
            URL,
            KEY,
            HttpxSession(client=http_client),
            headers={"x-client-info": "my-app"},
        )

    assert "X-Client-Info" not in client.headers
    assert client.headers["x-client-info"] == "my-app"
    assert client.postgrest.default_headers.get("X-Client-Info") == "my-app"


def test_client_headers_are_read_only() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))

    with pytest.raises(TypeError):
        client.headers["x-app"] = "1"  # pyrefly: ignore[unsupported-operation]


SESSION_CHANGES = [
    AuthStateChange(AuthChangeEvent.SIGNED_IN, MagicMock(access_token="first")),
    AuthStateChange(AuthChangeEvent.TOKEN_REFRESHED, MagicMock(access_token="second")),
    AuthStateChange(AuthChangeEvent.SIGNED_OUT),
]
SESSION_AUTHORIZATIONS = [
    *["Bearer first"] * 2,
    *["Bearer second"] * 2,
    *[f"Bearer {KEY}"] * 2,
]


def rows_transport(requests: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[])

    return httpx.MockTransport(handler)


def test_sync_kept_schema_clients_and_queries_follow_the_session() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=rows_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        private = client.schema("private")
        todos = client.table("todos").select("*")
        for change in SESSION_CHANGES:
            client.auth._session_manager.notify_all_subscribers(change)
            private.table("todos").select("*").execute()
            todos.execute()

    assert [
        request.headers.get("authorization") for request in requests
    ] == SESSION_AUTHORIZATIONS


async def test_async_kept_schema_clients_and_queries_follow_the_session() -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=rows_transport(requests)) as http_client:
        client = AsyncClient(URL, KEY, AsyncHttpxSession(client=http_client))
        private = client.schema("private")
        todos = client.table("todos").select("*")
        for change in SESSION_CHANGES:
            client.auth._session_manager.notify_all_subscribers(change)
            await private.table("todos").select("*").execute()
            await todos.execute()

    assert [
        request.headers.get("authorization") for request in requests
    ] == SESSION_AUTHORIZATIONS


def test_sync_explicit_postgrest_authorization_wins_over_the_session() -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=rows_transport(requests)) as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        client.postgrest.set_auth("explicit")
        sign_in(client)
        client.table("todos").select("*").execute()

    assert requests[0].headers.get("authorization") == "Bearer explicit"


def test_client_headers_follow_the_session() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        headers = client.headers

        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt")
            )
        )

    assert headers["Authorization"] == "Bearer userjwt"


def sign_in(client: Client | AsyncClient) -> None:
    client.auth._session_manager.notify_all_subscribers(
        AuthStateChange(AuthChangeEvent.SIGNED_IN, MagicMock(access_token="userjwt"))
    )


def authorization_headers(client: Client) -> list[str | None]:
    return [
        client.headers["Authorization"],
        client.auth.default_headers.get("Authorization"),
        sent_authorization(client.postgrest),
        sent_authorization(client.storage),
    ]


async def async_authorization_headers(client: AsyncClient) -> list[str | None]:
    return [
        client.headers["Authorization"],
        client.auth.default_headers.get("Authorization"),
        await async_sent_authorization(client.postgrest),
        await async_sent_authorization(client.storage),
    ]


@pytest.mark.parametrize("key", PUBLIC_KEYS)
def test_sync_client_sends_the_session_token_with_a_public_key(key: str) -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, key, HttpxSession(client=http_client))
        sign_in(client)

    assert authorization_headers(client) == ["Bearer userjwt"] * 4


SECRET_KEY_FUNCTIONS_AUTHORIZATION = [
    ("sb_secret_abc123", None),
    (SERVICE_ROLE_JWT, f"Bearer {SERVICE_ROLE_JWT}"),
]


@pytest.mark.parametrize(
    ("key", "functions_authorization"), SECRET_KEY_FUNCTIONS_AUTHORIZATION
)
def test_sync_client_keeps_a_secret_key_after_a_sign_in(
    key: str, functions_authorization: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    requests: list[httpx.Request] = []
    with SyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = Client(URL, key, HttpxSession(client=http_client))
        sign_in(client)
        sign_in(client)
        client.functions.invoke("hello")

    assert authorization_headers(client) == [f"Bearer {key}"] * 4
    assert requests[0].headers.get("authorization") == functions_authorization
    assert [record.levelname for record in caplog.records] == ["WARNING"]
    assert "service_role" in caplog.records[0].getMessage()


@pytest.mark.parametrize("key", PUBLIC_KEYS)
def test_sync_client_does_not_warn_on_a_sign_in_with_a_public_key(
    key: str, caplog: pytest.LogCaptureFixture
) -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, key, HttpxSession(client=http_client))
        sign_in(client)

    assert caplog.records == []


@pytest.mark.parametrize(
    ("key", "functions_authorization"), SECRET_KEY_FUNCTIONS_AUTHORIZATION
)
async def test_async_client_keeps_a_secret_key_after_a_sign_in(
    key: str, functions_authorization: str | None
) -> None:
    requests: list[httpx.Request] = []
    async with AsyncHttpxClient(transport=recording_transport(requests)) as http_client:
        client = AsyncClient(URL, key, AsyncHttpxSession(client=http_client))
        sign_in(client)
        await client.functions.invoke("hello")
        with patch.object(
            AsyncSupabaseAuthClient,
            "get_session",
            AsyncMock(return_value=MagicMock(access_token="userjwt")),
        ):
            realtime_token = await client._realtime_access_token()

    assert await async_authorization_headers(client) == [f"Bearer {key}"] * 4
    assert requests[0].headers.get("authorization") == functions_authorization
    assert realtime_token == key


@pytest.mark.parametrize("key", SECRET_KEYS)
def test_sync_create_keeps_a_secret_key_with_a_stored_session(key: str) -> None:
    session = MagicMock(access_token="storedjwt")
    with (
        SyncHttpxClient() as http_client,
        patch.object(
            SyncSupabaseAuthClient, "get_session", MagicMock(return_value=session)
        ),
    ):
        client = Client.create(URL, key, HttpxSession(client=http_client))

    assert authorization_headers(client) == [f"Bearer {key}"] * 4


@pytest.mark.parametrize("key", SECRET_KEYS)
async def test_async_create_keeps_a_secret_key_with_a_stored_session(key: str) -> None:
    session = MagicMock(access_token="storedjwt")
    async with AsyncHttpxClient() as http_client:
        with patch.object(
            AsyncSupabaseAuthClient, "get_session", AsyncMock(return_value=session)
        ):
            client = await AsyncClient.create(
                URL, key, AsyncHttpxSession(client=http_client)
            )

    assert await async_authorization_headers(client) == [f"Bearer {key}"] * 4


@pytest.mark.parametrize("request_timeout", [0, -1, float("nan"), float("inf")])
def test_sync_factory_rejects_an_invalid_request_timeout_before_creating_a_session(
    request_timeout: float,
) -> None:
    with (
        patch("supabase.aiohttp.ClientSession") as aiohttp_session,
        patch("supabase.httpx.SyncHttpxClient") as sync_httpx_client,
        patch("supabase.httpx.AsyncHttpxClient") as async_httpx_client,
        pytest.raises(ValueError, match="positive number of seconds"),
    ):
        supabase.httpx.create_client(URL, KEY, request_timeout=request_timeout)
    aiohttp_session.assert_not_called()
    sync_httpx_client.assert_not_called()
    async_httpx_client.assert_not_called()


@pytest.mark.parametrize("request_timeout", [0, -1, float("nan"), float("inf")])
@pytest.mark.parametrize(
    "factory",
    [supabase.httpx.create_async_client, supabase.aiohttp.create_async_client],
)
async def test_async_factories_reject_an_invalid_request_timeout_before_creating_a_session(
    request_timeout: float, factory: AsyncFactory
) -> None:
    with (
        patch("supabase.aiohttp.ClientSession") as aiohttp_session,
        patch("supabase.httpx.SyncHttpxClient") as sync_httpx_client,
        patch("supabase.httpx.AsyncHttpxClient") as async_httpx_client,
        pytest.raises(ValueError, match="positive number of seconds"),
    ):
        await factory(URL, KEY, request_timeout=request_timeout)
    aiohttp_session.assert_not_called()
    sync_httpx_client.assert_not_called()
    async_httpx_client.assert_not_called()


def test_sync_client_shares_one_auth_client_between_threads() -> None:
    with SyncHttpxClient() as http_client:
        client = Client(URL, KEY, HttpxSession(client=http_client))
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(lambda: client.auth) for _ in range(32)]
            auth_clients = [future.result() for future in futures]

    assert all(auth is auth_clients[0] for auth in auth_clients)


def session_json(*, expires_at: int) -> str:
    return json.dumps(
        {
            "access_token": "storedjwt",
            "refresh_token": "storedrefresh",
            "token_type": "bearer",
            "expires_in": 3600,
            "expires_at": expires_at,
            "user": {
                "id": "11111111-1111-1111-1111-111111111111",
                "aud": "authenticated",
                "app_metadata": {},
                "user_metadata": {},
                "created_at": "2026-01-01T00:00:00Z",
            },
        }
    )


def token_endpoint(status_code: int, html: bool = False) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        if html:
            return httpx.Response(status_code, content=b"<html>Forbidden</html>")
        return httpx.Response(
            status_code,
            json={"error_code": "refresh_token_not_found", "msg": "rejected"},
        )

    return httpx.MockTransport(handler)


class FailingSyncStorage(SyncMemoryStorage):
    @override
    def get_item(self, key: str) -> str | None:
        raise OSError("storage is unreachable")


class FailingAsyncStorage(AsyncMemoryStorage):
    @override
    async def get_item(self, key: str) -> str | None:
        raise OSError("storage is unreachable")


NO_RETRY = RetryPolicy(max_retries=0)


def test_sync_create_starts_without_a_session_when_its_refresh_is_rejected() -> None:
    storage = SyncMemoryStorage()
    storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    with SyncHttpxClient(transport=token_endpoint(400)) as http_client:
        client = Client.create(
            URL,
            KEY,
            HttpxSession(client=http_client),
            auth=AuthClientOptions(session_storage=storage),
        )

    assert authorization_headers(client) == [f"Bearer {KEY}"] * 4
    assert storage.storage == {}


async def test_async_create_starts_without_a_session_when_its_refresh_is_rejected() -> (
    None
):
    storage = AsyncMemoryStorage()
    await storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    async with AsyncHttpxClient(transport=token_endpoint(400)) as http_client:
        client = await AsyncClient.create(
            URL,
            KEY,
            AsyncHttpxSession(client=http_client),
            auth=AuthClientOptions(session_storage=storage),
        )
        await client.aclose()

    assert await async_authorization_headers(client) == [f"Bearer {KEY}"] * 4
    assert storage.storage == {}


def test_sync_create_raises_a_refresh_failure_worth_retrying() -> None:
    storage = SyncMemoryStorage()
    storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    with (
        SyncHttpxClient(transport=token_endpoint(503)) as http_client,
        pytest.raises(AuthRetryableError),
    ):
        Client.create(
            URL,
            KEY,
            HttpxSession(client=http_client),
            retry=NO_RETRY,
            auth=AuthClientOptions(session_storage=storage),
        )

    assert STORAGE_KEY in storage.storage


async def test_async_create_raises_a_refresh_failure_worth_retrying() -> None:
    storage = AsyncMemoryStorage()
    await storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    async with AsyncHttpxClient(transport=token_endpoint(503)) as http_client:
        with pytest.raises(AuthRetryableError):
            await AsyncClient.create(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                retry=NO_RETRY,
                auth=AuthClientOptions(session_storage=storage),
            )

    assert STORAGE_KEY in storage.storage


def test_sync_create_raises_a_session_storage_failure() -> None:
    with (
        SyncHttpxClient() as http_client,
        pytest.raises(OSError, match="storage is unreachable"),
    ):
        Client.create(
            URL,
            KEY,
            HttpxSession(client=http_client),
            auth=AuthClientOptions(session_storage=FailingSyncStorage()),
        )


async def test_async_create_raises_a_session_storage_failure() -> None:
    async with AsyncHttpxClient() as http_client:
        with pytest.raises(OSError, match="storage is unreachable"):
            await AsyncClient.create(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                auth=AuthClientOptions(session_storage=FailingAsyncStorage()),
            )


def test_sync_create_raises_a_refresh_failure_it_cannot_parse() -> None:
    storage = SyncMemoryStorage()
    storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    with (
        SyncHttpxClient(transport=token_endpoint(403, html=True)) as http_client,
        pytest.raises(AuthUnknownError),
    ):
        Client.create(
            URL,
            KEY,
            HttpxSession(client=http_client),
            auth=AuthClientOptions(session_storage=storage),
        )

    assert STORAGE_KEY in storage.storage


async def test_async_create_raises_a_refresh_failure_it_cannot_parse() -> None:
    storage = AsyncMemoryStorage()
    await storage.set_item(STORAGE_KEY, session_json(expires_at=1))
    async with AsyncHttpxClient(
        transport=token_endpoint(403, html=True)
    ) as http_client:
        with pytest.raises(AuthUnknownError):
            await AsyncClient.create(
                URL,
                KEY,
                AsyncHttpxSession(client=http_client),
                auth=AuthClientOptions(session_storage=storage),
            )

    assert STORAGE_KEY in storage.storage


VALID_SESSION_EXPIRES_AT = 4_102_444_800


def test_create_client_uses_the_stored_session() -> None:
    storage = SyncMemoryStorage()
    storage.set_item(STORAGE_KEY, session_json(expires_at=VALID_SESSION_EXPIRES_AT))

    with supabase.httpx.create_client(
        URL, KEY, auth=AuthClientOptions(session_storage=storage)
    ) as client:
        assert authorization_headers(client) == ["Bearer storedjwt"] * 4
        assert client.auth._session_manager.refresh_token_timer is not None


@pytest.mark.parametrize(
    "factory",
    [supabase.httpx.create_async_client, supabase.aiohttp.create_async_client],
)
async def test_create_async_client_uses_the_stored_session(
    factory: AsyncFactory,
) -> None:
    storage = AsyncMemoryStorage()
    await storage.set_item(
        STORAGE_KEY, session_json(expires_at=VALID_SESSION_EXPIRES_AT)
    )

    async with await factory(
        URL, KEY, auth=AuthClientOptions(session_storage=storage)
    ) as client:
        assert await async_authorization_headers(client) == ["Bearer storedjwt"] * 4
        assert client.auth._session_manager.refresh_token_timer is not None


def test_create_client_closes_the_http_client_it_created_when_restoring_fails() -> None:
    http_client = SyncHttpxClient()
    with (
        patch("supabase.httpx.SyncHttpxClient", return_value=http_client),
        pytest.raises(OSError, match="storage is unreachable"),
    ):
        supabase.httpx.create_client(
            URL, KEY, auth=AuthClientOptions(session_storage=FailingSyncStorage())
        )

    assert http_client.is_closed


async def test_httpx_create_async_client_closes_the_http_client_it_created_when_restoring_fails() -> (
    None
):
    http_client = AsyncHttpxClient()
    with (
        patch("supabase.httpx.AsyncHttpxClient", return_value=http_client),
        pytest.raises(OSError, match="storage is unreachable"),
    ):
        await supabase.httpx.create_async_client(
            URL, KEY, auth=AuthClientOptions(session_storage=FailingAsyncStorage())
        )

    assert http_client.is_closed


async def test_aiohttp_create_async_client_closes_the_http_client_it_created_when_restoring_fails() -> (
    None
):
    http_client = ClientSession()
    with (
        patch("supabase.aiohttp.ClientSession", return_value=http_client),
        pytest.raises(OSError, match="storage is unreachable"),
    ):
        await supabase.aiohttp.create_async_client(
            URL, KEY, auth=AuthClientOptions(session_storage=FailingAsyncStorage())
        )

    assert http_client.closed
