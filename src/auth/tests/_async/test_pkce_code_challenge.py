import json
import time
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from httpx import AsyncClient, ConnectError, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.http.errors import SupabaseTransportError
from yarl import URL

from supabase_auth import AsyncMemoryStorage, AsyncSupabaseAuthClient
from supabase_auth.errors import (
    AuthAPIError,
    AuthError,
    AuthPKCECodeVerifierMissingError,
    AuthRetryableError,
    ErrorCode,
)
from supabase_auth.helpers import generate_pkce_challenge
from supabase_auth.types import (
    AuthChangeEvent,
    AuthFlowType,
    AuthStateChange,
    Session,
    UserAttributes,
)

USER = {
    "id": "11111111-1111-1111-1111-111111111111",
    "aud": "authenticated",
    "app_metadata": {},
    "user_metadata": {},
    "created_at": "2020-01-01T00:00:00Z",
}
SESSION = {
    "access_token": "access-token",
    "refresh_token": "refresh-token",
    "expires_in": 3600,
    "token_type": "bearer",
    "user": USER,
}


def mock_client(
    payload: Any,
    requests: list[Request],
    flow_type: AuthFlowType = "pkce",
    append_flow_id_to_redirects: bool = False,
) -> AsyncSupabaseAuthClient:
    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(200, json=payload)

    return AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
        flow_type=flow_type,
        append_flow_id_to_redirects=append_flow_id_to_redirects,
    )


def legacy_verifier_key(client: AsyncSupabaseAuthClient) -> str:
    return f"{client._session_manager.storage_key}-code-verifier"


def request_body(requests: list[Request]) -> dict[str, Any]:
    assert len(requests) == 1
    body: dict[str, Any] = json.loads(requests[0].content)
    return body


async def legacy_verifier(client: AsyncSupabaseAuthClient) -> str | None:
    return await client._session_manager.storage.get_item(legacy_verifier_key(client))


def flow_key(client: AsyncSupabaseAuthClient, flow_id: str) -> str:
    return f"{client._session_manager.storage_key}-flow-{flow_id}-code-verifier"


async def flow_verifier(client: AsyncSupabaseAuthClient, flow_id: str) -> str | None:
    raw = await client._session_manager.storage.get_item(flow_key(client, flow_id))
    if raw is None:
        return None
    code_verifier: str = json.loads(raw)["code_verifier"]
    return code_verifier


async def age_flow(client: AsyncSupabaseAuthClient, flow_id: str, age: float) -> None:
    key = flow_key(client, flow_id)
    raw = await client._session_manager.storage.get_item(key)
    assert raw
    record = {**json.loads(raw), "started_at": time.time() - age}
    await client._session_manager.storage.set_item(key, json.dumps(record))


def flow_index_key(client: AsyncSupabaseAuthClient) -> str:
    return f"{client._session_manager.storage_key}-flows-code-verifier"


async def pending_flows(client: AsyncSupabaseAuthClient) -> list[str]:
    raw = await client._session_manager.storage.get_item(flow_index_key(client))
    flows: list[str] = json.loads(raw) if raw else []
    return flows


async def stored_verifier(client: AsyncSupabaseAuthClient) -> str | None:
    flows = await pending_flows(client)
    return await flow_verifier(client, flows[-1]) if flows else None


async def start_oauth_flow(client: AsyncSupabaseAuthClient) -> str:
    response = await client.sign_in_with_oauth(provider="github")
    assert response.flow_id
    return response.flow_id


async def store_session(client: AsyncSupabaseAuthClient) -> None:
    session = Session.model_validate(
        {**SESSION, "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, session.model_dump_json()
    )


async def assert_sends_challenge(
    payload: Any,
    call: Callable[[AsyncSupabaseAuthClient], Any],
) -> dict[str, Any]:
    requests: list[Request] = []
    client = mock_client(payload, requests)
    await call(client)
    stored = await stored_verifier(client)
    body = request_body(requests)
    assert stored
    assert "/" not in stored
    assert body["code_challenge"] == generate_pkce_challenge(stored)
    assert body["code_challenge_method"] == "s256"
    return body


async def test_email_sign_up_pkce_sends_code_challenge() -> None:
    await assert_sends_challenge(
        USER,
        lambda client: client.sign_up(email="a@example.com", password="password"),
    )


async def test_flow_type_defaults_to_pkce() -> None:
    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(client=AsyncClient()),
        auto_refresh_token=False,
    )
    response = await client.sign_in_with_oauth(provider="github")

    assert response.flow_id
    assert "code_challenge" in URL(response.url).query


async def test_email_sign_up_implicit_omits_code_challenge() -> None:
    requests: list[Request] = []
    client = mock_client(USER, requests, flow_type="implicit")
    await client.sign_up(email="a@example.com", password="password")

    assert "code_challenge" not in request_body(requests)
    assert await stored_verifier(client) is None


async def test_phone_sign_up_pkce_omits_code_challenge() -> None:
    requests: list[Request] = []
    client = mock_client(USER, requests)
    await client.sign_up(phone="+15555550100", password="password")

    assert "code_challenge" not in request_body(requests)
    assert await stored_verifier(client) is None


async def test_email_otp_pkce_sends_code_challenge() -> None:
    await assert_sends_challenge(
        {},
        lambda client: client.sign_in_with_otp(email="a@example.com"),
    )


async def test_email_resend_pkce_sends_code_challenge() -> None:
    await assert_sends_challenge(
        {},
        lambda client: client.resend(email="a@example.com", type="email_change"),
    )


async def test_phone_resend_pkce_omits_code_challenge() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    await client.resend(phone="+15555550100", type="sms")

    assert "code_challenge" not in request_body(requests)
    assert await stored_verifier(client) is None


async def test_phone_otp_sends_only_the_given_fields() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    await client.sign_in_with_otp(
        phone="+15555550100", channel="whatsapp", captcha_token="captcha"
    )

    assert request_body(requests) == {
        "phone": "+15555550100",
        "create_user": True,
        "channel": "whatsapp",
        "gotrue_meta_security": {"captcha_token": "captcha"},
    }


async def test_sso_pkce_sends_code_challenge() -> None:
    body = await assert_sends_challenge(
        {"url": "https://idp.example/sso"},
        lambda client: client.sign_in_with_sso(domain="example.com"),
    )
    assert body["domain"] == "example.com"


async def test_sso_pkce_sends_the_provider_id_of_a_provider() -> None:
    provider_id = UUID("6f9df04a-7e61-4b36-a67c-de4d5044e04e")
    body = await assert_sends_challenge(
        {"url": "https://idp.example/sso"},
        lambda client: client.sign_in_with_sso(provider_id=provider_id),
    )
    assert body["provider_id"] == str(provider_id)


async def test_reset_password_pkce_stores_recovery_verifier() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    await client.reset_password_for_email(email="a@example.com")

    stored = await stored_verifier(client)
    assert stored
    verifier, redirect_type = stored.split("/", 1)
    assert redirect_type == "PASSWORD_RECOVERY"
    body = request_body(requests)
    assert body["email"] == "a@example.com"
    assert body["code_challenge"] == generate_pkce_challenge(verifier)
    assert body["code_challenge_method"] == "s256"


async def test_update_user_email_pkce_sends_code_challenge() -> None:
    requests: list[Request] = []
    client = mock_client(USER, requests)
    session = Session.model_validate(
        {**SESSION, "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, session.model_dump_json()
    )
    await client.update_user(UserAttributes(email="new@example.com"))

    stored = await stored_verifier(client)
    body = request_body(requests)
    assert stored
    assert body["email"] == "new@example.com"
    assert body["code_challenge"] == generate_pkce_challenge(stored)
    assert body["code_challenge_method"] == "s256"


async def test_update_user_without_email_omits_code_challenge() -> None:
    requests: list[Request] = []
    client = mock_client(USER, requests)
    session = Session.model_validate(
        {**SESSION, "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, session.model_dump_json()
    )
    await client.update_user(UserAttributes(data={"name": "test"}))

    assert "code_challenge" not in request_body(requests)
    assert await stored_verifier(client) is None


async def test_exchange_code_strips_recovery_suffix() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client.exchange_code_for_session(
        "auth-code", code_verifier="verifier-value/PASSWORD_RECOVERY"
    )

    assert request_body(requests)["code_verifier"] == "verifier-value"
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.PASSWORD_RECOVERY,
    ]


async def test_exchange_code_uses_and_removes_stored_verifier() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client._session_manager.storage.set_item(
        legacy_verifier_key(client), "stored-verifier/PASSWORD_RECOVERY"
    )
    await client.exchange_code_for_session("auth-code")

    assert request_body(requests)["code_verifier"] == "stored-verifier"
    assert await legacy_verifier(client) is None
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.PASSWORD_RECOVERY,
    ]


async def test_exchange_code_of_recovery_flow_notifies_password_recovery() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client.reset_password_for_email(email="a@example.com")
    stored = await stored_verifier(client)
    assert stored

    response = await client.exchange_code_for_session("auth-code")

    assert json.loads(requests[1].content)["code_verifier"] == stored.split("/")[0]
    assert await stored_verifier(client) is None
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.PASSWORD_RECOVERY,
    ]
    assert changes[-1].session == response.session
    assert await client.get_session() == response.session


async def test_exchange_code_of_sign_in_flow_notifies_signed_in() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    flow_id = await start_oauth_flow(client)

    await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]


async def test_exchange_code_saves_session_and_signs_in() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    await client.exchange_code_for_session("auth-code", code_verifier="verifier")

    assert await client._session_manager.storage.get_item(
        client._session_manager.storage_key
    )
    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]


async def test_autoconfirmed_email_sign_up_removes_verifier() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    await client.sign_up(email="a@example.com", password="password")

    assert await stored_verifier(client) is None


async def test_failed_exchange_keeps_stored_verifier() -> None:
    def handler(request: Request) -> Response:
        return Response(400, json={"code": "bad_code", "msg": "invalid code"})

    client = client_with_handler(handler)
    await client._session_manager.storage.set_item(
        legacy_verifier_key(client), "verifier"
    )
    with pytest.raises(AuthError):
        await client.exchange_code_for_session("auth-code")

    assert await legacy_verifier(client) == "verifier"


async def test_sign_out_removes_stored_verifier() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    await client._session_manager.storage.set_item(
        legacy_verifier_key(client), "verifier"
    )
    await client.sign_out()

    assert await legacy_verifier(client) is None


async def test_raising_listener_does_not_stop_other_listeners() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    changes: list[AuthStateChange] = []

    def failing(change: AuthStateChange) -> None:
        raise RuntimeError("listener failed")

    client.on_auth_state_change(failing)
    client.on_auth_state_change(changes.append)
    await client.exchange_code_for_session("auth-code", code_verifier="verifier")

    assert [change.event for change in changes] == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]


async def test_oauth_pkce_returns_flow_id_of_stored_verifier() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    response = await client.sign_in_with_oauth(provider="github")

    assert response.flow_id
    verifier = await flow_verifier(client, response.flow_id)
    assert verifier
    assert await legacy_verifier(client) is None
    assert await pending_flows(client) == [response.flow_id]
    assert URL(response.url).query["code_challenge"] == generate_pkce_challenge(
        verifier
    )


async def test_oauth_implicit_returns_no_flow_id() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests, flow_type="implicit")
    response = await client.sign_in_with_oauth(provider="github")

    assert response.flow_id is None
    assert await pending_flows(client) == []


async def test_sso_pkce_returns_flow_id() -> None:
    requests: list[Request] = []
    client = mock_client({"url": "https://idp.example/sso"}, requests)
    response = await client.sign_in_with_sso(domain="example.com")

    assert response.url == "https://idp.example/sso"
    assert response.flow_id
    verifier = await flow_verifier(client, response.flow_id)
    assert verifier
    assert request_body(requests)["code_challenge"] == generate_pkce_challenge(verifier)


async def test_link_identity_pkce_returns_flow_id() -> None:
    requests: list[Request] = []
    client = mock_client({"url": "https://github.com/login"}, requests)
    await store_session(client)
    response = await client.link_identity(provider="github")

    assert response.flow_id
    verifier = await flow_verifier(client, response.flow_id)
    assert verifier
    assert requests[0].url.params["code_challenge"] == generate_pkce_challenge(verifier)


async def test_concurrent_flows_exchange_with_their_own_verifier() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)
    first_verifier = await flow_verifier(client, first)
    second_verifier = await flow_verifier(client, second)

    await client.exchange_code_for_session("first-code", flow_id=first)

    assert request_body(requests)["code_verifier"] == first_verifier
    assert await flow_verifier(client, first) is None
    assert await pending_flows(client) == [second]
    assert await stored_verifier(client) == second_verifier

    requests.clear()
    await client.exchange_code_for_session("second-code")

    assert request_body(requests)["code_verifier"] == second_verifier
    assert await pending_flows(client) == []
    assert await stored_verifier(client) is None


async def test_exchange_without_flow_id_keeps_older_flows() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)
    first_verifier = await flow_verifier(client, first)

    await client.exchange_code_for_session("second-code")

    assert await flow_verifier(client, second) is None
    assert await pending_flows(client) == [first]
    assert await flow_verifier(client, first) == first_verifier


async def test_exchange_with_flow_id_strips_recovery_suffix() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    await client.reset_password_for_email(email="a@example.com")
    [flow_id] = await pending_flows(client)
    verifier = await flow_verifier(client, flow_id)
    assert verifier
    code_verifier, redirect_type = verifier.split("/", 1)
    assert redirect_type == "PASSWORD_RECOVERY"

    requests.clear()
    await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert request_body(requests)["code_verifier"] == code_verifier


@pytest.mark.parametrize("flow_id", ["0123456789abcdef", "../../session", ""])
async def test_exchange_with_unknown_flow_id_raises_without_request(
    flow_id: str,
) -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    pending = await start_oauth_flow(client)

    with pytest.raises(AuthPKCECodeVerifierMissingError) as error:
        await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert error.value.flow_id == flow_id
    assert requests == []
    assert await pending_flows(client) == [pending]
    assert await stored_verifier(client) == await flow_verifier(client, pending)


async def test_exchange_with_flow_id_and_code_verifier_raises() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)

    with pytest.raises(ValueError, match="flow_id or code_verifier"):
        await client.exchange_code_for_session(
            "auth-code", flow_id="0123456789abcdef", code_verifier="verifier"
        )

    assert requests == []


async def test_exchange_with_code_verifier_leaves_stored_flows() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    pending = await start_oauth_flow(client)

    await client.exchange_code_for_session("auth-code", code_verifier="verifier")

    assert await pending_flows(client) == [pending]
    assert await stored_verifier(client) == await flow_verifier(client, pending)


async def test_sixth_flow_evicts_oldest() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    flows = [await start_oauth_flow(client) for _ in range(6)]

    assert await pending_flows(client) == flows[1:]
    assert await flow_verifier(client, flows[0]) is None
    for flow_id in flows[1:]:
        assert await flow_verifier(client, flow_id)
    with pytest.raises(AuthPKCECodeVerifierMissingError):
        await client.exchange_code_for_session("auth-code", flow_id=flows[0])


async def test_flow_index_ignores_invalid_entries() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    await client._session_manager.storage.set_item(
        flow_index_key(client), json.dumps(["../session", 1, None])
    )
    flow_id = await start_oauth_flow(client)

    assert await pending_flows(client) == [flow_id]

    await client._session_manager.storage.set_item(flow_index_key(client), "{not json")
    second = await start_oauth_flow(client)

    assert await pending_flows(client) == [second]


async def test_failed_exchange_without_flow_id_keeps_pending_flows() -> None:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return Response(
            400, json={"code": 400, "error_code": "flow_state_expired", "msg": "x"}
        )

    client = client_with_handler(handler)
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)
    with pytest.raises(AuthAPIError) as error:
        await client.exchange_code_for_session("auth-code")

    assert error.value.code == ErrorCode.FLOW_STATE_EXPIRED
    assert len(requests) == 1
    assert await pending_flows(client) == [first, second]


def bad_code_verifier_handler(
    requests: list[Request], accepted: list[str]
) -> Callable[[Request], Response]:
    def handler(request: Request) -> Response:
        requests.append(request)
        if json.loads(request.content)["code_verifier"] in accepted:
            return Response(200, json=SESSION)
        return Response(
            400, json={"code": 400, "error_code": "bad_code_verifier", "msg": "x"}
        )

    return handler


async def test_exchange_without_flow_id_tries_older_flows() -> None:
    requests: list[Request] = []
    accepted: list[str] = []
    client = client_with_handler(bad_code_verifier_handler(requests, accepted))
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)
    third = await start_oauth_flow(client)
    first_verifier = await flow_verifier(client, first)
    assert first_verifier
    accepted.append(first_verifier)

    await client.exchange_code_for_session("auth-code")

    sent = [json.loads(request.content)["code_verifier"] for request in requests]
    assert sent == [
        await flow_verifier(client, third),
        await flow_verifier(client, second),
        first_verifier,
    ]
    assert await pending_flows(client) == [second, third]
    assert await client.get_session() is not None


async def test_exchange_without_flow_id_raises_last_bad_code_verifier() -> None:
    requests: list[Request] = []
    client = client_with_handler(bad_code_verifier_handler(requests, []))
    flows = [await start_oauth_flow(client) for _ in range(3)]

    with pytest.raises(AuthAPIError) as error:
        await client.exchange_code_for_session("auth-code")

    assert error.value.code == ErrorCode.BAD_CODE_VERIFIER
    assert len(requests) == 3
    assert await pending_flows(client) == flows


async def test_exchange_without_flow_id_skips_flows_removed_meanwhile() -> None:
    requests: list[Request] = []
    storage = AsyncMemoryStorage()

    def handler(request: Request) -> Response:
        requests.append(request)
        storage.storage.clear()
        return Response(
            400, json={"code": 400, "error_code": "bad_code_verifier", "msg": "x"}
        )

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
        flow_type="pkce",
        storage=storage,
    )
    await start_oauth_flow(client)
    await start_oauth_flow(client)

    with pytest.raises(AuthAPIError) as error:
        await client.exchange_code_for_session("auth-code")

    assert error.value.code == ErrorCode.BAD_CODE_VERIFIER
    assert len(requests) == 1


async def test_exchange_with_rejected_flow_id_removes_flow() -> None:
    requests: list[Request] = []
    client = client_with_handler(bad_code_verifier_handler(requests, []))
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)

    with pytest.raises(AuthAPIError):
        await client.exchange_code_for_session("auth-code", flow_id=first)

    assert len(requests) == 1
    assert await pending_flows(client) == [second]
    assert await flow_verifier(client, first) is None


@pytest.mark.parametrize("status", [429, 502])
async def test_exchange_with_flow_id_keeps_flow_on_retryable_error(
    status: int,
) -> None:
    client = client_with_handler(lambda request: Response(status, text="error"))
    flow_id = await start_oauth_flow(client)

    with pytest.raises(AuthRetryableError):
        await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert await pending_flows(client) == [flow_id]


async def test_exchange_with_flow_id_keeps_flow_without_response() -> None:
    def handler(request: Request) -> Response:
        raise ConnectError("connection refused", request=request)

    client = client_with_handler(handler)
    flow_id = await start_oauth_flow(client)

    with pytest.raises(SupabaseTransportError):
        await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert await pending_flows(client) == [flow_id]


async def test_expired_flow_id_raises_and_removes_flow() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    flow_id = await start_oauth_flow(client)
    requests.clear()
    await age_flow(client, flow_id, 3600)

    with pytest.raises(AuthPKCECodeVerifierMissingError):
        await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert requests == []
    assert await pending_flows(client) == []
    assert await flow_verifier(client, flow_id) is None


async def test_exchange_without_flow_id_skips_expired_flows() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    first = await start_oauth_flow(client)
    second = await start_oauth_flow(client)
    first_verifier = await flow_verifier(client, first)
    requests.clear()
    await age_flow(client, second, 3600)
    await age_flow(client, first, 1800)

    await client.exchange_code_for_session("auth-code")

    assert request_body(requests)["code_verifier"] == first_verifier
    assert await pending_flows(client) == []


async def test_plain_verifier_of_earlier_version_is_used() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    flow_id = await start_oauth_flow(client)
    requests.clear()
    await client._session_manager.storage.set_item(
        flow_key(client, flow_id), "plain-verifier"
    )

    await client.exchange_code_for_session("auth-code", flow_id=flow_id)

    assert request_body(requests)["code_verifier"] == "plain-verifier"
    assert await pending_flows(client) == []


async def test_sign_out_removes_all_flows() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests)
    flows = [await start_oauth_flow(client) for _ in range(3)]
    await client.sign_out()

    assert await pending_flows(client) == []
    assert await stored_verifier(client) is None
    for flow_id in flows:
        assert await flow_verifier(client, flow_id) is None


async def test_autoconfirmed_sign_up_keeps_other_flows() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    pending = await start_oauth_flow(client)
    await client.sign_up(email="a@example.com", password="password")

    assert await pending_flows(client) == [pending]
    assert await flow_verifier(client, pending)


async def test_exchange_without_stored_verifier_raises_without_request() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)

    with pytest.raises(AuthPKCECodeVerifierMissingError) as error:
        await client.exchange_code_for_session("auth-code")

    assert error.value.flow_id is None
    assert requests == []


async def test_exchange_without_flow_id_after_newer_flow_completed() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    await client.reset_password_for_email(email="a@example.com")
    [reset_flow] = await pending_flows(client)
    reset_verifier = await flow_verifier(client, reset_flow)
    assert reset_verifier
    oauth_flow = await start_oauth_flow(client)
    await client.exchange_code_for_session("oauth-code", flow_id=oauth_flow)

    requests.clear()
    await client.exchange_code_for_session("reset-code")

    assert request_body(requests)["code_verifier"] == reset_verifier.split("/", 1)[0]
    assert await pending_flows(client) == []


async def test_exchange_without_flow_id_skips_flows_without_verifier() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests)
    first = await start_oauth_flow(client)
    first_verifier = await flow_verifier(client, first)
    await client._session_manager.storage.set_item(
        flow_index_key(client), json.dumps([first, "0123456789abcdef"])
    )

    await client.exchange_code_for_session("auth-code")

    assert request_body(requests)["code_verifier"] == first_verifier
    assert await pending_flows(client) == ["0123456789abcdef"]


CALLBACK = "https://app.example/callback?next=%2Fhome"
FLOW_START_PAYLOAD = {**USER, "url": "https://idp.example/sso"}


def flow_id_of(redirect_to: str | None) -> str | None:
    assert redirect_to
    assert redirect_to.startswith(CALLBACK + "&sb_flow_id=")
    return URL(redirect_to).query.get("sb_flow_id")


async def oauth_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    response = await client.sign_in_with_oauth(provider="github", redirect_to=CALLBACK)
    return URL(response.url).query.get("redirect_to")


async def link_identity_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await store_session(client)
    await client.link_identity(provider="github", redirect_to=CALLBACK)
    return None


async def sso_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await client.sign_in_with_sso(domain="example.com", redirect_to=CALLBACK)
    return None


async def otp_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await client.sign_in_with_otp(email="a@example.com", redirect_to=CALLBACK)
    return None


async def sign_up_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await client.sign_up(
        email="a@example.com", password="password", redirect_to=CALLBACK
    )
    return None


async def resend_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await client.resend(email="a@example.com", type="signup", redirect_to=CALLBACK)
    return None


async def reset_password_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await client.reset_password_for_email(email="a@example.com", redirect_to=CALLBACK)
    return None


async def update_user_redirect(client: AsyncSupabaseAuthClient) -> str | None:
    await store_session(client)
    await client.update_user(
        UserAttributes(email="new@example.com"), redirect_to=CALLBACK
    )
    return None


def sent_redirect(requests: list[Request]) -> str | None:
    [request] = requests
    if "redirect_to" in request.url.params:
        return request.url.params["redirect_to"]
    redirect_to: str | None = json.loads(request.content).get("redirect_to")
    return redirect_to


REDIRECT_FLOWS = [
    oauth_redirect,
    link_identity_redirect,
    sso_redirect,
    otp_redirect,
    sign_up_redirect,
    resend_redirect,
    reset_password_redirect,
    update_user_redirect,
]


@pytest.mark.parametrize("start_flow", REDIRECT_FLOWS)
async def test_redirect_carries_flow_id_of_stored_verifier(
    start_flow: Callable[[AsyncSupabaseAuthClient], Any],
) -> None:
    requests: list[Request] = []
    client = mock_client(FLOW_START_PAYLOAD, requests, append_flow_id_to_redirects=True)
    redirect_to = await start_flow(client) or sent_redirect(requests)

    flow_id = flow_id_of(redirect_to)
    assert flow_id
    assert await pending_flows(client) == [flow_id]


@pytest.mark.parametrize("start_flow", REDIRECT_FLOWS)
async def test_redirect_has_no_flow_id_by_default(
    start_flow: Callable[[AsyncSupabaseAuthClient], Any],
) -> None:
    requests: list[Request] = []
    client = mock_client(FLOW_START_PAYLOAD, requests)
    redirect_to = await start_flow(client) or sent_redirect(requests)

    assert redirect_to == CALLBACK


async def test_redirect_has_no_flow_id_with_implicit_flow() -> None:
    requests: list[Request] = []
    client = mock_client(
        {}, requests, flow_type="implicit", append_flow_id_to_redirects=True
    )

    assert await oauth_redirect(client) == CALLBACK


async def test_no_redirect_is_added_without_redirect_to() -> None:
    requests: list[Request] = []
    client = mock_client({}, requests, append_flow_id_to_redirects=True)
    await client.sign_in_with_otp(email="a@example.com")

    assert "redirect_to" not in requests[0].url.params


async def test_callback_flow_id_selects_its_flow() -> None:
    requests: list[Request] = []
    client = mock_client(SESSION, requests, append_flow_id_to_redirects=True)
    await client.reset_password_for_email(email="a@example.com", redirect_to=CALLBACK)
    reset_flow = flow_id_of(sent_redirect(requests))
    assert reset_flow
    reset_verifier = await flow_verifier(client, reset_flow)
    assert reset_verifier
    await start_oauth_flow(client)

    requests.clear()
    await client.exchange_code_for_session("reset-code", flow_id=reset_flow)

    assert request_body(requests)["code_verifier"] == reset_verifier.split("/", 1)[0]


def client_with_handler(
    handler: Callable[[Request], Response],
) -> AsyncSupabaseAuthClient:
    return AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
        flow_type="pkce",
    )


REJECTABLE_FLOWS = [
    sso_redirect,
    otp_redirect,
    sign_up_redirect,
    resend_redirect,
    reset_password_redirect,
    update_user_redirect,
]


@pytest.mark.parametrize("start_flow", REJECTABLE_FLOWS)
async def test_rejected_flow_start_keeps_older_flows(
    start_flow: Callable[[AsyncSupabaseAuthClient], Any],
) -> None:
    def handler(request: Request) -> Response:
        if request.method == "GET":
            return Response(200, json=USER)
        return Response(422, json={"code": "validation_failed", "msg": "invalid"})

    client = client_with_handler(handler)
    older = await start_oauth_flow(client)
    older_verifier = await flow_verifier(client, older)

    with pytest.raises(AuthError):
        await start_flow(client)

    assert await pending_flows(client) == [older]
    assert await stored_verifier(client) == older_verifier


@pytest.mark.parametrize("status", [429, 502, 504])
async def test_flow_is_kept_when_the_request_may_have_been_handled(
    status: int,
) -> None:
    def handler(request: Request) -> Response:
        return Response(status, text="Gateway Timeout")

    client = client_with_handler(handler)

    with pytest.raises(AuthError):
        await reset_password_redirect(client)

    assert len(await pending_flows(client)) == 1


async def test_flow_is_kept_when_the_request_fails_to_connect() -> None:
    def handler(request: Request) -> Response:
        raise ConnectError("connection refused", request=request)

    client = client_with_handler(handler)

    with pytest.raises(SupabaseTransportError):
        await otp_redirect(client)

    assert len(await pending_flows(client)) == 1
