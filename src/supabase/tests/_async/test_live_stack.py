import asyncio

import pytest
from realtime import RealtimeChannelOptions
from storage3 import StorageAPIError
from supabase_auth import AuthAPIError, Session
from supabase_utils.types import JSON

from supabase import AsyncClient, TracePropagationOptions

from ..live_stack import (
    BUCKET,
    ORIGINATED_TRACEPARENT,
    PASSWORD,
    PUBLISHABLE_KEY,
    ROW_LEVEL_SECURITY_VIOLATION,
    SCHEMA,
    SERVICE_ROLE_KEY,
    TRACEPARENT,
    URL,
    active_span,
    new_email,
    new_path,
    new_topic,
    third_party_session,
)
from .conftest import AsyncClientCallable


async def request_context(client: AsyncClient) -> dict[str, JSON]:
    response = await client.schema(SCHEMA).rpc("request_context").execute()
    assert isinstance(response.data, dict)
    return response.data


async def function_headers(client: AsyncClient) -> dict[str, JSON]:
    response = await client.functions.invoke("inspect")
    body = response.json()
    assert isinstance(body, dict)
    headers = body["headers"]
    assert isinstance(headers, dict)
    return headers


async def upload(client: AsyncClient) -> None:
    await client.storage.from_(BUCKET).upload(new_path(), b"hello")


async def join_private_channel(client: AsyncClient) -> None:
    options = RealtimeChannelOptions().private()
    async with client.realtime.channel(new_topic(), options):
        pass


async def assert_anonymous(client: AsyncClient) -> None:
    assert (await request_context(client))["role"] == "anon"
    assert (await function_headers(client)).get("authorization") is None
    with pytest.raises(StorageAPIError, match=ROW_LEVEL_SECURITY_VIOLATION):
        await upload(client)


async def assert_signed_in(client: AsyncClient, session: Session) -> None:
    authorization = f"Bearer {session.access_token}"
    context = await request_context(client)
    assert context["role"] == "authenticated"
    assert context["sub"] == str(session.user.id)
    assert context["authorization"] == authorization
    assert (await function_headers(client)).get("authorization") == authorization
    await upload(client)


async def sign_up(client: AsyncClient) -> Session:
    response = await client.auth.sign_up(email=new_email(), password=PASSWORD)
    assert response.session is not None
    return response.session


async def test_signing_in_sends_the_session_to_every_service(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(URL, PUBLISHABLE_KEY) as client:
        await assert_anonymous(client)

        session = await sign_up(client)

        await assert_signed_in(client, session)
        await join_private_channel(client)


async def test_refreshing_the_session_sends_the_new_token(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(URL, PUBLISHABLE_KEY) as client:
        session = await sign_up(client)
        await assert_signed_in(client, session)
        # A refresh in the same second as the sign-up gets the same token.
        await asyncio.sleep(1)

        refreshed = (await client.auth.refresh_session()).session

        assert refreshed is not None
        assert refreshed.access_token != session.access_token
        await assert_signed_in(client, refreshed)
        await join_private_channel(client)


async def test_signing_out_sends_the_api_key_again(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(URL, PUBLISHABLE_KEY) as client:
        await assert_signed_in(client, await sign_up(client))

        await client.auth.sign_out()

        await assert_anonymous(client)


async def test_access_token_reaches_every_service(
    create_async_client: AsyncClientCallable,
) -> None:
    session = third_party_session()
    token = session.access_token

    async def access_token() -> str:
        return token

    async with await create_async_client(
        URL, PUBLISHABLE_KEY, access_token=access_token
    ) as client:
        context = await request_context(client)
        assert context["role"] == "authenticated"
        assert context["sub"] == str(session.user.id)
        assert context["authorization"] == f"Bearer {token}"
        assert (await function_headers(client)).get(
            "authorization"
        ) == f"Bearer {token}"
        await upload(client)
        await join_private_channel(client)


async def test_access_token_returning_none_sends_the_api_key(
    create_async_client: AsyncClientCallable,
) -> None:
    async def access_token() -> None:
        return None

    async with await create_async_client(
        URL, PUBLISHABLE_KEY, access_token=access_token
    ) as client:
        await assert_anonymous(client)


async def test_the_active_trace_context_reaches_the_services(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(
        URL, PUBLISHABLE_KEY, trace_propagation=TracePropagationOptions()
    ) as client:
        with active_span():
            context = await request_context(client)
            headers = await function_headers(client)

        assert context["traceparent"] == TRACEPARENT
        assert headers["traceparent"] == TRACEPARENT


async def test_a_request_without_a_trace_originates_one(
    create_async_client: AsyncClientCallable,
) -> None:
    async with await create_async_client(URL, PUBLISHABLE_KEY) as client:
        traceparent = (await request_context(client))["traceparent"]

        assert isinstance(traceparent, str)
        assert ORIGINATED_TRACEPARENT.fullmatch(traceparent)


async def test_auth_admin_manages_users_with_the_service_role_key(
    create_async_client: AsyncClientCallable,
) -> None:
    session = third_party_session()

    async with await create_async_client(URL, SERVICE_ROLE_KEY) as client:
        response = await client.auth_admin.get_user_by_id(session.user.id)
        assert response.user.email == session.user.email

        await client.auth_admin.delete_user(user_id=session.user.id)

        with pytest.raises(AuthAPIError, match="User not found"):
            await client.auth_admin.get_user_by_id(session.user.id)
