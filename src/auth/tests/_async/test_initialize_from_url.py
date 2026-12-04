import json
import time

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.types import JSON

from supabase_auth import AsyncSupabaseAuthClient
from supabase_auth.errors import (
    AuthApiError,
    AuthImplicitGrantRedirectError,
    AuthImplicitGrantRejectedError,
    AuthPKCECodeVerifierMissingError,
)
from supabase_auth.types import (
    AuthChangeEvent,
    AuthFlowType,
    AuthStateChange,
    Session,
)

USER: dict[str, JSON] = {
    "id": "11111111-1111-1111-1111-111111111111",
    "aud": "authenticated",
    "app_metadata": {},
    "user_metadata": {},
    "created_at": "2026-01-01T00:00:00Z",
    "email": "user@example.com",
}

TOKENS = "access_token=a&expires_in=3600&refresh_token=r&token_type=bearer"

SESSION: dict[str, JSON] = {
    "access_token": "exchanged",
    "refresh_token": "r",
    "expires_in": 3600,
    "token_type": "bearer",
    "user": USER,
}


def mock_client(
    authorizations: list[str],
    token_requests: list[Request] | None = None,
    flow_type: AuthFlowType = "implicit",
    token_status: int = 200,
) -> AsyncSupabaseAuthClient:
    def handler(request: Request) -> Response:
        if request.url.path.endswith("/token"):
            assert token_requests is not None
            token_requests.append(request)
            if token_status != 200:
                return Response(
                    token_status,
                    json={"error_code": "bad_code_verifier", "msg": "Bad code"},
                )
            return Response(200, json=SESSION)
        assert request.url.path.endswith("/user")
        authorizations.append(request.headers.get("Authorization", ""))
        return Response(200, json=USER)

    return AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
        flow_type=flow_type,
    )


async def start_oauth_flow(client: AsyncSupabaseAuthClient) -> str:
    response = await client.sign_in_with_oauth(provider="github")
    assert response.flow_id is not None
    return response.flow_id


def events(changes: list[AuthStateChange]) -> list[AuthChangeEvent]:
    return [change.event for change in changes]


async def test_initialize_reads_tokens_from_fragment() -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize(url=f"https://app.example/callback#{TOKENS}")

    session = await client.get_session()
    assert session is not None
    assert session.access_token == "a"
    assert session.refresh_token == "r"
    assert authorizations == ["Bearer a"]
    assert events(changes) == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]


async def test_initialize_from_url_reads_recovery_type_from_fragment() -> None:
    client = mock_client([])
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize_from_url(
        f"https://app.example/callback#{TOKENS}&type=recovery"
    )

    assert events(changes) == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
        AuthChangeEvent.PASSWORD_RECOVERY,
    ]


async def test_initialize_from_url_raises_fragment_error_redirect() -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations)

    with pytest.raises(AuthImplicitGrantRedirectError) as error:
        await client.initialize_from_url(
            "https://app.example/callback"
            "#error=access_denied&error_code=otp_expired"
            "&error_description=Email+link+is+invalid+or+has+expired"
        )

    assert error.value.message == "Email link is invalid or has expired"
    assert error.value.detail_code == "otp_expired"
    assert error.value.detail_error == "access_denied"
    assert authorizations == []
    assert await client.get_session() is None


async def test_initialize_from_url_prefers_query_over_fragment() -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations)

    await client.initialize_from_url(
        "https://app.example/callback?access_token=from-query"
        f"#{TOKENS.replace('access_token=a', 'access_token=from-fragment')}"
    )

    session = await client.get_session()
    assert session is not None
    assert session.access_token == "from-query"
    assert session.refresh_token == "r"
    assert authorizations == ["Bearer from-query"]


async def test_initialize_reads_tokens_from_query() -> None:
    client = mock_client([])
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize(url=f"https://app.example/callback?{TOKENS}")

    session = await client.get_session()
    assert session is not None
    assert session.access_token == "a"
    assert events(changes) == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]


async def test_initialize_does_not_treat_pkce_callback_as_implicit_grant() -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize(url="https://app.example/callback?code=abc")

    assert authorizations == []
    assert events(changes) == [AuthChangeEvent.INITIAL_SESSION]
    assert await client.get_session() is None


@pytest.mark.parametrize(
    ("query", "message", "error", "code"),
    [
        ("error=access_denied", "access_denied", "access_denied", None),
        ("error_code=otp_expired", "otp_expired", None, "otp_expired"),
        (
            "error=server_error&error_description=Unable+to+exchange+code",
            "Unable to exchange code",
            "server_error",
            None,
        ),
    ],
)
async def test_initialize_from_url_raises_incomplete_error_redirect(
    query: str, message: str, error: str | None, code: str | None
) -> None:
    client = mock_client([])

    with pytest.raises(AuthImplicitGrantRedirectError) as raised:
        await client.initialize_from_url(f"https://app.example/callback?{query}")

    assert raised.value.message == message
    assert raised.value.detail_error == error
    assert raised.value.detail_code == code
    assert await client.get_session() is None


async def test_initialize_exchanges_pkce_code_of_flow() -> None:
    token_requests: list[Request] = []
    client = mock_client([], token_requests, flow_type="pkce")
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    flow_id = await start_oauth_flow(client)
    await start_oauth_flow(client)

    await client.initialize(
        url=f"https://app.example/callback?code=abc&sb_flow_id={flow_id}"
    )

    session = await client.get_session()
    assert session is not None
    assert session.access_token == "exchanged"
    assert len(token_requests) == 1
    assert token_requests[0].url.params["grant_type"] == "pkce"
    assert json.loads(token_requests[0].content)["auth_code"] == "abc"
    assert events(changes) == [
        AuthChangeEvent.INITIAL_SESSION,
        AuthChangeEvent.SIGNED_IN,
    ]
    with pytest.raises(AuthPKCECodeVerifierMissingError):
        await client.initialize_from_url(
            f"https://app.example/callback?code=abc&sb_flow_id={flow_id}"
        )
    assert len(token_requests) == 1
    assert await client.get_session() == session


async def test_initialize_from_url_raises_without_pkce_code_verifier() -> None:
    token_requests: list[Request] = []
    client = mock_client([], token_requests, flow_type="pkce")

    with pytest.raises(AuthPKCECodeVerifierMissingError):
        await client.initialize_from_url("https://app.example/callback?code=abc")

    assert token_requests == []
    assert await client.get_session() is None


async def test_initialize_from_url_raises_pkce_error_before_exchange() -> None:
    token_requests: list[Request] = []
    client = mock_client([], token_requests, flow_type="pkce")
    await start_oauth_flow(client)

    with pytest.raises(AuthImplicitGrantRedirectError) as raised:
        await client.initialize_from_url(
            "https://app.example/callback?code=abc&error=access_denied"
            "&error_description=User+denied+access"
        )

    assert raised.value.message == "User denied access"
    assert token_requests == []


@pytest.mark.parametrize(
    "query", ["page=2", "code=SUMMER24", "error=invalid_email", "error_code=e"]
)
async def test_initialize_recovers_storage_without_callback_parameters(
    query: str,
) -> None:
    token_requests: list[Request] = []
    client = mock_client([], token_requests, flow_type="pkce")
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    await client.initialize(url=f"https://app.example/page?{query}")

    assert token_requests == []

    assert events(changes) == [AuthChangeEvent.INITIAL_SESSION]
    assert await client.get_session() is None


async def test_initialize_recovers_storage_when_code_exchange_fails() -> None:
    token_requests: list[Request] = []
    client = mock_client([], token_requests, flow_type="pkce", token_status=400)
    stored = Session.model_validate(
        {**SESSION, "access_token": "stored", "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, stored.model_dump_json()
    )
    await start_oauth_flow(client)

    with pytest.raises(AuthApiError):
        await client.initialize(url="https://app.example/page?code=unrelated")

    assert len(token_requests) == 1
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    assert changes[0].session is not None
    assert changes[0].session.access_token == "stored"


async def test_initialize_from_url_error_redirect_keeps_stored_session() -> None:
    client = mock_client([])
    stored = Session.model_validate(
        {**SESSION, "access_token": "stored", "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.save_session(stored)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    with pytest.raises(AuthImplicitGrantRedirectError):
        await client.initialize_from_url("https://app.example/callback?error=denied")

    assert await client.get_session() == stored
    assert events(changes) == [AuthChangeEvent.INITIAL_SESSION]


@pytest.mark.parametrize("separator", ["#", "?"])
async def test_initialize_from_url_rejects_implicit_tokens_with_pkce(
    separator: str,
) -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations, flow_type="pkce")
    stored = Session.model_validate(
        {**SESSION, "access_token": "stored", "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.save_session(stored)
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)

    with pytest.raises(AuthImplicitGrantRejectedError):
        await client.initialize_from_url(
            f"https://app.example/callback{separator}{TOKENS}"
        )

    assert authorizations == []
    assert await client.get_session() == stored
    assert events(changes) == [AuthChangeEvent.INITIAL_SESSION]


@pytest.mark.parametrize(
    ("url", "error"),
    [
        (f"https://app.example/callback#{TOKENS}", AuthImplicitGrantRejectedError),
        (f"https://app.example/callback?{TOKENS}", AuthImplicitGrantRejectedError),
        (
            "https://app.example/callback?error_description=denied",
            AuthImplicitGrantRedirectError,
        ),
    ],
)
async def test_initialize_with_pkce_recovers_storage_when_sign_in_fails(
    url: str, error: type[Exception]
) -> None:
    authorizations: list[str] = []
    client = mock_client(authorizations, flow_type="pkce")
    stored = Session.model_validate(
        {**SESSION, "access_token": "stored", "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, stored.model_dump_json()
    )

    with pytest.raises(error):
        await client.initialize(url=url)

    assert authorizations == []
    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    assert changes[0].session is not None
    assert changes[0].session.access_token == "stored"


async def test_initialize_from_url_with_pkce_exchanges_code_and_ignores_tokens() -> (
    None
):
    authorizations: list[str] = []
    token_requests: list[Request] = []
    client = mock_client(authorizations, token_requests, flow_type="pkce")
    flow_id = await start_oauth_flow(client)

    await client.initialize_from_url(
        f"https://app.example/callback?code=abc&sb_flow_id={flow_id}#{TOKENS}"
    )

    session = await client.get_session()
    assert session is not None
    assert session.access_token == "exchanged"
    assert len(token_requests) == 1
    assert authorizations == []


async def test_initialize_recovers_storage_when_implicit_redirect_fails() -> None:
    client = mock_client([])
    stored = Session.model_validate(
        {**SESSION, "access_token": "stored", "expires_at": round(time.time()) + 3600}
    )
    await client._session_manager.storage.set_item(
        client._session_manager.storage_key, stored.model_dump_json()
    )

    with pytest.raises(AuthImplicitGrantRedirectError):
        await client.initialize(
            url="https://app.example/callback#error_description=denied"
        )

    changes: list[AuthStateChange] = []
    client.on_auth_state_change(changes.append)
    assert changes[0].session is not None
    assert changes[0].session.access_token == "stored"
