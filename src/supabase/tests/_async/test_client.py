import asyncio
import logging
import os
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from httpx import AsyncClient as AsyncHttpxClient
from supabase_auth import AsyncMemoryStorage, AsyncSupabaseAuthClient
from supabase_auth.types import AuthChangeEvent, AuthStateChange
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.http.io import _SharedAsyncHttpSession

from supabase import (
    AsyncClient,
    AuthClientOptions,
)

from .conftest import AsyncClientCallable

url = os.environ["SUPABASE_TEST_URL"]
key = os.environ["SUPABASE_TEST_KEY"]


async def realtime_access_token(client: AsyncClient) -> str | None:
    token_callback = client.realtime.get_access_token
    assert token_callback is not None
    return await token_callback()


SESSION_EVENTS = [
    AuthChangeEvent.INITIAL_SESSION,
    AuthChangeEvent.SIGNED_IN,
    AuthChangeEvent.TOKEN_REFRESHED,
    AuthChangeEvent.USER_UPDATED,
    AuthChangeEvent.PASSWORD_RECOVERY,
    AuthChangeEvent.MFA_CHALLENGE_VERIFIED,
]


async def test_postgrest_client(create_async_client: AsyncClientCallable) -> None:
    async with await create_async_client(url, key) as client:
        assert client.table("sample")
        assert client.postgrest.schema("new_schema")


async def test_rpc_client(create_async_client: AsyncClientCallable) -> None:
    async with await create_async_client(url, key) as client:
        assert client.rpc("test_fn")


async def test_function_initialization(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        session = client.functions.executor.session
        assert isinstance(session, _SharedAsyncHttpSession)
        assert session.session is client.http_session


async def test_uses_key_as_authorization_header_by_default(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        assert client.headers.get("apiKey") == key
        assert client.headers.get("Authorization") == f"Bearer {key}"

        assert client.postgrest.default_headers.get("apiKey") == key
        assert client.postgrest.default_headers.get("Authorization") == f"Bearer {key}"

        assert client.auth.default_headers.get("apiKey") == key
        assert client.auth.default_headers.get("Authorization") == f"Bearer {key}"

        assert client.storage.default_headers.get("apiKey") == key
        assert client.storage.default_headers.get("Authorization") == f"Bearer {key}"


async def test_schema_update(create_async_client: AsyncClientCallable) -> None:
    async with await create_async_client(url, key) as client:
        assert client.postgrest
        assert client.schema("new_schema")


async def test_sub_clients_are_built_once(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        assert client.auth is client.auth
        assert client.postgrest is client.postgrest
        assert client.storage is client.storage
        assert client.functions is client.functions


@pytest.mark.parametrize("event", SESSION_EVENTS)
async def test_auth_events_with_a_session_use_its_access_token(
    create_async_client: AsyncClientCallable, event: AuthChangeEvent
) -> None:
    async with await create_async_client(url, key) as client:
        postgrest = client.postgrest
        storage = client.storage
        functions = client.functions
        session = MagicMock(access_token="secretuserjwt", expires_at=None)

        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(event, session)
        )

        authorization = "Bearer secretuserjwt"
        assert client.postgrest is postgrest
        assert client.storage is storage
        assert client.functions is functions
        assert client.headers.get("apiKey") == key
        assert client.headers.get("Authorization") == authorization
        assert client.postgrest.default_headers.get("Authorization") == authorization
        assert client.storage.default_headers.get("Authorization") == authorization
        assert client.functions.default_headers.get("Authorization") == authorization
        assert client.auth.default_headers.get("Authorization") == authorization
        assert await realtime_access_token(client) == "secretuserjwt"


async def test_auth_events_without_a_session_use_the_key(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(
                AuthChangeEvent.SIGNED_IN, MagicMock(access_token="secretuserjwt")
            )
        )

        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.SIGNED_OUT)
        )

        authorization = f"Bearer {key}"
        assert client.headers.get("Authorization") == authorization
        assert client.postgrest.default_headers.get("Authorization") == authorization
        assert client.storage.default_headers.get("Authorization") == authorization
        assert client.functions.default_headers.get("Authorization") == authorization
        assert client.auth.default_headers.get("Authorization") == authorization
        assert await realtime_access_token(client) == key


@pytest.mark.parametrize(
    ("change", "token"),
    [
        *(
            (AuthStateChange(event, MagicMock(access_token="userjwt")), "userjwt")
            for event in SESSION_EVENTS
        ),
        (AuthStateChange(AuthChangeEvent.SIGNED_OUT), key),
    ],
    ids=[*(event.value for event in SESSION_EVENTS), "SIGNED_OUT"],
)
async def test_auth_events_send_the_token_to_realtime_right_away(
    create_async_client: AsyncClientCallable, change: AuthStateChange, token: str
) -> None:
    async with await create_async_client(url, key) as client:
        realtime = client.realtime
        with patch.object(realtime, "set_auth", AsyncMock()) as set_auth:
            client.auth._session_manager.notify_all_subscribers(change)
            await asyncio.sleep(0)

        set_auth.assert_awaited_once_with()
        assert await realtime_access_token(client) == token


async def test_auth_events_do_not_create_realtime(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.SIGNED_IN, MagicMock(access_token="jwt"))
        )

        assert "realtime" not in client.__dict__


async def test_a_failed_realtime_token_update_is_logged(
    create_async_client: AsyncClientCallable, caplog: pytest.LogCaptureFixture
) -> None:
    async with await create_async_client(url, key) as client:
        realtime = client.realtime
        failure = AsyncMock(side_effect=OSError("refresh failed for secretjwt"))
        with (
            caplog.at_level(logging.WARNING, logger="supabase.client"),
            patch.object(realtime, "set_auth", failure),
        ):
            client.auth._session_manager.notify_all_subscribers(
                AuthStateChange(
                    AuthChangeEvent.SIGNED_IN, MagicMock(access_token="jwt")
                )
            )
            await asyncio.sleep(0)
            await asyncio.sleep(0)

        assert "could not send the access token to realtime: OSError" in caplog.text
        assert "secretjwt" not in caplog.text


async def test_aclose_cancels_pending_realtime_token_updates(
    create_async_client: AsyncClientCallable,
) -> None:
    client = await create_async_client(url, key)
    started = asyncio.Event()
    tasks: list[asyncio.Task[object]] = []

    async def wait_forever() -> None:
        task = asyncio.current_task()
        assert task is not None
        tasks.append(task)
        started.set()
        await asyncio.Event().wait()

    with patch.object(client.realtime, "set_auth", wait_forever):
        client.auth._session_manager.notify_all_subscribers(
            AuthStateChange(AuthChangeEvent.SIGNED_IN, MagicMock(access_token="jwt"))
        )
        await started.wait()
        await client.aclose()
        await asyncio.sleep(0)

    assert tasks[0].cancelled()


async def test_realtime_reads_the_token_from_the_session(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        session = MagicMock(access_token="refreshedjwt")
        with patch.object(
            client.auth, "get_session", AsyncMock(return_value=session)
        ) as get_session:
            assert await realtime_access_token(client) == "refreshedjwt"

        get_session.assert_awaited_once_with()
        assert client.headers.get("Authorization") == f"Bearer {key}"


async def test_realtime_sends_http_requests_with_the_client_session_and_api_key(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        assert client.realtime.http_session is client.http_session
        assert client.realtime.headers["apikey"] == key


async def test_realtime_uses_the_authorization_token_without_a_session(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(
        url, key, headers={"Authorization": "Bearer customjwt"}
    ) as client:
        with patch.object(client.auth, "get_session", AsyncMock(return_value=None)):
            assert await realtime_access_token(client) == "customjwt"


async def test_a_failed_session_refresh_raises_from_the_realtime_token(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(url, key) as client:
        failure = AsyncMock(side_effect=OSError("auth is unreachable"))
        with (
            patch.object(client.auth, "get_session", failure),
            pytest.raises(OSError, match="auth is unreachable"),
        ):
            await realtime_access_token(client)


async def test_create_uses_the_stored_session_token() -> None:
    session = MagicMock(access_token="secretuserjwt", expires_at=None)
    async with AsyncHttpxClient() as http_client:
        with patch.object(
            AsyncSupabaseAuthClient, "get_session", AsyncMock(return_value=session)
        ):
            client = await AsyncClient.create(
                url, key, AsyncHttpxSession(client=http_client)
            )

        authorization = "Bearer secretuserjwt"
        assert client.headers.get("Authorization") == authorization
        assert client.postgrest.default_headers.get("Authorization") == authorization
        assert client.auth.default_headers.get("Authorization") == authorization
        assert await realtime_access_token(client) == "secretuserjwt"


async def test_supports_setting_a_global_authorization_header(
    create_async_client: AsyncClientCallable,
) -> None:
    authorization = "Bearer secretuserjwt"

    async with await create_async_client(
        url, key, headers={"Authorization": authorization}
    ) as client:
        assert client.headers.get("apiKey") == key
        assert client.headers.get("Authorization") == authorization

        assert client.postgrest.default_headers.get("apiKey") == key
        assert client.postgrest.default_headers.get("Authorization") == authorization

        assert client.auth.default_headers.get("apiKey") == key
        assert client.auth.default_headers.get("Authorization") == authorization

        assert client.storage.default_headers.get("apiKey") == key
        assert client.storage.default_headers.get("Authorization") == authorization

        assert await realtime_access_token(client) == "secretuserjwt"


async def test_realtime_uses_the_key_with_a_non_bearer_authorization_header(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(
        url, key, headers={"Authorization": "Basic dXNlcjpwYXNz"}
    ) as client:
        assert await realtime_access_token(client) == key


async def test_mutable_headers_issue(create_async_client: AsyncClientCallable) -> None:
    shared_headers = {"Authorization": "Bearer initial-token"}
    shared_auth = AuthClientOptions(session_storage=AsyncMemoryStorage())

    async with (
        await create_async_client(
            url, key, headers=shared_headers, auth=shared_auth
        ) as client1,
        await create_async_client(
            url, key, headers=shared_headers, auth=shared_auth
        ) as client2,
    ):
        client1._set_access_token("modified-token")
        assert client2.headers["Authorization"] == "Bearer initial-token"
        assert client1.headers["Authorization"] == "Bearer modified-token"
        assert shared_headers["Authorization"] == "Bearer initial-token"


async def test_global_authorization_header_issue(
    create_async_client: AsyncClientCallable,
) -> None:
    authorization = "Bearer secretuserjwt"
    async with await create_async_client(
        url, key, headers={"Authorization": authorization}
    ) as client:
        assert client.headers.get("apiKey") == key


async def test_custom_headers(create_async_client: AsyncClientCallable) -> None:
    headers = {"x-app-name": "apple", "x-version": "1.0"}

    async with await create_async_client(url, key, headers=headers) as client:
        assert client.headers.get("x-app-name") == "apple"
        assert client.headers.get("x-version") == "1.0"


async def test_custom_headers_immutable(
    create_async_client: AsyncClientCallable,
) -> None:
    headers = {"x-app-name": "apple", "x-version": "1.0"}
    async with await create_async_client(url, key, headers=headers) as client:
        headers["x-app-name"] = "grapes"

        assert client.headers.get("x-app-name") == "apple"
        assert client.headers.get("x-version") == "1.0"


async def test_httpx_client_base_url_isolation(
    create_async_client: AsyncClientCallable,
) -> None:
    """Test that shared httpx_client doesn't cause base_url mutation between services.
    This test reproduces the issue where accessing PostgREST after Storage causes
    Storage requests to hit the wrong endpoint (404 errors).
    See: https://github.com/supabase/supabase-py/issues/1244
    """
    # Create client with shared httpx instance
    async with await create_async_client(url, key) as client:
        # Access storage and capture its base_url
        storage = client.storage
        storage_base_url = str(storage.base_url).rstrip("/")
        assert storage_base_url.endswith("/storage/v1"), (
            f"Expected storage base_url to end with '/storage/v1', got {storage_base_url}"
        )

        # Access postgrest (this should NOT mutate storage's base_url)
        postgrest = client.postgrest
        postgrest_base_url = str(postgrest.base_url).rstrip("/")
        assert postgrest_base_url.endswith("/rest/v1"), (
            f"Expected postgrest base_url to end with '/rest/v1', got {postgrest_base_url}"
        )

        # Verify storage still has the correct base_url
        storage_base_url_after = str(storage.base_url).rstrip("/")
        assert storage_base_url_after.endswith("/storage/v1"), (
            f"Storage base_url was mutated! Expected '/storage/v1', got {storage_base_url_after}"
        )

        assert str(storage.base_url).rstrip("/").endswith("/storage/v1"), (
            "Storage base_url was mutated after accessing functions"
        )
        assert str(postgrest.base_url).rstrip("/").endswith("/rest/v1"), (
            "PostgREST base_url was mutated after accessing functions"
        )
