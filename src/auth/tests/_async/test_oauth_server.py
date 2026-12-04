import json
from datetime import UTC, datetime
from uuid import UUID

import pytest
from httpx import AsyncClient, MockTransport, Request, Response
from supabase_utils.http.adapters.httpx import AsyncHttpxSession
from supabase_utils.types import JSON

from supabase_auth import (
    AsyncSupabaseAuthClient,
    OAuthAuthorizationDetails,
    OAuthRedirect,
)
from supabase_auth.errors import AuthApiError, AuthSessionMissingError
from supabase_auth.types import Session

AUTHORIZATION_ID = "auth-id_123"
CLIENT_ID = UUID("9a1d7a4e-4bfc-4c43-a1c4-6c8d1f2b3e44")
USER_ID = UUID("ed6372d2-7107-425a-aecf-e5122c28cd9a")

CLIENT: dict[str, JSON] = {
    "id": str(CLIENT_ID),
    "name": "Example App",
    "uri": "https://example.com",
    "logo_uri": "https://example.com/logo.png",
}

SESSION: dict[str, JSON] = {
    "access_token": "access-token",
    "refresh_token": "refresh-token",
    "expires_in": 3600,
    "token_type": "bearer",
    "user": {
        "id": str(USER_ID),
        "aud": "authenticated",
        "app_metadata": {},
        "user_metadata": {},
        "created_at": "2026-01-01T00:00:00Z",
    },
}


async def auth_client(
    response: Response, *, signed_in: bool = True
) -> tuple[AsyncSupabaseAuthClient, list[Request]]:
    requests: list[Request] = []

    def handler(request: Request) -> Response:
        requests.append(request)
        return response

    client = AsyncSupabaseAuthClient(
        url="https://example.supabase.co/auth/v1",
        http_session=AsyncHttpxSession(
            client=AsyncClient(transport=MockTransport(handler))
        ),
        auto_refresh_token=False,
    )
    if signed_in:
        await client._session_manager.save_session(Session.model_validate(SESSION))
    return client, requests


async def test_get_authorization_details_returns_the_pending_request() -> None:
    client, requests = await auth_client(
        Response(
            200,
            json={
                "authorization_id": AUTHORIZATION_ID,
                "redirect_uri": "https://example.com/callback",
                "client": CLIENT,
                "user": {"id": str(USER_ID), "email": "user@example.com"},
                "scope": "openid email",
            },
        )
    )

    details = await client.oauth.get_authorization_details(AUTHORIZATION_ID)

    [request] = requests
    assert request.method == "GET"
    assert request.url.path == f"/auth/v1/oauth/authorizations/{AUTHORIZATION_ID}"
    assert request.headers["authorization"] == "Bearer access-token"
    assert isinstance(details, OAuthAuthorizationDetails)
    assert details.authorization_id == AUTHORIZATION_ID
    assert details.redirect_uri == "https://example.com/callback"
    assert details.client.id == CLIENT_ID
    assert details.client.name == "Example App"
    assert details.client.logo_uri == "https://example.com/logo.png"
    assert details.user.id == USER_ID
    assert details.user.email == "user@example.com"
    assert details.scope == "openid email"


async def test_get_authorization_details_returns_the_redirect_after_consent() -> None:
    client, _ = await auth_client(
        Response(200, json={"redirect_url": "https://example.com/callback?code=abc"})
    )

    details = await client.oauth.get_authorization_details(AUTHORIZATION_ID)

    assert details == OAuthRedirect(
        redirect_url="https://example.com/callback?code=abc"
    )


@pytest.mark.parametrize("action", ["approve", "deny"])
async def test_consent_posts_the_decision(action: str) -> None:
    client, requests = await auth_client(
        Response(200, json={"redirect_url": "https://example.com/callback?x=1"})
    )

    if action == "approve":
        redirect = await client.oauth.approve_authorization(AUTHORIZATION_ID)
    else:
        redirect = await client.oauth.deny_authorization(AUTHORIZATION_ID)

    [request] = requests
    assert request.method == "POST"
    assert (
        request.url.path == f"/auth/v1/oauth/authorizations/{AUTHORIZATION_ID}/consent"
    )
    assert request.headers["authorization"] == "Bearer access-token"
    assert json.loads(request.content) == {"action": action}
    assert redirect.redirect_url == "https://example.com/callback?x=1"


async def test_list_grants_returns_the_grants() -> None:
    client, requests = await auth_client(
        Response(
            200,
            json=[
                {
                    "client": CLIENT,
                    "scopes": ["openid", "email"],
                    "granted_at": "2026-01-02T03:04:05Z",
                }
            ],
        )
    )

    grants = await client.oauth.list_grants()

    [request] = requests
    assert request.method == "GET"
    assert request.url.path == "/auth/v1/user/oauth/grants"
    assert request.headers["authorization"] == "Bearer access-token"
    [grant] = grants
    assert grant.client.id == CLIENT_ID
    assert grant.scopes == ["openid", "email"]
    assert grant.granted_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)


async def test_revoke_grant_sends_the_client_id() -> None:
    client, requests = await auth_client(Response(204))

    await client.oauth.revoke_grant(CLIENT_ID)

    [request] = requests
    assert request.method == "DELETE"
    assert request.url.path == "/auth/v1/user/oauth/grants"
    assert request.url.params["client_id"] == str(CLIENT_ID)
    assert request.headers["authorization"] == "Bearer access-token"


async def test_revoke_grant_raises_the_api_error() -> None:
    client, _ = await auth_client(
        Response(
            404,
            json={
                "code": 404,
                "error_code": "oauth_consent_not_found",
                "msg": "No active grant found for this client",
            },
        )
    )

    with pytest.raises(AuthApiError) as error:
        await client.oauth.revoke_grant(CLIENT_ID)

    assert error.value.status_code == 404


@pytest.mark.parametrize("authorization_id", ["", "..", "a/b"])
async def test_authorization_id_must_be_a_single_path_segment(
    authorization_id: str,
) -> None:
    client, requests = await auth_client(Response(200, json={}))

    with pytest.raises(ValueError, match="authorization_id"):
        await client.oauth.approve_authorization(authorization_id)

    assert requests == []


async def test_methods_need_a_session() -> None:
    client, requests = await auth_client(Response(200, json=[]), signed_in=False)

    with pytest.raises(AuthSessionMissingError):
        await client.oauth.list_grants()

    assert requests == []
