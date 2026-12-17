import time

import pytest
from storage3 import StorageAPIError
from supabase_auth import AuthAPIError, Session
from supabase_utils.types import JSON

from supabase import Client, TracePropagationOptions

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
    third_party_session,
)
from .conftest import SyncClientCallable


def request_context(client: Client) -> dict[str, JSON]:
    response = client.schema(SCHEMA).rpc("request_context").execute()
    assert isinstance(response.data, dict)
    return response.data


def function_headers(client: Client) -> dict[str, JSON]:
    body = client.functions.invoke("inspect").json()
    assert isinstance(body, dict)
    headers = body["headers"]
    assert isinstance(headers, dict)
    return headers


def upload(client: Client) -> None:
    client.storage.from_(BUCKET).upload(new_path(), b"hello")


def assert_anonymous(client: Client) -> None:
    assert request_context(client)["role"] == "anon"
    assert function_headers(client).get("authorization") is None
    with pytest.raises(StorageAPIError, match=ROW_LEVEL_SECURITY_VIOLATION):
        upload(client)


def assert_signed_in(client: Client, session: Session) -> None:
    authorization = f"Bearer {session.access_token}"
    context = request_context(client)
    assert context["role"] == "authenticated"
    assert context["sub"] == str(session.user.id)
    assert context["authorization"] == authorization
    assert function_headers(client).get("authorization") == authorization
    upload(client)


def sign_up(client: Client) -> Session:
    response = client.auth.sign_up(email=new_email(), password=PASSWORD)
    assert response.session is not None
    return response.session


def test_signing_in_sends_the_session_to_every_service(
    create_client: SyncClientCallable,
) -> None:
    with create_client(URL, PUBLISHABLE_KEY) as client:
        assert_anonymous(client)

        session = sign_up(client)

        assert_signed_in(client, session)


def test_refreshing_the_session_sends_the_new_token(
    create_client: SyncClientCallable,
) -> None:
    with create_client(URL, PUBLISHABLE_KEY) as client:
        session = sign_up(client)
        assert_signed_in(client, session)
        # A refresh in the same second as the sign-up gets the same token.
        time.sleep(1)

        refreshed = client.auth.refresh_session().session

        assert refreshed is not None
        assert refreshed.access_token != session.access_token
        assert_signed_in(client, refreshed)


def test_signing_out_sends_the_api_key_again(
    create_client: SyncClientCallable,
) -> None:
    with create_client(URL, PUBLISHABLE_KEY) as client:
        assert_signed_in(client, sign_up(client))

        client.auth.sign_out()

        assert_anonymous(client)


def test_access_token_reaches_every_service(
    create_client: SyncClientCallable,
) -> None:
    session = third_party_session()
    token = session.access_token

    with create_client(URL, PUBLISHABLE_KEY, access_token=lambda: token) as client:
        context = request_context(client)
        assert context["role"] == "authenticated"
        assert context["sub"] == str(session.user.id)
        assert context["authorization"] == f"Bearer {token}"
        assert function_headers(client).get("authorization") == f"Bearer {token}"
        upload(client)


def test_access_token_returning_none_sends_the_api_key(
    create_client: SyncClientCallable,
) -> None:
    with create_client(URL, PUBLISHABLE_KEY, access_token=lambda: None) as client:
        assert_anonymous(client)


def test_the_active_trace_context_reaches_the_services(
    create_client: SyncClientCallable,
) -> None:
    with create_client(
        URL, PUBLISHABLE_KEY, trace_propagation=TracePropagationOptions()
    ) as client:
        with active_span():
            context = request_context(client)
            headers = function_headers(client)

        assert context["traceparent"] == TRACEPARENT
        assert headers["traceparent"] == TRACEPARENT


def test_a_request_without_a_trace_originates_one(
    create_client: SyncClientCallable,
) -> None:
    with create_client(URL, PUBLISHABLE_KEY) as client:
        traceparent = request_context(client)["traceparent"]

        assert isinstance(traceparent, str)
        assert ORIGINATED_TRACEPARENT.fullmatch(traceparent)


def test_auth_admin_manages_users_with_the_service_role_key(
    create_client: SyncClientCallable,
) -> None:
    session = third_party_session()

    with create_client(URL, SERVICE_ROLE_KEY) as client:
        response = client.auth_admin.get_user_by_id(session.user.id)
        assert response.user.email == session.user.email

        client.auth_admin.delete_user(user_id=session.user.id)

        with pytest.raises(AuthAPIError, match="User not found"):
            client.auth_admin.get_user_by_id(session.user.id)
